"""海克斯积分奖励，与有效交卷一起提交，并以流水来源去重。"""

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db.models import Max, Q
from django.db.models.functions import Coalesce

from points.models import PointsLedger, PointsReason
from points.services import award_points

from .hex_cards import (
    HEX_CARDS_BY_ID,
    EASY_MASTERY_MIN_QUESTIONS,
    ELITE_BOUNTY_MIN_SCORE,
    PURPLE_POINTS,
    SELF_IMPROVEMENT_DELTA,
    PRISMATIC_CLASSMATE_POINTS,
    PRISMATIC_FIVEFOLD_CAP,
    PRISMATIC_FIVEFOLD_MULTIPLIER,
    PRISMATIC_POINTS,
)
from .models import HexRedrawCoupon, QuizSubmission

PERSONAL_REWARD = 'info_hex_prismatic'
CLASSMATE_REWARD = 'info_hex_classmate'
CLASS_JOY_CARD = 'prism_class_joy'
PURPLE_REWARD = 'info_hex_purple'


def already_awarded_purple_cards(attempt):
    prefix = f'{attempt.session_id}:'
    source_ids = PointsLedger.objects.filter(
        user_id=attempt.user_id, reason=PointsReason.HEX_REWARD,
        source_type=PURPLE_REWARD, source_id__in=[prefix + card for card in PURPLE_POINTS],
    ).values_list('source_id', flat=True)
    return {source_id.removeprefix(prefix) for source_id in source_ids}


def self_improvement_target(attempt):
    if not attempt.started_at:
        return None
    best = QuizSubmission.objects.filter(
        user_id=attempt.user_id, session_id=attempt.session_id,
        status=QuizSubmission.STATUS_SUBMITTED, submitted_at__lte=attempt.started_at,
    ).exclude(pk=attempt.pk).filter(
        Q(raw_score__isnull=False) | Q(hex_card=''),
    ).aggregate(best=Max(Coalesce('raw_score', 'score')))['best']
    if best is None or best > 100 - SELF_IMPROVEMENT_DELTA:
        return None
    return round(best + SELF_IMPROVEMENT_DELTA, 1)


def award_purple_reward(attempt, items, answers):
    card_id = attempt.hex_card
    if attempt.status != QuizSubmission.STATUS_SUBMITTED:
        return
    if card_id == 'redraw_coupon':
        HexRedrawCoupon.objects.get_or_create(
            user_id=attempt.user_id, session_id=attempt.session_id,
            defaults={'awarded_attempt': attempt},
        )
        return
    if card_id not in PURPLE_POINTS:
        return
    if card_id == 'elite_bounty' and attempt.raw_score < ELITE_BOUNTY_MIN_SCORE:
        return
    if card_id == 'self_improvement':
        target = (attempt.hex_effects or {}).get('target_raw_score')
        if target is None or attempt.raw_score < target:
            return
    if card_id == 'easy_mastery':
        easy = [item for item in items if item.get('difficulty') == 'easy']
        if len(easy) < EASY_MASTERY_MIN_QUESTIONS or any(
            answers.get(item['item_id']) != item['correct_option'] for item in easy
        ):
            return
    award_points(
        attempt.user_id, PURPLE_POINTS[card_id], reason=PointsReason.HEX_REWARD,
        source_type=PURPLE_REWARD, source_id=f'{attempt.session_id}:{card_id}',
        source_group=f'info_attempt:{attempt.pk}',
        note=f'{HEX_CARDS_BY_ID[card_id]["name"]} · {attempt.session.title}',
    )


def award_prismatic_rewards(attempt):
    """调用方持有场次行锁，串行化同场交卷与同享奖励。"""
    if attempt.status != QuizSubmission.STATUS_SUBMITTED:
        return

    personal = PRISMATIC_POINTS.get(attempt.hex_card, 0)
    if attempt.hex_card == 'prism_fivefold':
        personal = min(
            PRISMATIC_FIVEFOLD_CAP,
            Decimal(str(attempt.score)) * PRISMATIC_FIVEFOLD_MULTIPLIER,
        )

    classmate_ids = set()
    if attempt.grade and attempt.class_num_snapshot:
        classmates = QuizSubmission.objects.filter(
            session_id=attempt.session_id,
            grade=attempt.grade,
            class_num_snapshot=attempt.class_num_snapshot,
            status=QuizSubmission.STATUS_SUBMITTED,
            score__isnull=False,
        ).exclude(user_id=attempt.user_id)
        if attempt.hex_card == CLASS_JOY_CARD:
            classmate_ids.update(classmates.order_by().values_list('user_id', flat=True).distinct())
        if classmates.filter(hex_card=CLASS_JOY_CARD).exists():
            classmate_ids.add(attempt.user_id)

    # 多账户发奖时先按主键顺序拿锁，避免不同场次以相反顺序锁住学生。
    award_user_ids = classmate_ids | ({attempt.user_id} if personal else set())
    if award_user_ids:
        list(get_user_model().objects.select_for_update().filter(
            pk__in=award_user_ids,
        ).order_by('pk').values_list('pk', flat=True))

    group = f'info_session:{attempt.session_id}'
    if personal:
        award_points(
            attempt.user_id, personal, reason=PointsReason.HEX_REWARD,
            source_type=PERSONAL_REWARD, source_id=attempt.pk, source_group=group,
            note=f'{HEX_CARDS_BY_ID[attempt.hex_card]["name"]} · {attempt.session.title}',
        )
    for student_id in sorted(classmate_ids):
        award_points(
            student_id, PRISMATIC_CLASSMATE_POINTS, reason=PointsReason.HEX_REWARD,
            source_type=CLASSMATE_REWARD, source_id=attempt.session_id, source_group=group,
            note=f'全班同喜 · {attempt.session.title}',
        )


def result_rewards(attempt):
    if attempt.status != QuizSubmission.STATUS_SUBMITTED:
        return {}
    rows = PointsLedger.objects.filter(
        Q(source_type=PERSONAL_REWARD, source_id=str(attempt.pk))
        | Q(source_type=CLASSMATE_REWARD, source_id=str(attempt.session_id))
        | Q(source_type=PURPLE_REWARD, source_group=f'info_attempt:{attempt.pk}'),
        user_id=attempt.user_id,
        reason=PointsReason.HEX_REWARD,
    ).values_list('source_type', 'delta')
    return {source: str(delta) for source, delta in rows}
