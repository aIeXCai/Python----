import json
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import Max
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from .models import QuizSession, QuizSubmission
from .quiz_snapshot import SnapshotBuildError, build_quiz_snapshot


GRACE_SECONDS = 5
SETTLED_STATUSES = (
    QuizSubmission.STATUS_SUBMITTED,
    QuizSubmission.STATUS_TIMED_OUT,
)


class QuizServiceError(Exception):
    def __init__(self, code, message, http_status=400, **extra):
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status
        self.extra = extra


def canonical_answers(answers):
    return json.dumps(answers, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


# 作答期间学生能看到的 HTML 答案字段：逐空结果和参考答案都不在其中
HTML_ANSWER_PUBLIC_FIELDS = ('filename', 'file_version', 'saved_at')


def student_answers(attempt):
    """学生作答中可见的答案投影。

    HTML 题的摘要里带着逐空判定（含 expected），那是判分依据，
    作答期间只该让学生看到「传了哪个文件、第几版、什么时候存的」。
    """
    answers = attempt.answers
    items = (attempt.snapshot_json or {}).get('questions', [])
    html_ids = {
        item['item_id'] for item in items if item.get('kind') == 'html_programming'
    }
    if not html_ids:
        return answers
    projected = {}
    for key, value in answers.items():
        if key in html_ids and isinstance(value, dict):
            projected[key] = {
                field: value[field] for field in HTML_ANSWER_PUBLIC_FIELDS if field in value
            }
        else:
            projected[key] = value
    return projected


def ensure_student(user):
    if not user.is_authenticated or user.role != 'student':
        raise QuizServiceError('student_role_required', '当前账号没有学生作答权限', 403)


def ensure_student_can_access(user, session):
    ensure_student(user)
    visible_grades = session.visible_grades or []
    if visible_grades and user.grade not in visible_grades:
        raise QuizServiceError('quiz_grade_forbidden', '无权限访问该小测', 403)
    visible_classes = {str(value) for value in (session.visible_classes or [])}
    if visible_classes and str(user.class_num or '') not in visible_classes:
        raise QuizServiceError('quiz_class_forbidden', '无权限访问该小测', 403)


def time_stop_bonus_seconds(attempt, now=None):
    """「时间静止」暂停中时，可抵扣超时的秒数（不超过剩余额度）。

    暂停期间 deadline 不动，靠这段 bonus 让「剩余时间」保持冻结、超时判定顺延，
    这样学生暂停后即使关掉页面，回来也不会被算成超时（额度用完才恢复走表）。
    """
    state = (attempt.hex_effects or {}).get('time_stop') or {}
    paused_at = state.get('paused_at')
    if not paused_at:
        return 0
    quota_left = int(state.get('quota') or 0) - int(state.get('used') or 0)
    if quota_left <= 0:
        return 0
    started = parse_datetime(paused_at)
    if not started:
        return 0
    now = now or timezone.now()
    return min(max(0, int((now - started).total_seconds())), quota_left)


def _effective_deadline(attempt, now=None):
    """计入「时间静止」暂停补偿后，真正生效的截止时刻。"""
    if not attempt.deadline_at:
        return None
    return attempt.deadline_at + timedelta(seconds=time_stop_bonus_seconds(attempt, now))


def _deadline_with_grace(attempt, now=None):
    end = _effective_deadline(attempt, now)
    if not end:
        return None
    return end + timedelta(seconds=GRACE_SECONDS)


def _is_past_grace(attempt, now):
    end = _deadline_with_grace(attempt, now)
    return bool(end and now > end)


def _remaining_seconds(attempt, now=None):
    end = _effective_deadline(attempt, now)
    if not end:
        return None
    now = now or timezone.now()
    return max(0, int((end - now).total_seconds()))


def _answer_error(position, message):
    return QuizServiceError(
        'invalid_answers', f'第 {position} 题{message}', 400, position=position,
    )


def _normalize_operation_answer(item, raw_answer, position):
    """按 kind 校验操作题答案结构。

    只做结构校验，不判对错：非法 id 一律 400 报出题号，不静默丢弃——
    静默丢弃的后果是学生明明连了线却按"未作答"判 0 分。
    """
    kind = item.get('kind')
    if kind == 'single_choice':
        answer = str(raw_answer).strip().upper()
        if answer not in (item.get('options') or {}):
            raise _answer_error(position, '的答案不是本题选项')
        return answer

    if kind in ('match', 'choice_match'):
        if not isinstance(raw_answer, dict):
            raise _answer_error(position, '的答案必须是「题目 → 选项」的映射')
        if kind == 'match':
            left_ids = {row['id'] for row in item.get('left') or []}
            right_ids = {row['id'] for row in item.get('right') or []}
        else:
            left_ids = {group['id'] for group in item.get('groups') or []}
            right_ids = {
                option['id']
                for group in item.get('groups') or []
                for option in group.get('options') or []
            }
        cleaned = {}
        for key, value in raw_answer.items():
            key, value = str(key), str(value)
            if key not in left_ids:
                raise _answer_error(position, '的答案包含不存在的题目编号')
            if value not in right_ids:
                raise _answer_error(position, '的答案包含不存在的选项编号')
            cleaned[key] = value
        if kind == 'match' and len(set(cleaned.values())) != len(cleaned):
            # 左项是唯一键、配对数 = 右项数，同一个右项被连两次必然有一项没连
            raise _answer_error(position, '的连线有重复的右项')
        return cleaned

    if kind == 'order':
        if not isinstance(raw_answer, list):
            raise _answer_error(position, '的排序答案必须是数组')
        step_ids = {row['id'] for row in item.get('steps') or []}
        picked = [str(value) for value in raw_answer]
        if any(value not in step_ids for value in picked):
            raise _answer_error(position, '的排序答案包含不存在的步骤编号')
        if len(set(picked)) != len(picked):
            raise _answer_error(position, '的排序答案有重复步骤')
        return picked

    raise _answer_error(position, '的题型不支持')


def _merge_html_answers(attempt, answers):
    """把服务端已保存的 HTML 摘要并回答案，并丢掉客户端传来的 HTML 键。

    HTML 题的答案只可能由上传接口写入：文件落在 ``HtmlQuizUpload``，
    ``answers_json`` 里只是一份服务端生成的摘要。普通答题自动保存不带这个键，
    如果直接整体覆盖就会把上传记录抹掉（学生明明传了文件却按未作答判 0 分）。
    """
    items = (attempt.snapshot_json or {}).get('questions', [])
    html_ids = {
        item['item_id'] for item in items if item.get('kind') == 'html_programming'
    }
    if not html_ids:
        return answers
    merged = {key: value for key, value in answers.items() if key not in html_ids}
    existing = attempt.answers
    for item_id in html_ids:
        if item_id in existing:
            merged[item_id] = existing[item_id]
    return merged


def _normalize_answers(attempt, answers):
    if not isinstance(answers, dict):
        raise QuizServiceError('invalid_answers', '答案格式不正确', 400)
    snapshot_items = (attempt.snapshot_json or {}).get('questions', [])
    by_id = {item['item_id']: item for item in snapshot_items}
    normalized = {}
    for raw_item_id, raw_answer in answers.items():
        item_id = str(raw_item_id)
        if item_id not in by_id:
            raise QuizServiceError('unknown_quiz_item', '答案包含不属于本次试卷的题目', 400)
        if raw_answer in (None, '', [], {}):
            continue
        item = by_id[item_id]
        kind = item.get('kind', 'choice')
        position = item.get('position', 0)
        if kind == 'html_programming':
            # HTML 题不走答案保存：内容由上传接口落在文件记录里，这里收下会被覆盖
            continue
        if kind == 'choice':
            answer = str(raw_answer).upper()
            if answer not in ('A', 'B', 'C', 'D'):
                raise _answer_error(position, '的答案选项必须为 A、B、C 或 D')
            normalized[item_id] = answer
        elif kind == 'single_choice':
            normalized[item_id] = _normalize_operation_answer(item, raw_answer, position)
        elif kind in ('match', 'choice_match', 'order'):
            normalized[item_id] = _normalize_operation_answer(item, raw_answer, position)
    return normalized


def _store_backup_answers(attempt, answers, requested):
    if attempt.hex_card != 'double_insurance':
        if requested:
            raise QuizServiceError('hex_card_mismatch', '当前海克斯不能设置备选答案', 409)
        return
    effects = attempt.hex_effects or {}
    if requested is None:
        # 兼容旧客户端，主选被移除或改成备选时自动恢复该名额。
        backups = {item_id: option for item_id, option in effects.get('backup_answers', {}).items()
                   if answers.get(item_id) and answers[item_id] != option}
    else:
        backups = _normalize_answers(attempt, requested)
        if len(backups) > 2:
            raise QuizServiceError('hex_backup_limit', '最多给两题设置备选答案', 400)
        if any(not answers.get(item_id) or answers[item_id] == option for item_id, option in backups.items()):
            raise QuizServiceError('invalid_backup_answer', '请先选择主答案，备选要与主选不同', 400)
    attempt.hex_effects = {**effects, 'backup_answers': backups}


def attempt_student_payload(attempt, *, created=False):
    from .quiz_snapshot import student_snapshot_questions
    from .hex_services import hex_state

    now = timezone.now()
    return {
        'attempt_id': attempt.pk,
        'created': created,
        'status': attempt.status,
        'revision': attempt.answer_revision,
        'server_time': now,
        'started_at': attempt.started_at,
        'deadline_at': attempt.deadline_at,
        'remaining_seconds': _remaining_seconds(attempt, now),
        'saved_answers': student_answers(attempt),
        'quiz': {
            'id': attempt.session_id,
            'title': (attempt.snapshot_json or {}).get('session_title') or attempt.session.title,
            'num_questions': (attempt.snapshot_json or {}).get('question_count', 0),
            'time_limit': attempt.session.time_limit,
            'hex_enabled': bool(attempt.session.hex_enabled),
        },
        'questions': student_snapshot_questions(attempt.snapshot_json or {}),
        'hex': hex_state(attempt),
    }


def _settle_locked(attempt, *, now, reason, final_answers=None, revision=None, backup_answers=None):
    if attempt.status in SETTLED_STATUSES:
        return attempt
    if attempt.status != QuizSubmission.STATUS_IN_PROGRESS:
        raise QuizServiceError('attempt_not_active', '本次作答不可提交', 409)

    past_grace = _is_past_grace(attempt, now)
    use_final = reason == 'submitted' and not past_grace and final_answers is not None
    if use_final:
        if revision != attempt.answer_revision:
            raise QuizServiceError(
                'attempt_revision_conflict', '作答版本已变化，请重新加载', 409,
                current_revision=attempt.answer_revision,
            )
        answers = _normalize_answers(attempt, final_answers)
        answers = _merge_html_answers(attempt, answers)
        _store_backup_answers(attempt, answers, backup_answers)
    else:
        answers = attempt.answers

    snapshot_items = (attempt.snapshot_json or {}).get('questions', [])
    if attempt.snapshot_version != 1 or not snapshot_items:
        raise QuizServiceError('legacy_attempt_read_only', '历史作答不能重新结算', 409)

    from .hex_services import settle_score
    status = (
        QuizSubmission.STATUS_SUBMITTED
        if reason == 'submitted' and not past_grace
        else QuizSubmission.STATUS_TIMED_OUT
    )
    correct_count, score, raw_score, applied, earned_points, max_points = settle_score(
        attempt, snapshot_items, answers, valid_submission=use_final,
    )
    attempt.answers_json = canonical_answers(answers)
    attempt.answer_revision += 1 if use_final else 0
    attempt.status = status
    attempt.score = score
    attempt.correct_count = correct_count
    attempt.total_count = len(snapshot_items)
    attempt.points = earned_points
    attempt.max_points = max_points
    attempt.raw_score = raw_score if attempt.hex_card else None
    attempt.submitted_at = now
    if applied:
        attempt.hex_effects = {**(attempt.hex_effects or {}), **applied}
    attempt.save(update_fields=[
        'answers_json', 'answer_revision', 'status', 'score', 'correct_count',
        'total_count', 'points', 'max_points',
        'raw_score', 'hex_effects', 'submitted_at', 'updated_at',
    ])
    from .hex_rewards import award_gold_reward, award_prismatic_rewards, award_purple_reward
    award_prismatic_rewards(attempt)
    award_purple_reward(attempt, snapshot_items, answers)
    award_gold_reward(attempt, snapshot_items, answers)
    # 积分：同场小测只认最高分，破纪录才补差（2026-11-24 定稿口径）。
    from points.services import safe_settle, settle_info_quiz
    safe_settle(settle_info_quiz, attempt, settled_at=now)
    return attempt


def start_or_resume_attempt(user, session_id):
    ensure_student(user)
    User = get_user_model()
    try:
        with transaction.atomic():
            try:
                session = QuizSession.objects.select_for_update().prefetch_related('units').get(
                    pk=session_id, archived_at__isnull=True,
                )
            except QuizSession.DoesNotExist as exc:
                raise QuizServiceError('quiz_not_found', '小测不存在', 404) from exc
            User.objects.select_for_update().get(pk=user.pk)
            if session.status != QuizSession.STATUS_OPEN:
                raise QuizServiceError('quiz_not_open', '小测当前未开放', 409)

            attempt = QuizSubmission.objects.select_for_update().filter(
                user=user, session=session, current_marker=True,
            ).first()
            now = timezone.now()
            if attempt:
                if attempt.status == QuizSubmission.STATUS_IN_PROGRESS and _is_past_grace(attempt, now):
                    attempt = _settle_locked(attempt, now=now, reason='timed_out')
                if attempt.status == QuizSubmission.STATUS_IN_PROGRESS:
                    return attempt, False

                # 已结算作答保留为历史；开放期间再次进入会生成全新随机试卷。
                attempt.current_marker = None
                attempt.save(update_fields=['current_marker', 'updated_at'])

            # 已开始的本人作答可继续；生成新作答时必须重新满足最新年级和班级范围。
            ensure_student_can_access(user, session)

            try:
                snapshot = build_quiz_snapshot(session)
            except SnapshotBuildError as exc:
                raise QuizServiceError('quiz_pool_insufficient', str(exc), 409) from exc
            latest_no = QuizSubmission.objects.filter(
                user=user, session=session,
            ).aggregate(value=Max('attempt_no'))['value'] or 0
            deadline = (
                now + timedelta(minutes=session.time_limit)
                if session.time_limit else None
            )
            attempt = QuizSubmission.objects.create(
                user=user,
                session=session,
                grade=user.grade or '',
                class_num_snapshot=user.class_num or '',
                student_number_snapshot=user.student_number or '',
                status=QuizSubmission.STATUS_IN_PROGRESS,
                attempt_no=latest_no + 1,
                current_marker=True,
                snapshot_version=1,
                snapshot_json=snapshot,
                answers_json='{}',
                answer_revision=0,
                started_at=now,
                deadline_at=deadline,
                submitted_at=None,
                total_count=snapshot['question_count'],
            )
            return attempt, True
    except IntegrityError:
        attempt = QuizSubmission.objects.filter(
            user=user, session_id=session_id, current_marker=True,
        ).select_related('session').first()
        if attempt:
            return attempt, False
        raise


def get_current_attempt(user, session_id, *, settle_expired=True):
    ensure_student(user)
    with transaction.atomic():
        attempt = QuizSubmission.objects.select_for_update().select_related('session').filter(
            user=user, session_id=session_id, current_marker=True,
        ).first()
        if not attempt:
            raise QuizServiceError('attempt_not_found', '尚未开始本次小测', 404)
        now = timezone.now()
        if settle_expired and attempt.status == QuizSubmission.STATUS_IN_PROGRESS and _is_past_grace(attempt, now):
            attempt = _settle_locked(attempt, now=now, reason='timed_out')
        return attempt


def save_answers(user, session_id, attempt_id, revision, answers, *, backup_answers=None):
    ensure_student(user)
    with transaction.atomic():
        attempt = QuizSubmission.objects.select_for_update().select_related('session').filter(
            pk=attempt_id, user=user, session_id=session_id, current_marker=True,
        ).first()
        if not attempt:
            raise QuizServiceError('attempt_not_found', '本次作答不存在', 404)
        now = timezone.now()
        if attempt.status in SETTLED_STATUSES:
            raise QuizServiceError('attempt_completed', '本次小测已经完成', 409, result_available=True)
        effective_deadline = _effective_deadline(attempt, now)
        if effective_deadline and now > effective_deadline:
            if _is_past_grace(attempt, now):
                _settle_locked(attempt, now=now, reason='timed_out')
            raise QuizServiceError(
                'attempt_deadline_reached', '作答时间已结束，不能再保存答案', 410,
                result_available=attempt.status in SETTLED_STATUSES,
            )
        if revision != attempt.answer_revision:
            raise QuizServiceError(
                'attempt_revision_conflict', '作答版本已变化，请重新加载', 409,
                current_revision=attempt.answer_revision,
            )
        normalized = _normalize_answers(attempt, answers)
        normalized = _merge_html_answers(attempt, normalized)
        _store_backup_answers(attempt, normalized, backup_answers)
        attempt.answers_json = canonical_answers(normalized)
        attempt.answer_revision += 1
        fields = ['answers_json', 'answer_revision', 'updated_at']
        if attempt.hex_card == 'double_insurance':
            fields.append('hex_effects')
        attempt.save(update_fields=fields)
        return attempt


def submit_attempt(user, session_id, attempt_id, revision, answers, *, backup_answers=None):
    ensure_student(user)
    with transaction.atomic():
        # 先锁场次，保证「全班同喜」先交与后交的两条路径不会互相漏查。
        QuizSession.objects.select_for_update().filter(pk=session_id).first()
        attempt = QuizSubmission.objects.select_for_update().select_related('session').filter(
            pk=attempt_id, user=user, session_id=session_id, current_marker=True,
        ).first()
        if not attempt:
            raise QuizServiceError('attempt_not_found', '本次作答不存在', 404)
        return _settle_locked(
            attempt,
            now=timezone.now(),
            reason='submitted',
            final_answers=answers,
            revision=revision,
            backup_answers=backup_answers,
        )


def close_session(teacher, session):
    with transaction.atomic():
        session = QuizSession.objects.select_for_update().get(pk=session.pk)
        if session.status == QuizSession.STATUS_CLOSED:
            return session
        if session.status != QuizSession.STATUS_OPEN:
            raise QuizServiceError('invalid_quiz_transition', '只有进行中的小测可以关闭', 409)
        now = timezone.now()
        session.status = QuizSession.STATUS_CLOSED
        session.closed_at = now
        session.save(update_fields=['status', 'closed_at', 'updated_at'])
        attempts = QuizSubmission.objects.select_for_update().filter(
            session=session,
            current_marker=True,
            status=QuizSubmission.STATUS_IN_PROGRESS,
        )
        for attempt in attempts.iterator():
            _settle_locked(attempt, now=now, reason='closed')
        return session


def settle_expired_attempts(*, session_ids=None):
    cutoff = timezone.now() - timedelta(seconds=GRACE_SECONDS)
    queryset = QuizSubmission.objects.filter(
        current_marker=True,
        status=QuizSubmission.STATUS_IN_PROGRESS,
        deadline_at__isnull=False,
        deadline_at__lt=cutoff,
    )
    if session_ids is not None:
        queryset = queryset.filter(session_id__in=session_ids)
    for attempt_id in list(queryset.values_list('id', flat=True)):
        with transaction.atomic():
            attempt = QuizSubmission.objects.select_for_update().filter(pk=attempt_id).first()
            if (
                attempt
                and attempt.status == QuizSubmission.STATUS_IN_PROGRESS
                and _is_past_grace(attempt, timezone.now())
            ):
                _settle_locked(attempt, now=timezone.now(), reason='timed_out')


def reset_attempt(teacher, session, student, reason):
    reason = (reason or '').strip()
    if not reason:
        raise QuizServiceError('reset_reason_required', '请填写重置原因', 400)
    if session.status != QuizSession.STATUS_OPEN:
        raise QuizServiceError('quiz_not_open', '只有进行中的小测可以重置作答', 409)
    with transaction.atomic():
        attempt = QuizSubmission.objects.select_for_update().filter(
            user=student, session=session, current_marker=True,
        ).first()
        if not attempt:
            raise QuizServiceError('attempt_not_found', '该学生没有可重置的作答', 404)
        attempt.status = QuizSubmission.STATUS_RESET
        attempt.current_marker = None
        attempt.reset_at = timezone.now()
        attempt.reset_by = teacher
        attempt.reset_reason = reason
        attempt.save(update_fields=[
            'status', 'current_marker', 'reset_at', 'reset_by', 'reset_reason', 'updated_at',
        ])
        return attempt
