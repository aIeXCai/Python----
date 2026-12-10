from collections import Counter
from decimal import Decimal, ROUND_HALF_UP, localcontext
from fractions import Fraction

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError

from .activities import student_activities
from .importing import is_han_character
from .models import Language, TypingArticleRevision, TypingAttempt, TypingPointSubmission
from .scoring import DURATION_SECONDS, english_words, progress_for, score_for, target_seconds
from .summits import record_award


def session_articles(attempt):
    articles = TypingArticleRevision.objects.in_bulk(attempt.article_sequence)
    return [articles[pk] for pk in attempt.article_sequence]


def calculate(attempt, articles, segments):
    count = matching = typed = 0
    for index, segment in enumerate(segments):
        goal = articles[index % len(articles)].body
        text, first = segment['text'], segment['first']
        if not len(text) <= len(first) <= len(goal) or (index < len(segments) - 1 and len(text) != len(goal)):
            raise ValidationError('练习字位与原文不匹配。')
        for char, expected in zip(text, goal):
            if char != expected:
                continue
            matching += 1
            if attempt.language == Language.ENGLISH:
                # 空格不计分：原文词间空格谁按都是对的，计入等于送分。
                if not expected.isspace():
                    count += 1
            elif is_han_character(expected):
                count += 1
        typed += len(text)
    setup = attempt.activity.languages[attempt.language]
    progress = progress_for(target_seconds(
        language=attempt.language, correct_count=count, target_per_minute=setup['rule']['target_per_minute'],
    ))
    accuracy = (matching * 200 + typed) // (2 * typed) if typed else 0
    if matching < typed:
        accuracy = min(accuracy, 99)
    return count, accuracy, progress


def altitude(peak, progress):
    at_base = Decimal(str(peak['base_altitude']))
    summit = Decimal(str(peak['summit_altitude']))
    raw = int((at_base + progress * (summit - at_base)).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    peak_m = int(summit.quantize(Decimal(1), rounding=ROUND_HALF_UP))
    return min(peak_m - 1, raw) if progress < 1 else peak_m


def summit_seconds(attempt):
    if attempt.summit_elapsed is not None:
        return attempt.summit_elapsed
    return (attempt.summit_at - attempt.started_at).total_seconds() if attempt.summit_at else None


def finish(attempt, now):
    if attempt.result is not None:
        return
    count, accuracy, progress = calculate(attempt, session_articles(attempt), attempt.checkpoint)
    score = score_for(progress)
    # 结算时把最终进度落库：榜单按本局进度展示，结算后要停在这个值上。
    with localcontext() as ctx:
        ctx.prec = 30
        stored = (Decimal(progress.numerator) / progress.denominator).quantize(Decimal('1e-18'))
    if progress < 1:
        stored = min(stored, Decimal('0.999999999999999999'))
    elif attempt.summit_at is None:
        attempt.summit_at = now
        attempt.summit_elapsed = DURATION_SECONDS - (attempt.deadline_at - now).total_seconds()
    attempt.progress = stored
    # 积分：打多少次发多少次，不封顶（2026-11-24 定稿口径）；
    # 单价按 POINTS_TYPING_WEIGHT 折算，结果面板要显示真正到账的分。
    from points.services import safe_settle, settle_typing, typing_points_for
    points = typing_points_for(score)
    setup = attempt.activity.languages[attempt.language]
    elapsed_seconds = max(1, min(DURATION_SECONDS, DURATION_SECONDS - (attempt.deadline_at - now).total_seconds()))
    attempt.result = {
        'score': str(score), 'points': str(points), 'progress': float(progress),
        'altitude': altitude(setup['peak'], attempt.progress),
        'speed': round(float(english_words(count) if attempt.language == Language.ENGLISH else count)
                       / (elapsed_seconds / 60), 1),
        'accuracy': accuracy, 'summit': progress == 1,
        'summit_seconds': summit_seconds(attempt) if progress == 1 else None,
    }
    attempt.active_student = None
    attempt.save(update_fields=['result', 'active_student', 'progress', 'summit_at', 'summit_elapsed'])
    TypingPointSubmission.objects.create(attempt=attempt, score=score, settled_at=now)
    # 积分：打多少次发多少次，不封顶（2026-11-24 定稿口径）。
    safe_settle(settle_typing, attempt, score, settled_at=now)
    # 收藏补偿：同步阶段若已点亮这里是空操作；漏掉的在这里补齐。
    if attempt.result['summit']:
        record_award(attempt)


@transaction.atomic
def sync_attempt(student, pk, data, *, action=None):
    attempt = TypingAttempt.objects.select_for_update().select_related('activity').filter(
        pk=pk, student=student, activity__in=student_activities(student),
    ).first()
    if attempt is None:
        raise NotFound('没有找到该次练习。')
    now = timezone.now()
    if attempt.result is not None:
        return attempt
    if attempt.paused_at:
        if action == 'resume':
            attempt.deadline_at += now - attempt.paused_at
            attempt.paused_at = None
            attempt.save(update_fields=['deadline_at', 'paused_at'])
        return attempt
    if data is not None and now <= attempt.deadline_at and data['seq'] > attempt.checkpoint_seq:
        segments = data['segments']
        frozen = attempt.checkpoint[:-1]
        if segments[:len(frozen)] != frozen:
            raise ValidationError('已经完成的篇目不能改动。')
        for old, new in zip(attempt.checkpoint, segments):
            if not new['first'].startswith(old['first']):
                raise ValidationError('首次输入记录不能被修改。')
        if len(segments) < len(attempt.checkpoint):
            raise ValidationError('练习篇目不能回退。')
        _, _, progress = calculate(attempt, session_articles(attempt), segments)
        with localcontext() as ctx:
            ctx.prec = 30
            attempt.progress = (Decimal(progress.numerator) / progress.denominator).quantize(Decimal('1e-18'))
        summited_now = False
        if progress < 1:
            attempt.progress = min(attempt.progress, Decimal('0.999999999999999999'))
        elif attempt.summit_at is None:
            attempt.summit_at = now
            attempt.summit_elapsed = DURATION_SECONDS - (attempt.deadline_at - now).total_seconds()
            summited_now = True
        attempt.checkpoint = segments
        attempt.checkpoint_seq = data['seq']
        attempt.save(update_fields=['checkpoint', 'checkpoint_seq', 'progress', 'summit_at', 'summit_elapsed'])
        # 服务端算定登顶就立刻点亮，不等练习结束；finish 再补偿一次。
        if summited_now:
            record_award(attempt)
    if action == 'complete' and now < attempt.deadline_at:
        articles = session_articles(attempt)
        if (not attempt.checkpoint or len(attempt.checkpoint) != 1
                or len(attempt.checkpoint[0]['text']) != len(articles[0].body)):
            raise ValidationError('请先打完整篇文章。')
        finish(attempt, now)
    elif now >= attempt.deadline_at:
        finish(attempt, now)
    elif action == 'pause':
        attempt.paused_at = now
        attempt.save(update_fields=['paused_at'])
    return attempt


def _board_label(student, name_counts):
    """海拔榜显示名：优先学生姓名；同班重名时补学号区分；没有姓名才回退学号。"""
    name = (student.display_name or '').strip()
    number = (student.student_number or '').strip()
    if not name:
        return f'{number} 号' if number else (student.username or '')
    if number and name_counts.get(name, 0) > 1:
        return f'{name} {number}号'
    return name


def leaderboard(student, activity, language):
    """海拔榜按「本局」算：每人只取最近开始的那一局，进行中实时刷新，结算后停在最终值。

    不取历史最好成绩——同一场里重开一局，榜单立刻回到新局的进度（从大本营重新爬）。
    """
    latest = {}
    records = TypingAttempt.objects.filter(
        activity=activity, language=language, student__grade=student.grade,
        student__class_num=activity.class_num,
    ).select_related('student').order_by('-started_at', '-id')
    for row in records:
        latest.setdefault(row.student_id, row)
    peak = activity.languages[language]['peak']
    ordered = sorted(latest.values(), key=lambda row: (-row.progress, row.started_at))
    name_counts = Counter(
        (row.student.display_name or '').strip()
        for row in ordered
        if (row.student.display_name or '').strip()
    )
    output = []
    previous = None
    for index, row in enumerate(ordered, 1):
        if row.progress != previous:
            rank = index
        previous = row.progress
        output.append({
            'id': row.student_id, 'label': _board_label(row.student, name_counts),
            'self': row.student_id == student.pk,
            'progress': float(row.progress), 'altitude': altitude(peak, row.progress), 'rank': rank,
        })
    return output
