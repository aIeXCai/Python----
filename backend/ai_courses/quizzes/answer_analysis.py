"""Teacher answer analysis for AI quizzes.

The public response follows the same contract as the information-technology
course.  Only aggregate question counts leave this module: no answers, student
identity, source code, hidden tests or option mappings are exposed.
"""

from collections import defaultdict

from users.grade_levels import CANONICAL_GRADES
from users.scopes import TeacherScopeError, require_teacher_grade

from ..models import AUDIENCE_ALL_SCHOOL, AUDIENCE_GRADE_ALL, AIQuizSession, AIUnit
from .analytics import (
    FINAL_STATUSES,
    _attempts,
    _participants,
    _programming_scores,
    _session,
)
from .services import AIQuizServiceError, scoped_quizzes


_DIFFICULTIES = {'easy', 'medium', 'hard'}
_HISTORICAL_LABEL = '历史题目'
_NO_UNIT_SORT = (999999, 999999, 999999, 999999)


def _string(value):
    return str(value).strip() if value is not None else ''


def _summary(value, limit=80):
    text = ' '.join(_string(value).split())
    if len(text) > limit:
        return text[:limit].rstrip() + '…'
    return text


def _difficulty(value):
    return value if value in _DIFFICULTIES else ''


def _class_label(class_num):
    return f'{class_num}班'


def _natural_key(value):
    text = _string(value)
    try:
        return 0, int(text), text
    except ValueError:
        return 1, 0, text.casefold()


def _teacher_grade(actor):
    try:
        return require_teacher_grade(actor, None)
    except TeacherScopeError as exc:
        status_code = 400 if exc.code == 'invalid_grade' else 403
        raise AIQuizServiceError(
            exc.message, code=exc.code, status_code=status_code,
        ) from exc


def _session_big_units(quiz):
    """场次选择题小节所属的大单元（无父单元时单元自身即大单元）。"""
    collected = {}
    for unit in quiz.choice_units.all():
        big = unit.parent or unit
        collected.setdefault(big.pk, {
            'id': big.pk,
            'label': big.display_name or big.name,
            'order': big.order,
        })
    ordered = sorted(collected.values(), key=lambda row: (row['order'], row['id']))
    return [{'id': row['id'], 'label': row['label']} for row in ordered]


def analysis_sessions(actor):
    """Sessions the teacher may analyse: published, not archived.

    Each row also carries the content grades and big units of the quiz so the
    page can chain 「课程→年级→班级→大单元→小测」.  ``grade_classes`` is the
    union of every listed quiz, letting the class picker work before a quiz is
    chosen.
    """
    quizzes = scoped_quizzes(actor, include_archived=False).filter(
        status__in=(AIQuizSession.STATUS_OPEN, AIQuizSession.STATUS_CLOSED),
    ).prefetch_related('choice_units__parent')
    rows = []
    grade_classes = defaultdict(set)
    for quiz in quizzes:
        try:
            grades, classes = _session_scope(actor, quiz)
        except AIQuizServiceError:
            grades, classes = [], {}
        content_grade = _string(quiz.content_grade)
        if content_grade and content_grade not in grades:
            grades = [g for g in CANONICAL_GRADES if g in (set(grades) | {content_grade})]
        for grade, values in classes.items():
            grade_classes[grade].update(value for value in values if _string(value))
        rows.append({
            'id': quiz.pk,
            'title': quiz.title,
            'status': quiz.status,
            'grades': list(grades),
            'units': _session_big_units(quiz),
        })
    return {
        'sessions': rows,
        'grade_classes': {
            grade: sorted(values, key=_natural_key)
            for grade, values in grade_classes.items() if values
        },
    }


def _session_scope(actor, session):
    """Return ``(grades, {grade: classes})`` allowed for this teacher/session.

    Sources are the active audience rules, participating students and attempt
    identity snapshots, always narrowed to the teacher's grade scope.
    """
    grade_scope = _teacher_grade(actor)
    rules = list(session.audience_rules.filter(is_active=True))
    all_school = any(rule.scope_type == AUDIENCE_ALL_SCHOOL for rule in rules)
    audience_grades = set()
    whole_grades = set()
    audience_classes = defaultdict(set)
    for rule in rules:
        grade = _string(rule.grade)
        if rule.scope_type == AUDIENCE_ALL_SCHOOL or not grade:
            continue
        audience_grades.add(grade)
        if rule.scope_type == AUDIENCE_GRADE_ALL:
            whole_grades.add(grade)
        elif rule.scope_type == AUDIENCE_CLASS:
            class_num = _string(rule.class_num)
            if class_num:
                audience_classes[grade].add(class_num)

    allowed_grades = set(CANONICAL_GRADES) if all_school else set(audience_grades)
    if grade_scope:
        allowed_grades &= {grade_scope}

    observed = defaultdict(set)
    participants = _participants(session)
    if grade_scope:
        participants = participants.filter(grade=grade_scope)
    for grade, class_num in participants.values_list('grade', 'class_num'):
        grade, class_num = _string(grade), _string(class_num)
        if grade in allowed_grades and class_num:
            observed[grade].add(class_num)
    for attempt in _attempts(session):
        grade = _string(attempt.grade) or _string(getattr(attempt.user, 'grade', ''))
        class_num = _string(attempt.class_num) or _string(getattr(attempt.user, 'class_num', ''))
        if grade in allowed_grades and class_num:
            observed[grade].add(class_num)

    classes = {}
    for grade in allowed_grades:
        if all_school or grade in whole_grades:
            classes[grade] = set(observed.get(grade, set()))
        else:
            classes[grade] = set(audience_classes.get(grade, set()))
            classes[grade] |= observed.get(grade, set()) & audience_classes.get(grade, set())

    grades = [grade for grade in CANONICAL_GRADES if grade in allowed_grades]
    return grades, {
        grade: sorted(classes.get(grade, set()), key=_natural_key) for grade in grades
    }


def analysis_filters(actor, session_id):
    session = _session(actor, session_id)
    grades, classes = _session_scope(actor, session)
    return {
        'grades': [
            {
                'value': grade,
                'label': grade,
                'classes': [
                    {'value': class_num, 'label': _class_label(class_num)}
                    for class_num in classes[grade]
                ],
            }
            for grade in grades
        ],
    }


def _unit_info(unit_ids):
    labels, sort_keys = {}, {}
    unit_ids = [unit_id for unit_id in unit_ids if unit_id is not None]
    if not unit_ids:
        return labels, sort_keys
    for unit in AIUnit.objects.filter(pk__in=unit_ids).select_related('parent'):
        parent = unit.parent
        labels[unit.pk] = (
            f'{parent.display_name} / {unit.display_name}' if parent else unit.display_name
        )
        sort_keys[unit.pk] = (
            parent.order if parent else 999999,
            parent.pk if parent else 999999,
            unit.order,
            unit.pk,
        )
    return labels, sort_keys


def _choice_aliases(item):
    aliases = set()
    question_id = item.get('source_question_id')
    version = item.get('source_version')
    if question_id is not None and version is not None:
        aliases.add(f'choice:{question_id}:{version}')
    item_id = item.get('item_id')
    if item_id:
        aliases.add(f'choice:item:{item_id}')
    return aliases


def _programming_aliases(item):
    aliases = set()
    problem_id = item.get('source_problem_id')
    version = item.get('source_management_version')
    item_id = item.get('item_id')
    if problem_id:
        if version:
            aliases.add(f'programming:{problem_id}:{version}')
        aliases.add(f'programming:{problem_id}:')
    if item_id:
        aliases.add(f'programming:item:{item_id}')
    return aliases


def _snapshot_aliases(item):
    if item.get('type') == 'choice':
        return _choice_aliases(item)
    if item.get('type') == 'programming':
        return _programming_aliases(item)
    return set()


def _primary_key(item, kind):
    if kind == 'choice':
        question_id = item.get('source_question_id')
        version = item.get('source_version')
        if question_id is not None and version is not None:
            return f'choice:{question_id}:{version}'
        item_id = item.get('item_id')
        return f'choice:item:{item_id}' if item_id else ''
    problem_id = item.get('source_problem_id')
    version = item.get('source_management_version')
    if problem_id and version:
        return f'programming:{problem_id}:{version}'
    item_id = item.get('item_id')
    if item_id:
        return f'programming:item:{item_id}'
    return f'programming:{problem_id}:' if problem_id else ''


def _new_row(*, key, section_label, kind, summary, difficulty, aliases, sort,
             position=0, knowledge_point='', blueprint_index=0):
    return {
        'key': key,
        'section_label': section_label,
        'scenario_label': None,
        'kind': kind,
        'summary': summary,
        'difficulty': difficulty,
        'knowledge_point': knowledge_point,
        'drawn_count': 0,
        'correct_count': 0,
        '_aliases': aliases,
        '_sort': sort,
        '_position': position,
        '_blueprint_index': blueprint_index,
    }


def _int_or_none(value):
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _build_catalog(session, attempts):
    """Build question rows from the blueprint, falling back to snapshots.

    The sort key never uses the string ``key`` as a tie-breaker: numeric IDs
    such as 10 would then sort before 9.  Choices are ordered by the section
    tree and their original ``choice_pool`` index, programming items by
    ``position`` and their blueprint index, and extra snapshot questions by
    section/first appearance after the blueprint ones.
    """
    blueprint = session.blueprint_json if isinstance(session.blueprint_json, dict) else {}
    complete = (
        session.blueprint_version > 0
        and isinstance(blueprint.get('choice_pool'), list)
        and isinstance(blueprint.get('programming_items'), list)
    )
    rows = []
    if complete:
        for blueprint_index, pool_item in enumerate(blueprint['choice_pool']):
            if not isinstance(pool_item, dict):
                continue
            question_id = pool_item.get('source_question_id')
            version = pool_item.get('source_version')
            key = (
                f'choice:{question_id}:{version}'
                if question_id is not None and version is not None
                else _primary_key(pool_item, 'choice')
            )
            row = _new_row(
                key=key,
                section_label='',
                kind='choice',
                summary=_summary(pool_item.get('text')),
                difficulty=_difficulty(pool_item.get('difficulty')),
                aliases=_choice_aliases(pool_item),
                sort=(),
                knowledge_point=_string(pool_item.get('category')),
                blueprint_index=blueprint_index,
            )
            row['_unit_id'] = _int_or_none(pool_item.get('unit_id'))
            rows.append(row)
        for blueprint_index, item in enumerate(blueprint['programming_items']):
            if not isinstance(item, dict):
                continue
            rows.append(_new_row(
                key=_primary_key(item, 'programming'),
                section_label=None,
                kind='programming',
                summary=_summary(item.get('title') or item.get('description')),
                difficulty='',
                aliases=_programming_aliases(item),
                sort=(),
                position=item.get('position') or blueprint_index + 1,
                blueprint_index=blueprint_index,
            ))

    snapshot_items = []
    for attempt in attempts:
        items = (attempt.snapshot_json or {}).get('items') or []
        if not isinstance(items, list):
            continue
        for item in items:
            if isinstance(item, dict) and item.get('type') in ('choice', 'programming'):
                snapshot_items.append(item)

    unit_ids = [row['_unit_id'] for row in rows if row.get('_unit_id') is not None]
    if not complete:
        unit_ids.extend(
            _int_or_none(item.get('unit_id'))
            for item in snapshot_items
            if item.get('type') == 'choice' and _int_or_none(item.get('unit_id')) is not None
        )
    labels, sort_keys = _unit_info(unit_ids)

    alias_index = {}
    for row in rows:
        for alias in row['_aliases']:
            alias_index.setdefault(alias, row)
        if row['kind'] == 'choice':
            unit_id = row.get('_unit_id')
            row['section_label'] = labels.get(unit_id, _HISTORICAL_LABEL)
            section_key = sort_keys.get(unit_id, _NO_UNIT_SORT)
            # 0=blueprint question, 1=extra question in the same section.
            row['_sort'] = (0, *section_key, 0, row['_blueprint_index'])
        else:
            row['_sort'] = (1, *_natural_key(row['_position']), row['_blueprint_index'])

    seen = 0
    for item in snapshot_items:
        aliases = _snapshot_aliases(item)
        if not aliases:
            continue
        matched = next((alias_index[a] for a in aliases if a in alias_index), None)
        if matched is not None:
            # Never overwrite an existing knowledge point; only fill a blank one.
            if matched['kind'] == 'choice' and not matched.get('knowledge_point'):
                category = _string(item.get('category'))
                if category:
                    matched['knowledge_point'] = category
            continue
        seen += 1
        kind = item.get('type')
        if kind == 'choice':
            unit_id = _int_or_none(item.get('unit_id'))
            section_label = labels.get(unit_id, _HISTORICAL_LABEL)
            if unit_id in sort_keys:
                sort = (0, *sort_keys[unit_id], 1, seen)
            else:
                sort = (2, 0, seen)
            knowledge_point = _string(item.get('category'))
            summary = _summary(item.get('text'))
            difficulty = _difficulty(item.get('difficulty'))
        else:
            section_label = _HISTORICAL_LABEL
            sort = (2, 1, seen)
            knowledge_point = ''
            summary = _summary(item.get('title') or item.get('description'))
            difficulty = ''
        row = _new_row(
            key=_primary_key(item, kind),
            section_label=section_label,
            kind=kind,
            summary=summary,
            difficulty=difficulty,
            aliases=aliases,
            sort=sort,
            knowledge_point=knowledge_point,
        )
        rows.append(row)
        for alias in aliases:
            alias_index.setdefault(alias, row)

    rows.sort(key=lambda row: row['_sort'])
    return rows, alias_index, not complete


def _count_answers(rows, alias_index, attempts):
    scores = _programming_scores([attempt.pk for attempt in attempts])
    sample_count = 0
    missing_count = 0
    for attempt in attempts:
        items = (attempt.snapshot_json or {}).get('items') or []
        if not isinstance(items, list) or not items:
            missing_count += 1
            continue
        sample_count += 1
        drawn, correct = set(), set()
        answers = attempt.answers_json or {}
        for item in items:
            if not isinstance(item, dict):
                continue
            row = next(
                (alias_index[a] for a in _snapshot_aliases(item) if a in alias_index), None,
            )
            if row is None:
                continue
            drawn.add(row['key'])
            if item.get('type') == 'choice':
                selected = answers.get(item.get('item_id'))
                if selected and selected == item.get('correct_display_option'):
                    correct.add(row['key'])
            elif item.get('type') == 'programming':
                values = scores.get((attempt.pk, item.get('item_id')), [])
                if any(value is not None and value >= 100 for value in values):
                    correct.add(row['key'])
        for row in rows:
            if row['key'] in drawn:
                row['drawn_count'] += 1
            if row['key'] in correct:
                row['correct_count'] += 1
    return len(attempts), sample_count, missing_count


def _select_grade(actor, requested_grade, available_grades):
    if requested_grade:
        try:
            grade = require_teacher_grade(actor, requested_grade)
        except TeacherScopeError as exc:
            status_code = 400 if exc.code == 'invalid_grade' else 403
            raise AIQuizServiceError(
                exc.message, code=exc.code, status_code=status_code,
            ) from exc
    else:
        grade = _teacher_grade(actor)
        if grade is None and len(available_grades) == 1:
            grade = available_grades[0]
    if grade and grade not in available_grades:
        raise AIQuizServiceError('年级不在小测范围内', code='invalid_grade', status_code=400)
    return grade


def _select_classes(requested, grade, available_grades, available_classes):
    class_nums = list(dict.fromkeys(_string(value) for value in (requested or []) if _string(value)))
    if not class_nums:
        return class_nums
    authorized = set()
    for item in ([grade] if grade else available_grades):
        authorized |= set(available_classes.get(item, set()))
    invalid = [value for value in class_nums if value not in authorized]
    if invalid:
        raise AIQuizServiceError('班级不在可分析范围内', code='invalid_class', status_code=400)
    return class_nums


def _selected_attempts(session, actor, *, grade, class_nums, attempt_mode):
    participants = _participants(session)
    teacher_grade = _teacher_grade(actor)
    if teacher_grade:
        participants = participants.filter(grade=teacher_grade)
    participant_ids = set(participants.values_list('id', flat=True))

    by_user = defaultdict(list)
    for attempt in _attempts(session, participant_ids):
        if attempt.status not in FINAL_STATUSES or attempt.total_score is None:
            continue
        attempt_grade = _string(attempt.grade) or _string(getattr(attempt.user, 'grade', ''))
        attempt_class = _string(attempt.class_num) or _string(getattr(attempt.user, 'class_num', ''))
        if grade and attempt_grade != grade:
            continue
        if class_nums and attempt_class not in class_nums:
            continue
        by_user[attempt.user_id].append(attempt)

    selected = []
    for values in by_user.values():
        if attempt_mode == 'first':
            selected.append(min(values, key=lambda item: (item.attempt_no, item.pk)))
        else:
            selected.append(max(values, key=lambda item: (item.total_score, item.attempt_no, item.pk)))
    return sorted(selected, key=lambda item: (item.user_id, item.pk))


def _catalog_attempts(session, actor, grades, classes):
    """整场教师可见范围内的历史快照答卷，仅用于建立稳定的题目目录。

    与选卷口径无关：这里不按年级/班级筛选条件收窄，也不要求已结算状态，
    只要快照里有题目即可。按 ``(user_id, pk)`` 排序保证首次出现顺序确定。
    """
    grade_set = set(grades)
    visible = []
    for attempt in _attempts(session):
        attempt_grade = _string(attempt.grade) or _string(getattr(attempt.user, 'grade', ''))
        if attempt_grade not in grade_set:
            continue
        allowed_classes = classes.get(attempt_grade, set())
        attempt_class = _string(attempt.class_num) or _string(getattr(attempt.user, 'class_num', ''))
        if attempt_class not in allowed_classes:
            continue
        items = (attempt.snapshot_json or {}).get('items')
        if not isinstance(items, list) or not items:
            continue
        visible.append(attempt)
    return sorted(visible, key=lambda attempt: (attempt.user_id, attempt.pk))


def analysis_detail(actor, session_id, *, grade=None, class_nums=None, attempt='first'):
    session = _session(actor, session_id)
    if attempt not in ('first', 'best'):
        raise AIQuizServiceError('答卷口径无效', code='invalid_attempt', status_code=400)
    available_grades, available_classes = _session_scope(actor, session)
    grade = _select_grade(actor, grade, available_grades)
    class_nums = _select_classes(class_nums, grade, available_grades, available_classes)
    # 目录先于选卷解析：整场历史快照决定清单与序号，筛选只影响计数。
    catalog_attempts = _catalog_attempts(session, actor, available_grades, available_classes)
    rows, alias_index, rebuilt = _build_catalog(session, catalog_attempts)
    selected = _selected_attempts(
        session, actor, grade=grade, class_nums=class_nums, attempt_mode=attempt,
    )
    selected_count, sample_count, missing_count = _count_answers(rows, alias_index, selected)

    items = [
        {
            'key': row['key'],
            'ordinal': ordinal,
            'section_label': row['section_label'],
            'scenario_label': row['scenario_label'],
            'kind': row['kind'],
            'summary': row['summary'],
            'difficulty': row['difficulty'],
            'knowledge_point': row.get('knowledge_point') or '',
            'drawn_count': row['drawn_count'],
            'correct_count': row['correct_count'],
        }
        for ordinal, row in enumerate(rows, 1)
    ]
    return {
        'session_id': session.pk,
        'session_title': session.title,
        'filters': {
            'grade': grade,
            'grade_label': grade,
            'class_nums': class_nums,
            'class_labels': [_class_label(value) for value in class_nums],
            'attempt': attempt,
        },
        'selected_count': selected_count,
        'sample_count': sample_count,
        'missing_snapshot_count': missing_count,
        'question_scope': {
            'mode': 'rebuilt' if rebuilt else 'blueprint',
            'label': '按现存快照重建（蓝图不完整）' if rebuilt else '发布蓝图题库',
            'rebuilt': rebuilt,
        },
        'items': items,
    }
