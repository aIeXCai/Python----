"""教师端答题分析的数据侧实现（信息科技）。

目录先于筛选解析：场次发布时冻结全部候选题，历史快照里出现过但目录里没有的题
再按独立题源补入。样本与统计只依赖选定答卷的不可变快照，不回读当前题库答案。
"""

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db.models import Q
from rest_framework.response import Response
from rest_framework.views import APIView

from users.grade_levels import CANONICAL_GRADES, normalize_grade
from users.permissions import IsTeacher
from users.scopes import (
    TeacherScopeError, is_platform_admin, require_teacher_grade, scope_by_grade,
    scope_students,
)

from .models import OperationQuestion, Question, QuizSession, QuizSubmission, Unit
from .operation_grading import answer_ratio

SUMMARY_LIMIT = 80
HISTORICAL_SECTION_LABEL = '历史题目'
ATTEMPT_MODES = ('first', 'best')
SETTLED_STATUSES = (QuizSubmission.STATUS_SUBMITTED, QuizSubmission.STATUS_TIMED_OUT)

CATALOG_LABEL = '场次题库目录'
REBUILT_LABEL = '按现存题库及历史答卷重建'

SCOPE_ERROR_STATUS = {
    'invalid_grade': 400,
    'teacher_grade_forbidden': 403,
    'teacher_scope_missing': 403,
    'teacher_role_required': 403,
}


def is_operation_only(session):
    """num_questions <= 0 表示纯操作题小测（不抽小节选择题）。"""
    return (session.num_questions or 0) <= 0


class AnalysisError(ValueError):
    def __init__(self, code, message, http_status=400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status


def error_response(code, message, http_status=400):
    return Response({'error': message, 'code': code}, status=http_status)


def scope_error_response(exc):
    return error_response(exc.code, exc.message, SCOPE_ERROR_STATUS.get(exc.code, 403))


# ─── 目录条目 ────────────────────────────────────────────────────────────────

def _summary(text):
    return str(text or '').strip()[:SUMMARY_LIMIT]


def _section_label(unit):
    if unit is None:
        return HISTORICAL_SECTION_LABEL
    parent = getattr(unit, 'parent', None)
    if parent is not None:
        return f'{parent.display_name} / {unit.display_name}'
    return unit.display_name or unit.name or HISTORICAL_SECTION_LABEL


def _entry(key, ordinal, section_label, scenario_label, kind, summary, difficulty,
           knowledge_point=''):
    return {
        'key': key,
        'ordinal': ordinal,
        'section_label': section_label or HISTORICAL_SECTION_LABEL,
        'scenario_label': scenario_label or None,
        'kind': kind or 'choice',
        'summary': summary or '',
        'difficulty': difficulty or '',
        'knowledge_point': knowledge_point or '',
    }


def build_catalog_entries(session):
    """从场次当前关联的小节题库 + 勾选操作题构造完整目录（不抽题）。

    纯操作题场次即使残留小节配置也只列当前勾选的操作题。
    """
    operation_only = is_operation_only(session)
    unit_ids = [] if operation_only else list(session.units.values_list('pk', flat=True))
    grade_order = {grade: index for index, grade in enumerate(CANONICAL_GRADES)}

    def choice_sort_key(question):
        unit = getattr(question, 'unit', None)
        parent = getattr(unit, 'parent', None) if unit else None
        return (
            grade_order.get(unit.grade, len(grade_order)) if unit else len(grade_order),
            parent.order if parent else -1,
            parent.pk if parent else -1,
            unit.order if unit else 0,
            unit.pk if unit else 0,
            question.pk,
        )

    choices = [] if operation_only else sorted(
        Question.objects.filter(unit_id__in=unit_ids).select_related('unit', 'unit__parent'),
        key=choice_sort_key,
    )

    def operation_sort_key(question):
        scenario = getattr(question, 'scenario', None)
        return (
            scenario.order if scenario else 10 ** 9,
            scenario.pk if scenario else 0,
            question.pk,
        )

    operations = sorted(
        session.operation_questions.select_related('scenario', 'unit').all(),
        key=operation_sort_key,
    )

    entries = []
    for question in choices:
        entries.append(_entry(
            f'choice:{question.pk}', len(entries) + 1,
            _section_label(question.unit), None, 'choice',
            _summary(question.text), question.difficulty, question.category,
        ))
    for question in operations:
        entries.append(_entry(
            f'operation:{question.pk}', len(entries) + 1,
            _section_label(question.unit),
            question.scenario.name if question.scenario else None,
            question.kind, _summary(question.text), question.difficulty,
            question.category,
        ))
    return entries


def sync_analysis_catalog(session):
    """发布时冻结目录；配置更新时只追加新题，不改动已记录的 key 和 ordinal。

    纯操作题场次例外：清理历史残留的选择题/已移出卷的题，只保留当前勾选的
    操作题，并按当前操作题顺序重排 ordinal。
    """
    current = build_catalog_entries(session)
    stored = session.analysis_catalog
    if not isinstance(stored, list) or not stored:
        catalog = current
    elif is_operation_only(session):
        stored_by_key = {row.get('key'): row for row in stored}
        catalog = []
        for row in current:
            existing = stored_by_key.get(row['key'])
            existing = dict(existing) if existing is not None else dict(row)
            if not existing.get('knowledge_point'):
                existing['knowledge_point'] = row.get('knowledge_point') or ''
            existing['ordinal'] = len(catalog) + 1
            catalog.append(existing)
    else:
        catalog = [dict(row) for row in stored]
        known = {row.get('key') for row in catalog}
        next_ordinal = max((row.get('ordinal') or 0) for row in catalog) + 1
        for row in current:
            if row['key'] in known:
                continue
            row = dict(row, ordinal=next_ordinal)
            catalog.append(row)
            known.add(row['key'])
            next_ordinal += 1
    if catalog != stored:
        session.analysis_catalog = catalog
        session.save(update_fields=['analysis_catalog', 'updated_at'])
    return session


def _snapshot_items(session, teacher):
    """教师授权范围内的历史快照题，用于重建和补入额外题。"""
    queryset = scope_by_grade(session.quizsubmission_set.all(), teacher, 'grade')
    for snapshot in queryset.exclude(snapshot_json__isnull=True).values_list('snapshot_json', flat=True):
        if not isinstance(snapshot, dict):
            continue
        items = snapshot.get('questions') or []
        if not isinstance(items, list):
            continue
        for item in items:
            if isinstance(item, dict):
                yield item


def _item_key(item, summary_index):
    """题源键：选择题和操作题同编号也不合并；老快照按题干摘要回落到目录题。"""
    kind = item.get('kind') or 'choice'
    source_id = item.get('source_question_id')
    if source_id not in (None, ''):
        prefix = 'choice' if kind == 'choice' else 'operation'
        return f'{prefix}:{source_id}'
    text = _summary(item.get('text'))
    if text and text in summary_index:
        return summary_index[text]
    item_id = item.get('item_id')
    if not item_id:
        return None
    prefix = 'choice' if kind == 'choice' else 'operation'
    return f'{prefix}:legacy-{item_id}'


def _historical_entry(key, item, ordinal):
    scenario = item.get('scenario')
    scenario_label = scenario.get('name') if isinstance(scenario, dict) else None
    return _entry(
        key, ordinal, HISTORICAL_SECTION_LABEL, scenario_label,
        item.get('kind') or 'choice', _summary(item.get('text')), item.get('difficulty'),
        item.get('category') or '',
    )


def resolve_catalog(session, teacher):
    """返回 (目录条目, 是否重建)。目录解析在答卷筛选之前完成。"""
    stored = session.analysis_catalog
    rebuilt = not isinstance(stored, list) or not stored
    entries = [dict(row) for row in (stored if not rebuilt else build_catalog_entries(session))]

    operation_only = is_operation_only(session)
    known = {row.get('key') for row in entries}
    summary_index = {row.get('summary'): row['key'] for row in entries if row.get('summary')}
    next_ordinal = max((row.get('ordinal') or 0) for row in entries) + 1 if entries else 1
    for item in _snapshot_items(session, teacher):
        # 纯操作题场次不把历史快照里的选择题补成独立题源
        if operation_only and (item.get('kind') or 'choice') == 'choice':
            continue
        key = _item_key(item, summary_index)
        if not key or key in known:
            continue
        known.add(key)
        entries.append(_historical_entry(key, item, next_ordinal))
        next_ordinal += 1
    return entries, rebuilt


# ─── 权限与筛选范围 ──────────────────────────────────────────────────────────

def _authorized_session(user, session_id):
    from .views import _teacher_session

    return _teacher_session(user, session_id)


def _natural_key(value):
    text = str(value)
    return (0, int(text)) if text.isdigit() else (1, text)


def _clean_classes(values):
    return sorted({str(value).strip() for value in values if str(value).strip()}, key=_natural_key)


def _big_unit_rows(units):
    """把关联小节收成「大单元」列表：有父单元取父，否则单元自身即大单元。"""
    collected = {}
    for unit in units:
        if unit is None:
            continue
        big = getattr(unit, 'parent', None) or unit
        collected.setdefault(big.pk, {
            'id': big.pk,
            'label': big.display_name or big.name,
            'order': big.order,
        })
    return sorted(collected.values(), key=lambda row: (row['order'], row['id']))


def _session_big_units(session):
    """场次涉及的大单元：小节题库 + 勾选操作题所在小节。"""
    units = list(session.units.all())
    for question in session.operation_questions.all():
        if question.unit_id and question.unit:
            units.append(question.unit)
    return [{'id': row['id'], 'label': row['label']} for row in _big_unit_rows(units)]


def _session_grade_values(session):
    """场次内容年级（发布年级 + 小节所在年级），按年级顺序返回。"""
    values = set()
    for grade in session.visible_grades or []:
        try:
            values.add(normalize_grade(grade))
        except ValidationError:
            continue
    units = list(session.units.all())
    for question in session.operation_questions.all():
        if question.unit_id and question.unit:
            units.append(question.unit)
    for unit in units:
        try:
            values.add(normalize_grade(unit.grade))
        except ValidationError:
            continue
    return [grade for grade in CANONICAL_GRADES if grade in values]


def _grade_class_map(teacher):
    """教师可见的年级→班级映射，供筛选栏在小测之前就列出班级。"""
    students = scope_students(
        get_user_model().objects.filter(role='student'), teacher,
    ).exclude(class_num__isnull=True).exclude(class_num='')
    mapping = {}
    for grade, class_num in students.values_list('grade', 'class_num'):
        try:
            normalized = normalize_grade(grade)
        except ValidationError:
            continue
        mapping.setdefault(normalized, set()).add(str(class_num).strip())
    return {
        grade: _clean_classes(values)
        for grade, values in mapping.items() if values
    }


def _candidate_grades(session, teacher):
    grades = set(session.visible_grades or [])
    for unit in session.units.all():
        grades.add(unit.grade)
    for question in session.operation_questions.select_related('unit').all():
        if question.unit_id and question.unit:
            grades.add(question.unit.grade)
    submissions = session.quizsubmission_set.all()
    grades.update(value for value in submissions.values_list('grade', flat=True) if value)
    participants = list(submissions.values_list('user_id', flat=True).distinct())
    grades.update(
        get_user_model().objects.filter(
            pk__in=participants, role='student',
        ).exclude(grade='').values_list('grade', flat=True)
    )

    normalized = set()
    for grade in grades:
        try:
            normalized.add(normalize_grade(grade))
        except ValidationError:
            continue
    if not is_platform_admin(teacher):
        managed = require_teacher_grade(teacher)
        normalized = {grade for grade in normalized if grade == managed}
    return [grade for grade in CANONICAL_GRADES if grade in normalized]


def _allowed_classes(session, teacher, grade=None):
    # 指定班级发布的场次：可筛选、可查询的班级严格等于发布范围。
    # 只有全年级场次（visible_classes 为空）才补入年级内尚无人作答的班级。
    restricted = {str(value).strip() for value in (session.visible_classes or []) if str(value).strip()}
    if restricted:
        return _clean_classes(restricted)

    values = set(session.visible_classes or [])
    submissions = session.quizsubmission_set.all()
    if grade:
        submissions = submissions.filter(grade=grade)
    values.update(
        value for value in submissions.values_list('class_num_snapshot', flat=True) if value
    )
    participants = list(submissions.values_list('user_id', flat=True).distinct())
    users = get_user_model().objects.filter(pk__in=participants, role='student')
    if grade:
        users = users.filter(grade=grade)
    values.update(
        value for value in users.exclude(class_num__isnull=True).exclude(class_num='')
        .values_list('class_num', flat=True)
    )
    # 全年级可见时，从未作答的班级也要可筛选；用 scope_students 收紧教师年级范围。
    students = scope_students(
        get_user_model().objects.filter(role='student'), teacher,
    )
    if grade:
        try:
            normalized_grade = normalize_grade(grade)
        except ValidationError:
            normalized_grade = None
        students = students.filter(grade=normalized_grade) if normalized_grade else students.none()
    values.update(
        value for value in students.exclude(class_num__isnull=True).exclude(class_num='')
        .values_list('class_num', flat=True)
        if value
    )
    return _clean_classes(values)


# ─── 选卷与计分 ──────────────────────────────────────────────────────────────

def _select_submissions(session, teacher, grade, class_nums, attempt, restrict_classes=None):
    queryset = session.quizsubmission_set.filter(status__in=SETTLED_STATUSES)
    queryset = scope_by_grade(queryset, teacher, 'grade')
    if grade:
        queryset = queryset.filter(grade=grade)
    if class_nums:
        queryset = queryset.filter(class_num_snapshot__in=class_nums)
    elif restrict_classes:
        # 指定班级发布的场次：不选班级（全年级）时也只统计发布范围内的班级。
        queryset = queryset.filter(
            class_num_snapshot__in=[str(value) for value in restrict_classes if str(value).strip()],
        )

    grouped = {}
    for submission in queryset.order_by('user_id', 'attempt_no', 'id'):
        grouped.setdefault(submission.user_id, []).append(submission)

    selected = []
    for rows in grouped.values():
        if attempt == 'first':
            selected.append(min(rows, key=lambda row: (row.attempt_no, row.id)))
        else:
            selected.append(max(rows, key=lambda row: (
                row.score if row.score is not None else float('-inf'),
                row.attempt_no, row.id,
            )))
    return selected


def _count_answers(entries, selected, operation_only=False):
    key_to_entry = {row['key']: row for row in entries}
    counters = {row['key']: [0, 0] for row in entries}
    summary_index = {row.get('summary'): row['key'] for row in entries if row.get('summary')}

    for submission in selected:
        answers = submission.answers
        seen = set()
        for item in (submission.snapshot_json or {}).get('questions') or []:
            if not isinstance(item, dict):
                continue
            if operation_only and (item.get('kind') or 'choice') == 'choice':
                continue
            key = _item_key(item, summary_index)
            if not key or key in seen:
                continue
            seen.add(key)
            entry = key_to_entry.get(key)
            if entry is None:
                entry = _historical_entry(key, item, len(entries) + 1)
                entries.append(entry)
                key_to_entry[key] = entry
                counters[key] = [0, 0]
            counters[key][0] += 1
            if answer_ratio(item, answers.get(item.get('item_id'))) >= 1.0:
                counters[key][1] += 1
    return counters


def _public_items(entries, counters):
    return [{
        'key': row['key'],
        'ordinal': row['ordinal'],
        'section_label': row['section_label'],
        'scenario_label': row.get('scenario_label'),
        'kind': row['kind'],
        'summary': row['summary'],
        'difficulty': row.get('difficulty') or '',
        'knowledge_point': row.get('knowledge_point') or '',
        'drawn_count': counters.get(row['key'], (0, 0))[0],
        'correct_count': counters.get(row['key'], (0, 0))[1],
    } for row in entries]


# ─── API ─────────────────────────────────────────────────────────────────────

class AnswerAnalysisSessionListView(APIView):
    """GET /api/admin/info/answer-analysis/sessions/

    除场次列表外，一并带上每场的内容年级与大单元，以及年级→班级映射，
    让前端可以按「课程→年级→班级→大单元→小测」级联筛选。
    """
    permission_classes = [IsTeacher]

    def get(self, request):
        from .views import _teacher_sessions

        sessions = _teacher_sessions(request.user).filter(
            status__in=(QuizSession.STATUS_OPEN, QuizSession.STATUS_CLOSED),
        ).prefetch_related(
            'units__parent', 'operation_questions__unit__parent',
        ).order_by('-created_at')
        return Response({
            'sessions': [{
                'id': row.pk,
                'title': row.title,
                'status': row.status,
                'grades': _session_grade_values(row),
                'units': _session_big_units(row),
            } for row in sessions],
            'grade_classes': _grade_class_map(request.user),
        })


class AnswerAnalysisFiltersView(APIView):
    """GET /api/admin/info/answer-analysis/sessions/<id>/filters/"""
    permission_classes = [IsTeacher]

    def get(self, request, session_id):
        session = _authorized_session(request.user, session_id)
        if not session or session.status not in (QuizSession.STATUS_OPEN, QuizSession.STATUS_CLOSED):
            return error_response('session_not_found', '小测不存在', 404)
        try:
            grades = _candidate_grades(session, request.user)
        except TeacherScopeError as exc:
            return scope_error_response(exc)
        return Response({'grades': [{
            'value': grade,
            'label': grade,
            'classes': [
                {'value': value, 'label': f'{value}班'}
                for value in _allowed_classes(session, request.user, grade)
            ],
        } for grade in grades]})


class AnswerAnalysisView(APIView):
    """GET /api/admin/info/answer-analysis/sessions/<id>/"""
    permission_classes = [IsTeacher]

    def get(self, request, session_id):
        session = _authorized_session(request.user, session_id)
        if not session or session.status not in (QuizSession.STATUS_OPEN, QuizSession.STATUS_CLOSED):
            return error_response('session_not_found', '小测不存在', 404)

        try:
            grade = require_teacher_grade(request.user, request.query_params.get('grade'))
        except TeacherScopeError as exc:
            return scope_error_response(exc)

        # 目录解析先于班级和答卷筛选
        entries, rebuilt = resolve_catalog(session, request.user)

        attempt = request.query_params.get('attempt') or 'first'
        if attempt not in ATTEMPT_MODES:
            return error_response('invalid_attempt', '答卷口径必须是 first 或 best', 400)

        allowed = _allowed_classes(session, request.user, grade)
        raw_classes = _clean_classes(request.query_params.getlist('class_num'))
        unknown = [value for value in raw_classes if value not in allowed]
        if unknown:
            return error_response('invalid_class', '班级不在当前场次范围内', 400)
        class_nums = raw_classes

        selected = _select_submissions(
            session, request.user, grade, class_nums, attempt,
            restrict_classes=session.visible_classes or None,
        )
        valid = []
        missing = 0
        for submission in selected:
            items = (submission.snapshot_json or {}).get('questions') or []
            if not isinstance(items, list) or not items:
                missing += 1
            else:
                valid.append((submission, items))

        counters = _count_answers(
            entries, [submission for submission, _ in valid],
            operation_only=is_operation_only(session),
        )
        return Response({
            'session_id': session.pk,
            'session_title': session.title,
            'filters': {
                'grade': grade,
                'grade_label': grade,
                'class_nums': class_nums,
                'class_labels': [f'{value}班' for value in class_nums],
                'attempt': attempt,
            },
            'selected_count': len(selected),
            'sample_count': len(valid),
            'missing_snapshot_count': missing,
            'question_scope': {
                'mode': 'rebuilt' if rebuilt else 'catalog',
                'label': REBUILT_LABEL if rebuilt else CATALOG_LABEL,
                'rebuilt': rebuilt,
            },
            'items': _public_items(entries, counters),
        })
