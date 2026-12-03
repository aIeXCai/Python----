"""雪山收藏与「白省夏尔巴」成就。

三条硬规则（见 docs/dev/2026-12-02-typing-summit-collection-dev.md）：
1. 只有服务端算出的有效登顶才点亮；前端动画、显示海拔、按钮点击都不算。
2. 峰 ID 一律取该次 attempt 的活动快照 `activity.languages[lang].peak.id`，
   不从当天轮换或前端传参推断。
3. 授予必须幂等：同步重试、重复 finish、并发请求都不能多加数量或多发成就。
"""

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from .models import TypingAchievement, TypingAttempt, TypingSummitCollection
from .peaks import PEAKS


TOTAL_PEAKS = len(PEAKS)

SHERPA_KEY = TypingAchievement.SHERPA
SHERPA_NAME = '白省夏尔巴'
SHERPA_CONDITION = '在打字登山中登顶全部 14 座 8000 米雪山'

# 峰目录唯一来源：稳定 ID → 展示字段。altitude 用峰顶海拔。
PEAK_INDEX = {
    peak_id: {'id': peak_id, 'name': name, 'altitude': summit_altitude}
    for peak_id, name, _base, summit_altitude, _route in PEAKS
}


def peak_id_for_attempt(attempt):
    """从 attempt 自己的活动快照取峰 ID；快照缺失或 ID 不合法时返回 None。"""
    languages = attempt.activity.languages or {}
    setup = languages.get(attempt.language) or {}
    peak = setup.get('peak') or {}
    peak_id = peak.get('id')
    return peak_id if peak_id in PEAK_INDEX else None


def is_summit(attempt):
    """服务端认定的登顶：`summit_at` 已确定，或已落库结果明确 summit 为真。"""
    if attempt.summit_at is not None:
        return True
    result = attempt.result or {}
    return bool(result.get('summit'))


def award_attempt(attempt):
    """在事务内为一次已确认登顶的 attempt 记账。

    返回 `{'newly_collected_peak_id': str|None, 'newly_awarded': bool}`，
    调用方据此决定是否提示「点亮」与「成就」。重复调用结果稳定。
    """
    if not is_summit(attempt):
        return {'newly_collected_peak_id': None, 'newly_awarded': False}
    peak_id = peak_id_for_attempt(attempt)
    if peak_id is None:
        # 旧数据没存峰 ID：跳过而不是猜一座山。
        return {'newly_collected_peak_id': None, 'newly_awarded': False}

    with transaction.atomic():
        # 用户级行锁把同一学生的并发登顶串行化，避免两个事务各看到 13 座而漏发成就。
        get_user_model().objects.select_for_update().filter(pk=attempt.student_id).first()
        collected, created = TypingSummitCollection.objects.get_or_create(
            user_id=attempt.student_id,
            peak_id=peak_id,
            defaults={
                'first_attempt': attempt,
                'first_summited_at': attempt.summit_at or timezone.now(),
            },
        )
        awarded = False
        if TypingSummitCollection.objects.filter(user_id=attempt.student_id).count() >= TOTAL_PEAKS:
            _, awarded = TypingAchievement.objects.get_or_create(
                user_id=attempt.student_id,
                key=SHERPA_KEY,
                defaults={
                    'awarded_at': collected.first_summited_at if created else timezone.now(),
                    'source_attempt': attempt,
                },
            )
    return {'newly_collected_peak_id': peak_id if created else None, 'newly_awarded': awarded}


def record_award(attempt):
    """调用授予并合并「本次新增」标记，供同一次请求的响应复用。

    sync 时先按 `summit_at` 点亮，finish 再补偿一次；两次调用都幂等，
    已记过的标记不会被后一次的空结果覆盖。
    """
    outcome = award_attempt(attempt)
    previous = getattr(attempt, 'award', None) or {}
    attempt.award = {
        'newly_collected_peak_id': (
            outcome['newly_collected_peak_id'] or previous.get('newly_collected_peak_id')
        ),
        'newly_awarded': bool(outcome['newly_awarded'] or previous.get('newly_awarded')),
    }
    return attempt.award


def collected_rows(user):
    return {
        row.peak_id: row
        for row in TypingSummitCollection.objects.filter(user=user)
    }


def achievement_for(user, key=SHERPA_KEY):
    return TypingAchievement.objects.filter(user=user, key=key).first()


def collection_payload(user):
    """收藏册数据：14 座全量、按 peaks.py 顺序，未点亮 first_summited_at 为 null。"""
    rows = collected_rows(user)
    peaks = []
    for peak_id, peak in PEAK_INDEX.items():
        row = rows.get(peak_id)
        peaks.append({
            **peak,
            'collected': row is not None,
            'first_summited_at': timezone.localtime(row.first_summited_at).isoformat() if row else None,
        })
    achievement = achievement_for(user)
    return {
        'collected_count': len(rows),
        'total_count': TOTAL_PEAKS,
        'achievement': {
            'key': SHERPA_KEY,
            'name': SHERPA_NAME,
            'condition': SHERPA_CONDITION,
            'awarded_at': (
                timezone.localtime(achievement.awarded_at).isoformat() if achievement else None
            ),
        },
        'peaks': peaks,
    }


def collection_summary(user):
    """同步响应里的轻量摘要：只有数量与成就状态，不带 14 座明细。"""
    collected = TypingSummitCollection.objects.filter(user=user).count()
    achievement = achievement_for(user)
    return {
        'collected_count': collected,
        'total_count': TOTAL_PEAKS,
        'awarded': achievement is not None,
        'awarded_at': (
            timezone.localtime(achievement.awarded_at).isoformat() if achievement else None
        ),
    }


def achievements_by_user(user_ids):
    """批量取成就，供积分卡与风云榜一次查完，避免逐行请求或 N+1 查询。"""
    mapping = {user_id: [] for user_id in user_ids}
    if not mapping:
        return mapping
    rows = TypingAchievement.objects.filter(user_id__in=mapping).order_by('awarded_at', 'id')
    for row in rows:
        mapping.setdefault(row.user_id, []).append({
            'key': row.key,
            'name': SHERPA_NAME if row.key == SHERPA_KEY else row.key,
            'awarded_at': timezone.localtime(row.awarded_at).isoformat(),
        })
    return mapping


def summit_attempts_queryset():
    """历史补录用：已可信登顶的 attempt。"""
    return TypingAttempt.objects.select_related('activity').filter(summit_at__isnull=False)
