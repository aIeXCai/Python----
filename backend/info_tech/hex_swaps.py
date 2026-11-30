"""仅从本次试卷范围内抽取未出过的备用题。"""

from django.db.models import Count
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from .hex_cards import HEX_CARDS_BY_ID
from .models import Question
from .quiz_snapshot import DISPLAY_LETTERS, snapshot_question


def spare_questions(attempt):
    snapshot = attempt.snapshot_json or {}
    unit_ids = snapshot.get('unit_ids')
    if unit_ids is None:
        unit_ids = attempt.session.units.values_list('pk', flat=True)
    used = {item.get('source_question_id') for item in snapshot.get('questions', [])}
    used.update((attempt.hex_effects or {}).get('retired_source_ids', []))
    return Question.objects.filter(unit_id__in=unit_ids, answer__in=DISPLAY_LETTERS).exclude(pk__in=used)


def swap_offers(attempt):
    if (attempt.hex_effects or {}).get('interaction', {}).get('replaced_positions'):
        return {}
    counts = {row['difficulty']: row['count'] for row in spare_questions(attempt).values('difficulty').annotate(count=Count('pk'))}
    items = (attempt.snapshot_json or {}).get('questions', [])
    easy = [item['item_id'] for item in items if item.get('difficulty') == 'easy']
    harder = [item['item_id'] for item in items if item.get('difficulty') in ('medium', 'hard')]
    same = [item['item_id'] for item in items if counts.get(item.get('difficulty'), 0)]
    easy_capacity = min(3, len(easy), counts.get('easy', 0))
    offers = {}
    if easy_capacity >= 2 and not attempt.answers and attempt.answer_revision == 0:
        offers['easy_shuffle'] = {'item_ids': easy, 'max_count': easy_capacity}
    if same:
        offers['same_tier_swap'] = {'item_ids': same, 'max_count': 1}
    if harder and counts.get('easy'):
        offers['downgrade'] = {'item_ids': harder, 'max_count': 1}
    # 金色「熟题换挡」：只换一道易题，不要求首次作答前使用（与紫色基础洗牌的区别）。
    if easy and counts.get('easy'):
        offers['easy_swap_gold'] = {'item_ids': easy, 'max_count': 1}
    return offers


def swap_questions(attempt, items, selected_ids, rng):
    from .hex_services import HexError

    offers = swap_offers(attempt)
    offer = offers.get(attempt.hex_card)
    if not offer or not 1 <= len(selected_ids) <= offer['max_count'] or len(set(selected_ids)) != len(selected_ids):
        raise HexError('invalid_hex_selection', '换题机会已使用、题数超限，或当前没有足够的备用题', 409)
    if not set(selected_ids).issubset(offer['item_ids']):
        raise HexError('invalid_hex_selection', '所选题目不符合换题条件', 400)

    wanted = (
        'easy' if attempt.hex_card in ('easy_shuffle', 'downgrade', 'easy_swap_gold')
        else items[selected_ids[0]]['difficulty']
    )
    pool = list(spare_questions(attempt).filter(difficulty=wanted))
    if len(pool) < len(selected_ids):
        raise HexError('hex_spares_unavailable', '备用题不足，请重新选择', 409)
    replacements = {}
    for item_id, question in zip(selected_ids, rng.sample(pool, len(selected_ids))):
        replacement = snapshot_question(question, items[item_id]['position'], rng)
        # 卷面分跟着位置走：换进来的题继承被换掉那道题的分值，否则总分会对不上
        replacement['points'] = items[item_id].get('points', replacement.get('score'))
        replacements[item_id] = replacement
    snapshot = attempt.snapshot_json
    attempt.snapshot_json = {
        **snapshot, 'questions': [replacements.get(item['item_id'], item) for item in snapshot['questions']],
    }
    return sorted(items[item_id]['position'] for item_id in selected_ids)


def extend_for_question_sea(attempt, params, rng):
    """「题海无边」：抽到即往卷尾追加额外题。

    额外题 `points` 记为 0——它们不占卷面分，只用于「答对每题 +4」的奖励判定。
    若给它们正常分值，卷面会被撑到 120 分，原有题的权重被稀释，
    等于把一张干扰卡变成送分卡。
    """
    snapshot = attempt.snapshot_json or {}
    items = list(snapshot.get('questions') or [])
    extra = int(params.get('extra') or 0)
    if extra <= 0 or not items:
        return []
    pool = list(spare_questions(attempt))
    if not pool:
        return []
    easy = [question for question in pool if question.difficulty == 'easy']
    others = [question for question in pool if question.difficulty != 'easy']
    rng.shuffle(easy)
    rng.shuffle(others)
    picked = (easy + others)[:extra]
    next_position = max((item.get('position') or 0) for item in items) + 1
    added = []
    for question in picked:
        item = snapshot_question(question, next_position, rng)
        item['points'] = 0
        item['bonus_only'] = True
        added.append(item)
        next_position += 1
    attempt.snapshot_json = {**snapshot, 'questions': items + added}
    return added


def shuffle_current_question(attempt, position, rng):
    """「错题洗牌」：把当前位置的题换成一道没出过的备用题。

    自动触发的效果，不抛业务错：冷却中、次数用尽、没有备用题都返回
    `replaced=False` + `reason`，前端静默跳过，不打断学生答题。
    调用方负责加锁与保存。
    """
    from .hex_services import HexError
    from .quiz_services import canonical_answers

    if attempt.hex_card != 'wrong_shuffle':
        raise HexError('hex_card_mismatch', '当前海克斯不支持此操作', 409)
    params = HEX_CARDS_BY_ID['wrong_shuffle']['params']
    effects = dict(attempt.hex_effects or {})
    state = dict(effects.get('shuffle') or {})
    used = int(state.get('count') or 0)
    limit = int(params['session_limit'])
    positions = dict(state.get('positions') or {})
    key = str(position)

    def skipped(reason):
        return {'replaced': False, 'reason': reason, 'used': used, 'limit': limit}

    if used >= limit:
        return skipped('exhausted')
    now = timezone.now()
    last_at = parse_datetime(state['last_at']) if state.get('last_at') else None
    if last_at and (now - last_at).total_seconds() < int(params['interval']):
        return skipped('cooldown')
    if int(positions.get(key) or 0) >= int(params['per_item_limit']):
        return skipped('item_limit')

    items = list((attempt.snapshot_json or {}).get('questions') or [])
    target = next((item for item in items if item.get('position') == position), None)
    if not target or target.get('kind', 'choice') != 'choice':
        return skipped('not_choice')

    pool = list(spare_questions(attempt).filter(difficulty=target.get('difficulty')))
    if not pool:
        pool = list(spare_questions(attempt))
    if not pool:
        return skipped('no_spares')

    question = rng.choice(pool)
    replacement = snapshot_question(question, target['position'], rng)
    # 卷面分跟着位置走，与主动换题同一口径
    replacement['points'] = target.get('points', replacement.get('score'))
    attempt.snapshot_json = {
        **attempt.snapshot_json,
        'questions': [
            replacement if item['item_id'] == target['item_id'] else item for item in items
        ],
    }
    answers = dict(attempt.answers or {})
    answers.pop(target['item_id'], None)
    attempt.answers_json = canonical_answers(answers)
    retired = list(effects.get('retired_source_ids') or [])
    retired.append(target.get('source_question_id'))
    positions[key] = int(positions.get(key) or 0) + 1
    attempt.hex_effects = {
        **effects,
        'shuffle': {'count': used + 1, 'positions': positions, 'last_at': now.isoformat()},
        'retired_source_ids': retired,
    }
    attempt.answer_revision = (attempt.answer_revision or 0) + 1
    return {
        'replaced': True,
        'position': position,
        'item_id': replacement['item_id'],
        'old_item_id': target['item_id'],
        'used': used + 1,
        'remaining': max(0, limit - used - 1),
        'limit': limit,
    }
