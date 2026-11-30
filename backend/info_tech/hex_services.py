"""海克斯抽卡与结算效果。

抽卡一定在服务端完成：前端拿不到概率、也不能通过重复请求重抽（幂等）。
卡池与参数全部来自 hex_cards.py。
"""

import random
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.utils.dateparse import parse_datetime
from django.utils import timezone

from .hex_cards import (
    EASY_MASTERY_MIN_QUESTIONS,
    HEX_CARDS_BY_ID,
    HEX_REDRAW_COST,
    RARITY_ORDER,
    RARITY_PRISMATIC,
    PRISMATIC_RESCUE_LIMIT,
    PURPLE_POINTS,
    REDRAW_COUPON_DISCOUNT,
    SWAP_CARDS,
    card_payload,
    drawable_cards,
    normalize_rates,
)
from .models import HexEvent, HexRedrawCoupon

TIME_CARDS = {'gale', 'time_expansion', 'last_stand'}


class HexError(Exception):
    """海克斯相关业务错误，由视图层转换成统一响应。"""

    def __init__(self, code, message, http_status=400, **extra):
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status
        self.extra = extra


def _rng():
    return random.SystemRandom()


def rates_for(session):
    return normalize_rates(session.hex_gold_rate, session.hex_purple_rate)


def _pick_rarity(rates, available_rarities):
    """彩色概率单独保留，空档只在常规三档之间重新分配概率。"""
    regular = [rarity for rarity in available_rarities if rarity != RARITY_PRISMATIC]
    if not regular:
        return None
    prismatic_fraction = (
        rates[RARITY_PRISMATIC] / 100 if RARITY_PRISMATIC in available_rarities else 0
    )
    roll = _rng().random()
    if roll < prismatic_fraction:
        return RARITY_PRISMATIC
    weights = {rarity: rates.get(rarity, 0) for rarity in regular}
    total = sum(weights.values())
    if total <= 0:
        return _rng().choice(regular)
    roll = (roll - prismatic_fraction) / (1 - prismatic_fraction) * total
    cursor = 0.0
    for rarity in regular:
        cursor += weights[rarity]
        if roll < cursor:
            return rarity
    return next(rarity for rarity in reversed(regular) if weights[rarity])


def available_cards(attempt):
    """按实际试卷和该生已领取的奖励筛选，避免抽到无法使用的卡。"""
    from .hex_rewards import already_awarded_purple_cards, self_improvement_target
    from .hex_swaps import swap_offers

    cards = drawable_cards(attempt.session.hex_disabled_cards or [])
    items = (attempt.snapshot_json or {}).get('questions', [])
    excluded = set()
    if not attempt.deadline_at:
        excluded.update(TIME_CARDS)
    if not any(item.get('difficulty') == 'hard' for item in items):
        excluded.add('hard_hunter')
    if len(items) < 2 or not any(item.get('difficulty') in ('medium', 'hard') for item in items):
        excluded.add('core_bet')
    if sum(item.get('difficulty') == 'easy' for item in items) < EASY_MASTERY_MIN_QUESTIONS:
        excluded.add('easy_mastery')
    if any(card['id'] in PURPLE_POINTS for card in cards):
        excluded.update(already_awarded_purple_cards(attempt))
    enabled_ids = {card['id'] for card in cards}
    if 'self_improvement' in enabled_ids - excluded and self_improvement_target(attempt) is None:
        excluded.add('self_improvement')
    if 'redraw_coupon' in enabled_ids and HexRedrawCoupon.objects.filter(
        user_id=attempt.user_id, session_id=attempt.session_id,
    ).exists():
        excluded.add('redraw_coupon')
    if enabled_ids & SWAP_CARDS:
        excluded.update(SWAP_CARDS - swap_offers(attempt).keys())
    return [card for card in cards if card['id'] not in excluded]


def draw_card(attempt, *, refresh=False):
    """为学生抽一张卡。已抽过则原样返回（幂等），refresh=True 时扣积分换一张新卡。"""
    session = attempt.session
    if not session.hex_enabled:
        raise HexError('hex_disabled', '本场小测未启用海克斯', 409)
    # 只在首次作答抽卡；重做一律无海克斯。
    if attempt.attempt_no != 1:
        raise HexError('hex_first_attempt_only', '海克斯只在首次作答出现', 409)
    # 抽卡前必须先做「注入 / 老实答题」的选择。
    if attempt.hex_opt_in is None:
        raise HexError('hex_opt_in_required', '请先选择是否注入海克斯能量', 409)
    if not attempt.hex_opt_in:
        raise HexError('hex_declined', '本场已选择不注入海克斯能量', 409)

    if attempt.hex_card and not refresh:
        return attempt, False
    if refresh and not attempt.hex_card:
        raise HexError('hex_draw_required', '请先免费抽取一张海克斯', 409)
    if refresh and (attempt.answers or (attempt.hex_effects or {}).get('interaction')):
        raise HexError('hex_redraw_closed', '已开始作答或使用海克斯，不能再换卡', 409)
    now = timezone.now()
    old_effects = attempt.hex_effects or {}
    original_deadline = None
    if refresh and attempt.hex_card in TIME_CARDS and attempt.deadline_at:
        recorded = old_effects.get('original_deadline_at')
        if recorded:
            original_deadline = parse_datetime(recorded)
        elif attempt.hex_card == 'gale' and attempt.hex_drawn_at:
            # 兼容早期疾风作答。
            factor = float(old_effects.get('params', {}).get('time_factor', 0.5))
            original_deadline = attempt.hex_drawn_at + (attempt.deadline_at - attempt.hex_drawn_at) / factor
        if original_deadline and now >= original_deadline:
            raise HexError('hex_redraw_closed', '原作答时间已结束，不能再换卡', 409)

    pool = available_cards(attempt)
    if not pool:
        raise HexError('hex_pool_empty', '本场没有可抽取的海克斯', 409)

    by_rarity = {}
    for card in pool:
        # 刷新时必须换一张不一样的
        if refresh and card['id'] == attempt.hex_card:
            continue
        by_rarity.setdefault(card['rarity'], []).append(card)
    if not any(rarity != RARITY_PRISMATIC for rarity in by_rarity):
        raise HexError('hex_pool_empty', '本场没有其它可替换的海克斯', 409)

    # 先确认有卡可换再扣分，避免扣了积分却抽不到卡。
    if refresh:
        _spend_redraw_points(attempt)

    rarity = _pick_rarity(rates_for(session), [r for r in RARITY_ORDER if r in by_rarity])
    card = _rng().choice(by_rarity[rarity])

    if original_deadline:
        attempt.deadline_at = original_deadline

    attempt.hex_card = card['id']
    attempt.hex_rarity = card['rarity']
    attempt.hex_drawn_at = now
    attempt.hex_effects = {
        'params': dict(card['params']),
        'usage': {},
        'redraws': (attempt.hex_effects or {}).get('redraws', 0) + (1 if refresh else 0),
    }
    update_fields = ['hex_card', 'hex_rarity', 'hex_drawn_at', 'hex_effects', 'updated_at']
    if original_deadline:
        update_fields.append('deadline_at')

    if card['id'] == 'self_improvement':
        from .hex_rewards import self_improvement_target
        attempt.hex_effects['target_raw_score'] = self_improvement_target(attempt)

    if card['id'] in TIME_CARDS and attempt.deadline_at:
        attempt.hex_effects['original_deadline_at'] = attempt.deadline_at.isoformat()
        if card['id'] == 'gale':
            factor = card['params']['time_factor']
            remaining = max(0, (attempt.deadline_at - now).total_seconds())
            attempt.deadline_at = now + timedelta(seconds=remaining * factor)
        else:
            if card['id'] == 'last_stand':
                extra = card['params']['extra_seconds']
            else:
                scheduled = ((attempt.deadline_at - attempt.started_at).total_seconds()
                             if attempt.started_at else (session.time_limit or 0) * 60)
                extra = min(round(scheduled * card['params']['time_bonus_ratio']), card['params']['time_bonus_cap'])
            attempt.deadline_at += timedelta(seconds=extra)
            attempt.hex_effects['extra_seconds'] = extra
        if 'deadline_at' not in update_fields:
            update_fields.append('deadline_at')

    attempt.save(update_fields=update_fields)
    HexEvent.objects.create(
        attempt=attempt,
        card=card['id'],
        action=HexEvent.ACTION_REDRAW if refresh else HexEvent.ACTION_DRAW,
        payload={'rarity': card['rarity'], 'rates': rates_for(session)},
    )
    return attempt, True


def _spend_redraw_points(attempt):
    """扣分和消耗券与本次换卡同事务，跨场换卡也只能用券一次。"""
    from points.services import PointsError, spend_points

    redraws = int((attempt.hex_effects or {}).get('redraws', 0)) + 1
    student = get_user_model().objects.select_for_update().get(pk=attempt.user_id)
    coupon = HexRedrawCoupon.objects.select_for_update().filter(
        user=student, consumed_at__isnull=True,
    ).order_by('pk').first()
    amount = HEX_REDRAW_COST - REDRAW_COUPON_DISCOUNT if coupon else HEX_REDRAW_COST
    try:
        spend_points(
            student,
            amount,
            source_type='hex_redraw',
            source_id=f'{attempt.pk}:{redraws}',
            note='使用换运券刷新海克斯' if coupon else '刷新海克斯',
        )
    except PointsError as exc:
        raise HexError(exc.code, exc.message, exc.http_status, **exc.extra) from exc
    if coupon:
        coupon.consumed_at = timezone.now()
        coupon.consumed_attempt = attempt
        coupon.save(update_fields=['consumed_at', 'consumed_attempt'])


def _student_balance(student):
    from points.services import balance_for

    return balance_for(student)


def hex_state(attempt):
    """给前端的当前卡状态。未抽卡时 card 为 None。"""
    card = HEX_CARDS_BY_ID.get(attempt.hex_card or '')
    session = attempt.session
    # 海克斯只在首次作答出现：重做（attempt_no>1）一律按普通小测作答。
    first_attempt = attempt.attempt_no == 1
    enabled = bool(session.hex_enabled and first_attempt)
    balance = _student_balance(attempt.user)
    coupon = HexRedrawCoupon.objects.filter(user_id=attempt.user_id, consumed_at__isnull=True).exists()
    cost = HEX_REDRAW_COST - REDRAW_COUPON_DISCOUNT if coupon else HEX_REDRAW_COST
    effects = {key: value for key, value in (attempt.hex_effects or {}).items() if key != 'retired_source_ids'}
    swap = {}
    if attempt.hex_card in SWAP_CARDS:
        from .hex_swaps import swap_offers
        swap = {'swap_offer': swap_offers(attempt).get(attempt.hex_card)}
    return {
        'enabled': enabled,
        'first_attempt': first_attempt,
        'opted_in': attempt.hex_opt_in,
        # 首次作答、本场启用、还没选、也还没卡 —— 前端据此弹「是否注入」选择框
        'choice_required': bool(enabled and not card and attempt.hex_opt_in is None),
        'card': card_payload(card) if card else None,
        'drawn_at': attempt.hex_drawn_at,
        'effects': effects,
        **swap,
        **({'bet_candidates': [
            item['item_id'] for item in (attempt.snapshot_json or {}).get('questions', [])
            if item.get('difficulty') in ('medium', 'hard')
        ]} if attempt.hex_card == 'core_bet' else {}),
        'redraw': {
            'cost': cost,
            'coupon_available': coupon,
            'available': bool(card) and balance >= cost,
            'balance': str(balance),
        },
    }


def draw_for_student(user, session_id, *, refresh=False):
    """加锁版抽卡：同一 attempt 并发请求只会成功一次。"""
    from django.db import transaction

    from .models import QuizSession, QuizSubmission
    from .quiz_services import ensure_student

    ensure_student(user)
    with transaction.atomic():
        QuizSession.objects.select_for_update().filter(pk=session_id).first()
        attempt = (
            QuizSubmission.objects.select_for_update()
            .select_related('session')
            .filter(user=user, session_id=session_id, current_marker=True)
            .first()
        )
        if not attempt:
            raise HexError('attempt_not_found', '尚未开始本次小测', 404)
        if attempt.status != QuizSubmission.STATUS_IN_PROGRESS:
            raise HexError('attempt_completed', '本次小测已经完成', 409)
        if attempt.session.status != QuizSession.STATUS_OPEN:
            raise HexError('quiz_not_open', '小测当前未开放', 409)
        if attempt.deadline_at and timezone.now() >= attempt.deadline_at:
            raise HexError('attempt_deadline_reached', '作答时间已结束，不能再抽卡', 410)
        return draw_card(attempt, refresh=refresh)


def opt_in_for_student(user, session_id, *, inject):
    """首次作答前记录「是否注入海克斯能量」。

    每场只决定一次：重复提交返回已有选择，不让人反悔。重做（attempt_no>1）
    不再询问，也不会因为选了「注入」而在重做时重新抽卡。
    返回 (attempt, created)。
    """
    from django.db import transaction

    from .models import QuizSession, QuizSubmission
    from .quiz_services import ensure_student

    ensure_student(user)
    with transaction.atomic():
        QuizSession.objects.select_for_update().filter(pk=session_id).first()
        attempt = (
            QuizSubmission.objects.select_for_update()
            .select_related('session')
            .filter(user=user, session_id=session_id, current_marker=True)
            .first()
        )
        if not attempt:
            raise HexError('attempt_not_found', '尚未开始本次小测', 404)
        if attempt.status != QuizSubmission.STATUS_IN_PROGRESS:
            raise HexError('attempt_completed', '本次小测已经完成', 409)
        if attempt.session.status != QuizSession.STATUS_OPEN:
            raise HexError('quiz_not_open', '小测当前未开放', 409)
        if attempt.deadline_at and timezone.now() >= attempt.deadline_at:
            raise HexError('attempt_deadline_reached', '作答时间已结束，不能再选择', 410)
        if not attempt.session.hex_enabled:
            raise HexError('hex_disabled', '本场小测未启用海克斯', 409)
        if attempt.attempt_no != 1:
            raise HexError('hex_first_attempt_only', '海克斯只在首次作答出现', 409)
        if attempt.hex_opt_in is not None:
            return attempt, False
        # 历史数据兜底：这一场已经抽过卡，视为已注入，避免再问一次。
        attempt.hex_opt_in = True if attempt.hex_card else bool(inject)
        attempt.save(update_fields=['hex_opt_in', 'updated_at'])
        return attempt, True


def designate_skip(attempt, *, position=None, clear=False):
    """「跳过一题」：指定 1 道题按答对计分。

    只在答题进行中可用；重复指定视为改选，始终只保留一个位置。
    """
    from .models import QuizSubmission

    if attempt.hex_card != 'skip_one':
        raise HexError('hex_card_mismatch', '当前海克斯不是「跳过一题」', 409)
    if attempt.status != QuizSubmission.STATUS_IN_PROGRESS:
        raise HexError('attempt_not_active', '本次作答已结束，不能再改跳过题', 409)
    if attempt.deadline_at and timezone.now() >= attempt.deadline_at:
        raise HexError('attempt_deadline_reached', '作答时间已结束，不能再修改保护题', 410)

    effects = dict(attempt.hex_effects or {})
    if clear:
        effects['skip_positions'] = []
        attempt.hex_effects = effects
        attempt.save(update_fields=['hex_effects', 'updated_at'])
        return attempt

    items = (attempt.snapshot_json or {}).get('questions', [])
    valid_positions = {item.get('position') for item in items}
    try:
        position = int(position)
    except (TypeError, ValueError):
        raise HexError('invalid_position', '题目序号不正确', 400) from None
    if position not in valid_positions:
        raise HexError('invalid_position', '题目序号不正确', 400)

    effects['skip_positions'] = [position]
    usage = dict(effects.get('usage') or {})
    usage['skip_designations'] = int(usage.get('skip_designations', 0)) + 1
    effects['usage'] = usage
    attempt.hex_effects = effects
    attempt.save(update_fields=['hex_effects', 'updated_at'])

    HexEvent.objects.create(
        attempt=attempt,
        card=attempt.hex_card,
        action=HexEvent.ACTION_USE,
        payload={'skip_position': position},
    )
    return attempt


def settle_score(attempt, items, answers, *, valid_submission):
    """按每题卷面分加权判分，返回 (满分题数, 百分制得分, 原始百分制, 生效记录, 卷面得分, 卷面满分)。

    口径（PRD 2026-11-28）：
    - 每题先算得分率：选择题非对即错；操作题按小项（连线每对、匹配每空、排序每位）。
    - 单题得分 = 本题卷面分 × 得分率；总分 = Σ 单题得分。
    - 百分制得分 = 卷面得分 / 卷面满分 × 100，海克斯所有加减分都作用在百分制上，
      所以「总分 80 分时 +12」实际是 80 × 12% = +9.6 分。
    """
    from .operation_grading import answer_ratio

    card_id = attempt.hex_card or ''
    weights = {
        item['item_id']: float(item.get('points', item.get('score', 1)) or 0)
        for item in items
    }
    total = len(items)
    # 浮点累加会出现 99.99999999999999，卷面分统一收口到 0.01
    total_points = round(sum(weights.values()), 2)
    if total_points <= 0:
        # 兜底：快照没有任何分值信息时退回题数等权，与旧版行为一致
        weights = {item['item_id']: 1.0 for item in items}
        total_points = float(total) or 1.0

    earned = {}
    full_ids = set()
    for item in items:
        item_id = item['item_id']
        ratio = answer_ratio(item, answers.get(item_id))
        earned[item_id] = weights[item_id] * ratio
        if ratio >= 1.0:
            full_ids.add(item_id)

    def score_from(earned_map):
        return round(round(sum(earned_map.values()), 4) / total_points * 100, 1)

    correct = len(full_ids)
    raw_score = score_from(earned)
    score = raw_score
    applied = {}
    wrong_ids = [item['item_id'] for item in items
                 if answers.get(item['item_id']) and item['item_id'] not in full_ids]

    if card_id == 'death_immunity' and total - correct == 1:
        # 只救 1 题：错 2 题及以上不生效
        correct = total
        score = 100.0

    if not valid_submission:
        return correct, score, raw_score, applied, round(sum(earned.values()), 2), total_points

    if card_id == 'prism_perfect':
        score = 100.0
    elif card_id in ('prism_rescue', 'partial_refund'):
        # 按卷面顺序选择已答错的题，空白题不参与抵扣。
        if card_id == 'prism_rescue':
            applied['rescued_item_ids'] = wrong_ids[:PRISMATIC_RESCUE_LIMIT]
            for item_id in applied['rescued_item_ids']:
                earned[item_id] = weights[item_id]
            correct += len(applied['rescued_item_ids'])
            score = score_from(earned)
        else:
            applied['partial_credit_item_ids'] = wrong_ids[:2]
            unit_point = total_points / total if total else 0
            # 每题抵半分，最多抵扣卷面总分的 10%
            credit = min(
                len(applied['partial_credit_item_ids']) * unit_point * 0.5,
                total_points * 0.1,
            )
            score = round((sum(earned.values()) + credit) / total_points * 100, 1)
    elif card_id == 'gale':
        params = HEX_CARDS_BY_ID[card_id]['params']
        score = max(raw_score * params['score_multiplier'], raw_score + params['score_add'])
    elif card_id == 'skip_one':
        positions = (attempt.hex_effects or {}).get('skip_positions') or []
        protected = next((item for item in items if item.get('position') in positions), None)
        if protected:
            applied['protected_position'] = protected['position']
            if protected['item_id'] not in full_ids:
                correct += 1
            earned[protected['item_id']] = weights[protected['item_id']]
            score = score_from(earned)
    elif card_id == 'hard_hunter':
        hard_correct = sum(
            item.get('difficulty') == 'hard' and item['item_id'] in full_ids for item in items
        )
        score = raw_score + min(hard_correct * 6, 12)
    elif card_id == 'double_insurance':
        backups = (attempt.hex_effects or {}).get('backup_answers', {})
        applied['backup_hit_item_ids'] = [
            item['item_id'] for item in items if item['item_id'] not in full_ids
            and item.get('kind', 'choice') == 'choice'
            and backups.get(item['item_id']) == item['correct_option']
        ]
        for item_id in applied['backup_hit_item_ids']:
            earned[item_id] = weights[item_id]
        correct += len(applied['backup_hit_item_ids'])
        score = score_from(earned)
    elif card_id == 'core_bet':
        picked = (attempt.hex_effects or {}).get('interaction', {}).get('picked_item_ids', [])
        if len(picked) == 2 and all(item_id in full_ids for item_id in picked):
            score = raw_score + 12

    score = min(100.0, round(score, 1))
    if card_id in ('gale', 'skip_one', 'hard_hunter', 'partial_refund', 'double_insurance', 'core_bet'):
        applied['score_bonus'] = round(score - raw_score, 1)
    return correct, score, raw_score, applied, round(sum(earned.values()), 2), total_points
