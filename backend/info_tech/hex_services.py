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
    GOLD_DOUBLE_POINTS_CAP,
    GOLD_REDRAW_GIFT_POINTS,
    GOLD_TIER_MEH,
    GOLD_TIER_SOSO,
    GOLD_TIER_USEFUL,
    HEX_CARDS_BY_ID,
    HEX_REDRAW_COST,
    RARITY_ORDER,
    RARITY_GOLD,
    RARITY_PRISMATIC,
    PRISMATIC_RESCUE_LIMIT,
    PURPLE_POINTS,
    REDRAW_COUPON_DISCOUNT,
    SWAP_CARDS,
    TIME_STOP_QUOTA,
    card_payload,
    drawable_cards,
    gold_tier_weights,
    normalize_rates,
)
from .models import HexEvent, HexRedrawCoupon

TIME_CARDS = {'gale', 'time_expansion', 'last_stand', 'hourglass'}

# 会改动最终分的卡：结算后统一记一条 score_bonus，供成绩页展示「海克斯加了 X 分」。
SCORE_BONUS_CARDS = {
    'gale', 'skip_one', 'hard_hunter', 'partial_refund', 'double_insurance', 'core_bet',
    'death_immunity', 'easy_buffer', 'last_question_bonus', 'streak_bonus',
}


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


def _pick_card_in_rarity(rarity, cards):
    """稀有度定了之后再选具体卡。

    金色要再走一层三组分档（很有用 55 / 有点用 35 / 完全鸡肋 10）。
    某组当前没有可用卡时，它的权重让给其余组，保证不会抽出空档。
    """
    if rarity != RARITY_GOLD:
        return _rng().choice(cards)
    by_tier = {}
    for card in cards:
        by_tier.setdefault(card['tier'] or GOLD_TIER_USEFUL, []).append(card)
    weights = gold_tier_weights(by_tier.keys())
    if not weights:
        return _rng().choice(cards)
    roll = _rng().random()
    cursor = 0.0
    for tier in (GOLD_TIER_USEFUL, GOLD_TIER_SOSO, GOLD_TIER_MEH):
        weight = weights.get(tier, 0)
        if weight <= 0:
            continue
        cursor += weight
        if roll < cursor:
            return _rng().choice(by_tier[tier])
    return _rng().choice(cards)


def available_cards(attempt, *, refresh=False):
    """按实际试卷和该生已领取的奖励筛选，避免抽到无法使用的卡。

    refresh=True 表示这次抽卡是花积分换的，只有这种情况下「换卡回礼」才进池
    （首次免费抽卡抽到它没有意义——它送的就是一次刷新）。
    """
    from .hex_rewards import already_awarded_purple_cards, self_improvement_target
    from .hex_swaps import swap_offers

    cards = drawable_cards(attempt.session.hex_disabled_cards or [])
    items = (attempt.snapshot_json or {}).get('questions', [])
    excluded = set()
    easy_count = sum(item.get('difficulty') == 'easy' for item in items)
    has_challenge = any(item.get('difficulty') in ('medium', 'hard') for item in items)
    if not attempt.deadline_at:
        # 不限时场没有倒计时可暂停，时间静止也一并排除。
        excluded.update(TIME_CARDS)
        excluded.add('time_stop')
    if not any(item.get('difficulty') == 'hard' for item in items):
        excluded.add('hard_hunter')
    if len(items) < 2 or not has_challenge:
        excluded.add('core_bet')
    if easy_count < EASY_MASTERY_MIN_QUESTIONS:
        excluded.add('easy_mastery')
    # 金色「很有用」里带前置条件的几张
    if easy_count < 1:
        excluded.add('easy_buffer')
    if len(items) < 3:
        excluded.add('streak_bonus')
    if not has_challenge:
        excluded.add('mid_hard_bounty')
    if not refresh:
        excluded.add('redraw_gift')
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
    # 默认只在首次作答抽卡；本场开启「重做也抽」后每次重做都可再抽一张。
    if attempt.attempt_no != 1 and not session.hex_repeat_draw:
        raise HexError('hex_first_attempt_only', '海克斯只在首次作答出现', 409)
    # 需要询问「是否注入」的场次，抽卡前必须先做出选择；
    # 开启「重做也抽」的场次不再询问，直接抽。
    if session.hex_asks_opt_in:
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

    pool = available_cards(attempt, refresh=refresh)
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

    # 「换卡回礼」送的免费刷新：先花券，再花免费额度，最后才扣积分。
    free_redraws = int(old_effects.get('free_redraws', 0))
    # 先确认有卡可换再扣分，避免扣了积分却抽不到卡。
    if refresh:
        if free_redraws > 0:
            free_redraws -= 1
        else:
            _spend_redraw_points(attempt)

    rarity = _pick_rarity(rates_for(session), [r for r in RARITY_ORDER if r in by_rarity])
    card = _pick_card_in_rarity(rarity, by_rarity[rarity])

    if original_deadline:
        attempt.deadline_at = original_deadline

    attempt.hex_card = card['id']
    attempt.hex_rarity = card['rarity']
    attempt.hex_drawn_at = now
    attempt.hex_effects = {
        'params': dict(card['params']),
        'usage': {},
        'redraws': (attempt.hex_effects or {}).get('redraws', 0) + (1 if refresh else 0),
        'free_redraws': free_redraws,
    }
    update_fields = ['hex_card', 'hex_rarity', 'hex_drawn_at', 'hex_effects', 'updated_at']
    if original_deadline:
        update_fields.append('deadline_at')

    if refresh and old_effects.get('sea_item_ids'):
        # 换掉「题海无边」时，把它追加的题一起撤掉。
        # 这些题 points=0，靠 effects 里的 sea_item_ids 认领「答对 +4」；
        # 上面重置 hex_effects 后认领名单就没了，留在卷面只会变成永远 0 分的幽灵题，
        # 学生还会看到卡面写着别的效果、卷子却多出一截（如 10 题变 15 题）。
        retired = set(old_effects['sea_item_ids'])
        snapshot = attempt.snapshot_json or {}
        items = list(snapshot.get('questions') or [])
        kept = [item for item in items if item.get('item_id') not in retired]
        if len(kept) != len(items):
            for index, item in enumerate(kept, start=1):
                item['position'] = index
            attempt.snapshot_json = {**snapshot, 'questions': kept}
            update_fields.append('snapshot_json')

    if card['id'] == 'redraw_gift':
        # 抽到即返还积分，并留一次免费刷新给下一次换卡。
        attempt.hex_effects['free_redraws'] = free_redraws + int(
            card['params'].get('free_redraws', 1)
        )
        _award_redraw_gift(attempt, card)

    if card['id'] == 'self_improvement':
        from .hex_rewards import self_improvement_target
        attempt.hex_effects['target_raw_score'] = self_improvement_target(attempt)

    if card['id'] == 'lucky_number':
        # 幸运数字在抽到时定死，刷新页面也不会变。
        # 用 random() 而不是 randint，便于测试里替换随机源。
        attempt.hex_effects['params']['lucky_number'] = 1 + int(_rng().random() * 99)

    if card['id'] == 'time_stop':
        # 时间静止：抽到时不改 deadline，由学生自己按需暂停；
        # 恢复（或交卷）时按实际暂停时长补时，累计不超过额度。
        attempt.hex_effects['time_stop'] = {
            'quota': int(card['params'].get('quota', TIME_STOP_QUOTA)),
            'used': 0,
            'paused_at': None,
        }

    if card['id'] == 'question_sea':
        # 题海无边：抽到即加题，追加的题只吃「答对 +4」，不占卷面分。
        from .hex_swaps import extend_for_question_sea
        added = extend_for_question_sea(attempt, card['params'], _rng())
        if added:
            attempt.hex_effects['sea_item_ids'] = [item['item_id'] for item in added]
            update_fields.append('snapshot_json')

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


def _award_redraw_gift(attempt, card):
    """「换卡回礼」抽到即返还积分。

    用「作答 + 第几次换卡」做幂等键：同一次抽到只返一次，但重抽再抽到时
    属于另一次机会，应当再返一次。
    """
    from points.models import PointsReason
    from points.services import award_points

    award_points(
        attempt.user_id,
        card['params'].get('points', GOLD_REDRAW_GIFT_POINTS),
        reason=PointsReason.HEX_REWARD,
        source_type='info_hex_gold',
        source_id=f'{attempt.pk}:{attempt.hex_effects.get("redraws", 0)}',
        source_group=f'info_attempt:{attempt.pk}',
        note=f'{card["name"]} · {attempt.session.title}',
    )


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
    # 默认海克斯只在首次作答出现；本场开启「重做也抽」后每次重做都有。
    first_attempt = attempt.attempt_no == 1
    repeat_draw = bool(session.hex_repeat_draw)
    enabled = bool(session.hex_enabled and (first_attempt or repeat_draw))
    asks_opt_in = bool(enabled and session.hex_asks_opt_in)
    # 不询问「是否注入」的场次视为已注入，前端据此直接进抽卡。
    opted_in = True if (enabled and not asks_opt_in) else attempt.hex_opt_in
    balance = _student_balance(attempt.user)
    coupon = HexRedrawCoupon.objects.filter(user_id=attempt.user_id, consumed_at__isnull=True).exists()
    cost = HEX_REDRAW_COST - REDRAW_COUPON_DISCOUNT if coupon else HEX_REDRAW_COST
    effects = {key: value for key, value in (attempt.hex_effects or {}).items() if key != 'retired_source_ids'}
    free_redraws = int(effects.get('free_redraws', 0))
    if free_redraws > 0:
        cost = 0
    swap = {}
    if attempt.hex_card in SWAP_CARDS:
        from .hex_swaps import swap_offers
        swap = {'swap_offer': swap_offers(attempt).get(attempt.hex_card)}
    shuffle = {}
    if attempt.hex_card == 'wrong_shuffle':
        params = HEX_CARDS_BY_ID['wrong_shuffle']['params']
        used = int((effects.get('shuffle') or {}).get('count') or 0)
        shuffle = {'shuffle': {
            'used': used,
            'remaining': max(0, int(params['session_limit']) - used),
            'limit': int(params['session_limit']),
            'interval': int(params['interval']),
        }}
    time_stop = {}
    if attempt.hex_card == 'time_stop':
        state = effects.get('time_stop') or {}
        quota = int(state.get('quota') or TIME_STOP_QUOTA)
        used = int(state.get('used') or 0)
        paused_at = state.get('paused_at')
        paused_seconds = 0
        if paused_at:
            started = parse_datetime(paused_at)
            if started:
                paused_seconds = max(
                    0, min(int((timezone.now() - started).total_seconds()), max(0, quota - used)),
                )
        time_stop = {'time_stop': {
            'quota': quota,
            'used': used,
            'remaining': max(0, quota - used),
            'paused': bool(paused_at),
            'paused_seconds': paused_seconds,
        }}
    return {
        'enabled': enabled,
        'first_attempt': first_attempt,
        'repeat_draw': repeat_draw,
        'asks_opt_in': asks_opt_in,
        'opted_in': opted_in,
        # 本场开启、要询问、还没选、也还没卡 —— 前端据此弹「是否注入」选择框
        'choice_required': bool(asks_opt_in and not card and attempt.hex_opt_in is None),
        'card': card_payload(card) if card else None,
        'drawn_at': attempt.hex_drawn_at,
        'effects': effects,
        **swap,
        **shuffle,
        **time_stop,
        **({'bet_candidates': [
            item['item_id'] for item in (attempt.snapshot_json or {}).get('questions', [])
            if item.get('difficulty') in ('medium', 'hard')
        ]} if attempt.hex_card == 'core_bet' else {}),
        'redraw': {
            'cost': cost,
            'coupon_available': coupon,
            'free_available': free_redraws > 0,
            'available': bool(card) and (free_redraws > 0 or balance >= cost),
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
        # 开启「重做也抽」的场次不问注入，这里直接返回，由前端自动抽卡。
        if not attempt.session.hex_asks_opt_in:
            return attempt, False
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
    elif card_id == 'death_immunity':
        # 救题号最前的一道已答错题：空题不在 wrong_ids 里，不享受豁免。
        if wrong_ids:
            rescued_id = wrong_ids[0]
            applied['exempt_item_ids'] = [rescued_id]
            earned[rescued_id] = weights[rescued_id]
            correct += 1
            score = score_from(earned)
    elif card_id == 'easy_buffer':
        params = HEX_CARDS_BY_ID[card_id]['params']
        target = next(
            (item for item in items
             if item['item_id'] in wrong_ids and item.get('difficulty') == 'easy'),
            None,
        )
        if target:
            credit = min(
                weights[target['item_id']] * params['credit_ratio'],
                total_points * params['cap_ratio'],
            )
            applied['partial_credit_item_ids'] = [target['item_id']]
            score = round((sum(earned.values()) + credit) / total_points * 100, 1)
    elif card_id == 'last_question_bonus':
        last_item = max(items, key=lambda item: item.get('position') or 0)
        if last_item['item_id'] in full_ids:
            score = raw_score + HEX_CARDS_BY_ID[card_id]['params']['bonus']
    elif card_id == 'streak_bonus':
        need = HEX_CARDS_BY_ID[card_id]['params']['streak']
        streak = 0
        for item in items:
            streak = streak + 1 if item['item_id'] in full_ids else 0
            if streak >= need:
                score = raw_score + HEX_CARDS_BY_ID[card_id]['params']['bonus']
                break
    elif card_id == 'question_sea':
        # 只有「题海」追加的那几道题算奖励，原有题的得分率不受影响。
        sea_ids = (attempt.hex_effects or {}).get('sea_item_ids') or []
        sea_correct = sum(1 for item_id in sea_ids if item_id in full_ids)
        if sea_correct:
            applied['sea_correct'] = sea_correct
            score = raw_score + sea_correct * HEX_CARDS_BY_ID[card_id]['params']['bonus_per_question']

    score = min(100.0, round(score, 1))
    if card_id in SCORE_BONUS_CARDS:
        applied['score_bonus'] = round(score - raw_score, 1)
    return correct, score, raw_score, applied, round(sum(earned.values()), 2), total_points
