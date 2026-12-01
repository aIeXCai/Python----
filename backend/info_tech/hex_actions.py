"""学生主动使用的紫卡。只返回该卡允许揭示的信息。"""

from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from .hex_cards import SWAP_CARDS, TIME_STOP_QUOTA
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


def toggle_time_stop(user, session_id, attempt_id, revision, action):
    """「时间静止」：暂停 / 继续倒计时。

    pause 只记 paused_at、不动 deadline；resume 时把实际暂停时长补进 deadline，
    并从额度里扣掉。暂停期间靠 quiz_services.time_stop_bonus_seconds 顺延超时判定，
    所以即使学生暂停后关掉页面，回来也不会被算超时（额度用完才恢复走表）。
    """
    ensure_student(user)
    with transaction.atomic():
        session = QuizSession.objects.select_for_update().filter(pk=session_id).first()
        attempt = QuizSubmission.objects.select_for_update().filter(
            pk=attempt_id, session_id=session_id, user=user, current_marker=True,
        ).first()
        if not attempt:
            raise HexError('attempt_not_found', '本次作答不存在', 404)
        if (
            not session
            or session.status != QuizSession.STATUS_OPEN
            or attempt.status != QuizSubmission.STATUS_IN_PROGRESS
        ):
            raise HexError('attempt_not_active', '本次作答已结束', 409)
        if attempt.hex_card != 'time_stop':
            raise HexError('hex_card_mismatch', '当前海克斯不能暂停时间', 409)
        if attempt.answer_revision != revision:
            raise HexError('attempt_revision_conflict', '作答版本已变化，请重新加载', 409)

        now = timezone.now()
        effects = dict(attempt.hex_effects or {})
        state = dict(effects.get('time_stop') or {})
        quota = int(state.get('quota') or TIME_STOP_QUOTA)
        used = int(state.get('used') or 0)
        paused_at = state.get('paused_at')
        update_fields = ['hex_effects', 'updated_at']

        if action == 'pause':
            if paused_at:
                return attempt  # 幂等：已经在暂停
            if quota - used <= 0:
                raise HexError('hex_quota_used', '暂停额度已用完', 409)
            if attempt.deadline_at and now >= attempt.deadline_at:
                raise HexError('attempt_deadline_reached', '作答时间已结束', 410)
            state = {'quota': quota, 'used': used, 'paused_at': now.isoformat()}
        else:
            if not paused_at:
                return attempt  # 幂等：本来就没暂停
            started = parse_datetime(paused_at)
            delta = 0
            if started:
                delta = max(0, min(int((now - started).total_seconds()), quota - used))
            if attempt.deadline_at and delta:
                attempt.deadline_at = attempt.deadline_at + timedelta(seconds=delta)
                update_fields.append('deadline_at')
            state = {'quota': quota, 'used': used + delta, 'paused_at': None}
            HexEvent.objects.create(
                attempt=attempt, card='time_stop', action=HexEvent.ACTION_USE,
                payload={'seconds': delta, 'used': state['used']},
            )

        effects['time_stop'] = state
        attempt.hex_effects = effects
        attempt.save(update_fields=update_fields)
        return attempt
