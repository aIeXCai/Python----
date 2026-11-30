"""学生主动使用的紫卡。只返回该卡允许揭示的信息。"""

from django.db import transaction
from django.utils import timezone

from .hex_cards import SWAP_CARDS
from .hex_services import HexError, _rng
from .hex_swaps import swap_questions
from .models import HexEvent, QuizSession, QuizSubmission
from .quiz_services import canonical_answers, ensure_student


def use_interactive_hex(user, session_id, attempt_id, revision, item_ids):
    ensure_student(user)
    with transaction.atomic():
        session = QuizSession.objects.select_for_update().filter(pk=session_id).first()
        attempt = QuizSubmission.objects.select_for_update().filter(
            pk=attempt_id, session_id=session_id, user=user, current_marker=True,
        ).first()
        if not attempt:
            raise HexError('attempt_not_found', '本次作答不存在', 404)
        if session.status != QuizSession.STATUS_OPEN or attempt.status != QuizSubmission.STATUS_IN_PROGRESS:
            raise HexError('attempt_not_active', '本次作答已结束', 409)
        if attempt.deadline_at and timezone.now() >= attempt.deadline_at:
            raise HexError('attempt_deadline_reached', '作答时间已结束', 410)
        if attempt.answer_revision != revision:
            raise HexError('attempt_revision_conflict', '作答版本已变化，请重新加载', 409)

        card = attempt.hex_card
        items = {item['item_id']: item for item in (attempt.snapshot_json or {}).get('questions', [])}
        if any(item_id not in items for item_id in item_ids):
            raise HexError('unknown_quiz_item', '题目不属于本次试卷', 400)
        answers = attempt.answers
        effects = attempt.hex_effects or {}
        interaction = dict(effects.get('interaction', {}))
        changed_fields = []
        if card == 'core_bet':
            if interaction.get('picked_item_ids'):
                raise HexError('hex_already_used', '押注已经确认', 409)
            if len(set(item_ids)) != 2 or any(answers.get(item_id) for item_id in item_ids):
                raise HexError('invalid_hex_selection', '请选择两道尚未作答的题', 400)
            if not any(items[item_id].get('difficulty') in ('medium', 'hard') for item_id in item_ids):
                raise HexError('invalid_hex_selection', '至少选择一道中题或难题', 400)
            interaction['picked_item_ids'] = item_ids
        elif card in ('lamp', 'double_choice', 'single_mine'):
            if len(item_ids) != 1:
                raise HexError('invalid_hex_selection', '请选择一道题', 400)
            item_id = item_ids[0]
            excluded = dict(interaction.get('excluded_options', {}))
            max_items = 2 if card == 'lamp' else 1
            picks = 2 if card == 'double_choice' else 1
            if item_id in excluded or len(excluded) >= max_items:
                raise HexError('hex_already_used', '这道题已排除过，或次数已用完', 409)
            item = items[item_id]
            current = answers.get(item_id)
            wrong_options = [option for option in item['options'] if option != item['correct_option']]
            # 不要排除学生已经选中的那个选项，否则他自己的答案会突然变成「已排除」
            candidates = [option for option in wrong_options if option != current]
            if len(candidates) < picks:
                candidates = wrong_options
            excluded[item_id] = sorted(_rng().sample(candidates, picks))
            interaction['excluded_options'] = excluded
        elif card == 'spot_check':
            # 只告诉「对不对」，绝不透露正确选项是哪个。
            if len(item_ids) != 1:
                raise HexError('invalid_hex_selection', '请选择一道已作答的题', 400)
            if interaction.get('spot_check'):
                raise HexError('hex_already_used', '检查机会已经使用', 409)
            item_id = item_ids[0]
            if not answers.get(item_id):
                raise HexError('hex_no_answers', '请先作答这道题', 400)
            interaction['spot_check'] = {
                'item_id': item_id,
                'correct': answers[item_id] == items[item_id]['correct_option'],
            }
        elif card in ('omniscient', 'red_alert'):
            if item_ids:
                raise HexError('invalid_hex_selection', '本卡检查全卷已答题目', 400)
            if 'review' in interaction:
                raise HexError('hex_already_used', '检查机会已经使用', 409)
            answered = [item_id for item_id in items if answers.get(item_id)]
            if not answered:
                raise HexError('hex_no_answers', '至少作答一道题后才能检查', 400)
            wrong = [item_id for item_id in answered if answers[item_id] != items[item_id]['correct_option']]
            review = {'answered_count': len(answered)}
            if card == 'omniscient':
                review['wrong_count'] = len(wrong)
            else:
                review['item_id'] = _rng().choice(wrong) if wrong else None
            interaction['review'] = review
        elif card in SWAP_CARDS:
            interaction['replaced_positions'] = swap_questions(attempt, items, item_ids, _rng())
            effects = {**effects, 'retired_source_ids': [items[item_id]['source_question_id'] for item_id in item_ids]}
            for item_id in item_ids:
                answers.pop(item_id, None)
            attempt.answers_json = canonical_answers(answers)
            changed_fields.extend(('snapshot_json', 'answers_json'))
        else:
            raise HexError('hex_card_mismatch', '当前海克斯不支持此操作', 409)

        attempt.hex_effects = {**effects, 'interaction': interaction}
        attempt.answer_revision += 1
        attempt.save(update_fields=['hex_effects', 'answer_revision', 'updated_at', *changed_fields])
        HexEvent.objects.create(
            attempt=attempt, card=card, action=HexEvent.ACTION_USE, payload={'item_ids': item_ids},
        )
        return attempt
