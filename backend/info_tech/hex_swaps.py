"""仅从本次试卷范围内抽取未出过的备用题。"""

from django.db.models import Count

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
    return offers


def swap_questions(attempt, items, selected_ids, rng):
    from .hex_services import HexError

    offers = swap_offers(attempt)
    offer = offers.get(attempt.hex_card)
    if not offer or not 1 <= len(selected_ids) <= offer['max_count'] or len(set(selected_ids)) != len(selected_ids):
        raise HexError('invalid_hex_selection', '换题机会已使用、题数超限，或当前没有足够的备用题', 409)
    if not set(selected_ids).issubset(offer['item_ids']):
        raise HexError('invalid_hex_selection', '所选题目不符合换题条件', 400)

    wanted = 'easy' if attempt.hex_card in ('easy_shuffle', 'downgrade') else items[selected_ids[0]]['difficulty']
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
