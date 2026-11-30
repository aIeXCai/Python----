"""海克斯抽卡与结算的行为锁定测试。

覆盖：抽卡幂等、禁用/未实现卡不进入抽卡池、积分刷新未开放、免死金牌与疾风的结算、
以及对外分数永远收敛在 0–100（PRD 8.1）。
"""
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from users.models import CustomUser
from points.models import PointsLedger, PointsReason
from points.services import award_points

from .hex_cards import HEX_CARDS, HEX_CARDS_BY_ID, RARITY_ORDER, normalize_rates
from .hex_rewards import CLASSMATE_REWARD, PERSONAL_REWARD, PURPLE_REWARD, self_improvement_target
from .hex_services import _pick_rarity, available_cards
from .models import HexEvent, HexRedrawCoupon, Question, QuizSession, QuizSubmission, Unit


def make_teacher(grade='七年级', username='hex_teacher'):
    return CustomUser.objects.create_user(
        username=username, password='test123', role='teacher',
        display_name='老师', managed_grade=grade,
    )


def make_student(grade='七年级', username='hex_student'):
    return CustomUser.objects.create_user(
        username=username, password='test123', role='student',
        grade=grade, class_num='1', student_number='01', display_name='学生',
    )


def auth(user):
    return {'HTTP_AUTHORIZATION': f'Token {Token.objects.get_or_create(user=user)[0].key}'}


def setup_hex_quiz(case):
    """构造一场 4 题、海克斯开启的小测，并让学生开始首次作答。"""
    case.teacher = make_teacher()
    case.student = make_student()
    case.unit = Unit.objects.create(
        grade='七年级', name='hex_unit', display_name='海克斯单元', order=1,
    )
    for index in range(6):
        Question.objects.create(
            unit=case.unit,
            difficulty='easy',
            category='基础',
            text=f'题目{index}',
            answer='A',
            explanation=f'解析{index}',
            option_a=f'正确{index}',
            option_b=f'错误B{index}',
            option_c=f'错误C{index}',
            option_d=f'错误D{index}',
        )
    case.session = QuizSession.objects.create(
        title='海克斯小测',
        created_by=case.teacher,
        num_questions=4,
        difficulty_ratio={'easy': 4},
        time_limit=20,
        status=QuizSession.STATUS_OPEN,
        opened_at=timezone.now(),
        visible_grades=['七年级'],
    )
    case.session.units.add(case.unit)
    response = case.client.post(
        f'/api/info/quizzes/{case.session.pk}/attempt/', {}, format='json', **auth(case.student),
    )
    case.attempt = QuizSubmission.objects.get(pk=response.json()['attempt_id'])
    return case.attempt


class HexQuizMixin:
    """抽卡、选择注入、提交、重做等通用操作。"""

    def opt_in(self, inject):
        return self.client.post(
            f'/api/info/quizzes/{self.session.pk}/hex/opt-in/',
            {'inject': inject},
            format='json',
            **auth(self.student),
        )

    def draw(self, refresh=False):
        return self.client.post(
            f'/api/info/quizzes/{self.session.pk}/hex/draw/',
            {'refresh': refresh},
            format='json',
            **auth(self.student),
        )

    def only_allow(self, *keep_ids):
        self.session.hex_disabled_cards = [
            card['id'] for card in HEX_CARDS if card['id'] not in keep_ids
        ]
        self.session.save(update_fields=['hex_disabled_cards'])

    def hex_state(self):
        return self.client.get(
            f'/api/info/quizzes/{self.session.pk}/attempt/', **auth(self.student),
        ).json()['hex']

    def submit(self):
        return self.client.post(
            f'/api/info/quizzes/{self.session.pk}/attempt/submit/',
            {'attempt_id': self.attempt.pk, 'revision': 0, 'answers': {}},
            format='json', **auth(self.student),
        )

    def start_retry(self):
        response = self.client.post(
            f'/api/info/quizzes/{self.session.pk}/attempt/', {}, format='json', **auth(self.student),
        )
        return QuizSubmission.objects.get(pk=response.json()['attempt_id'])


class HexDrawTests(HexQuizMixin, APITestCase):
    def setUp(self):
        self.attempt = setup_hex_quiz(self)
        # 抽卡前必须先选择注入；抽卡用例都在「已注入」前提下运行
        self.attempt.hex_opt_in = True
        self.attempt.save(update_fields=['hex_opt_in'])

    def test_draw_is_idempotent(self):
        first = self.draw()
        self.assertEqual(first.status_code, 201)
        second = self.draw()
        self.assertEqual(second.status_code, 200)
        self.assertEqual(
            first.json()['hex']['card']['id'], second.json()['hex']['card']['id'],
        )
        self.assertEqual(
            HexEvent.objects.filter(attempt=self.attempt, action=HexEvent.ACTION_DRAW).count(), 1,
        )

    def test_default_rates_and_fixed_prismatic_threshold_with_disabled_tiers(self):
        rates = normalize_rates()
        self.assertEqual(rates, {'prismatic': 1, 'purple': 17, 'gold': 33, 'gray': 49})
        with patch('info_tech.hex_services._rng') as rng:
            rng.return_value.random.side_effect = [0.00999, 0.01, 0.00999]
            self.assertEqual(_pick_rarity(rates, RARITY_ORDER), 'prismatic')
            self.assertEqual(_pick_rarity(rates, ('prismatic', 'gray')), 'gray')
            self.assertEqual(_pick_rarity(rates, ('purple', 'gray')), 'purple')

    def test_prismatic_is_eligible_on_first_draw_and_redraw(self):
        self.only_allow('prism_jackpot', 'prism_fivefold', 'death_immunity')
        award_points(self.student, 100, reason=PointsReason.TEACHER_ADJUST)
        with patch('info_tech.hex_services._rng') as rng:
            rng.return_value.random.return_value = 0.009
            rng.return_value.choice.side_effect = lambda choices: choices[0]
            self.assertEqual(self.draw().json()['hex']['card']['id'], 'prism_jackpot')
            self.assertEqual(self.draw(refresh=True).json()['hex']['card']['id'], 'prism_fivefold')
            self.client.post(
                f'/api/info/quizzes/{self.session.pk}/attempt/submit/',
                {'attempt_id': self.attempt.pk, 'revision': 0, 'answers': {}},
                format='json', **auth(self.student),
            )
            new = self.client.post(
                f'/api/info/quizzes/{self.session.pk}/attempt/', {}, format='json', **auth(self.student),
            )
            self.assertNotEqual(new.json()['attempt_id'], self.attempt.pk)
            # 重做不再有海克斯：抽卡必须被拒绝
            retry_draw = self.draw()
            self.assertEqual(retry_draw.status_code, 409)
            self.assertEqual(retry_draw.json()['code'], 'hex_first_attempt_only')

    def test_student_payload_carries_hex_state(self):
        self.draw()
        response = self.client.get(
            f'/api/info/quizzes/{self.session.pk}/attempt/', **auth(self.student),
        )
        payload = response.json()
        self.assertTrue(payload['quiz']['hex_enabled'])
        self.assertTrue(payload['hex']['card'])

    def test_disabled_card_is_never_drawn(self):
        self.only_allow('death_immunity')
        response = self.draw()
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()['hex']['card']['id'], 'death_immunity')

    def test_unimplemented_cards_are_not_drawable(self):
        # 只剩一张未实现的卡可用 → 抽卡池为空
        self.only_allow('god_view')
        response = self.draw()
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()['code'], 'hex_pool_empty')

    def test_draw_rejected_when_hex_disabled(self):
        self.session.hex_enabled = False
        self.session.save(update_fields=['hex_enabled'])
        response = self.draw()
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()['code'], 'hex_disabled')

    def test_redraw_rejected_without_points(self):
        self.draw()
        response = self.draw(refresh=True)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()['code'], 'insufficient_points')

    def test_redraw_spends_points_and_swaps_card(self):
        from decimal import Decimal

        from points.models import PointsAccount, PointsReason
        from points.services import award_points

        first = self.draw()
        award_points(self.student, Decimal('100.0'), reason=PointsReason.TEACHER_ADJUST)
        response = self.draw(refresh=True)

        self.assertEqual(response.status_code, 201)
        self.assertNotEqual(
            response.json()['hex']['card']['id'], first.json()['hex']['card']['id'],
        )
        self.assertEqual(
            PointsAccount.objects.get(user=self.student).balance, Decimal('0.0'),
        )
        self.assertEqual(response.json()['hex']['redraw']['balance'], '0.0')

    def test_gale_halves_remaining_time(self):
        self.only_allow('gale')
        before = QuizSubmission.objects.get(pk=self.attempt.pk).deadline_at
        response = self.draw()
        self.assertEqual(response.json()['hex']['card']['id'], 'gale')
        after = QuizSubmission.objects.get(pk=self.attempt.pk).deadline_at
        remaining_before = (before - timezone.now()).total_seconds()
        remaining_after = (after - timezone.now()).total_seconds()
        self.assertLess(remaining_after, remaining_before * 0.75)

    def test_time_expansion_uses_original_duration_and_caps_at_three_minutes(self):
        self.only_allow('time_expansion')
        self.attempt.deadline_at = self.attempt.started_at + timedelta(minutes=5)
        self.attempt.save(update_fields=['deadline_at'])
        original = self.attempt.deadline_at
        self.assertEqual(self.draw().json()['hex']['effects']['extra_seconds'], 120)
        self.attempt.refresh_from_db()
        self.assertEqual(self.attempt.deadline_at, original + timedelta(seconds=120))
        self.only_allow('death_immunity')
        award_points(self.student, 100, reason=PointsReason.TEACHER_ADJUST)
        self.draw(refresh=True)
        self.attempt.refresh_from_db()
        self.assertEqual(self.attempt.deadline_at, original)
        response = self.client.post(
            f'/api/info/quizzes/{self.session.pk}/attempt/submit/',
            {'attempt_id': self.attempt.pk, 'revision': 0, 'answers': {}},
            format='json', **auth(self.student),
        )
        self.assertEqual(response.status_code, 200)
        # 上限 180 秒改在另一场小测的首答上验证：重做已经没有海克斯了
        other = QuizSession.objects.create(
            title='加时上限小测', created_by=self.teacher, num_questions=4,
            difficulty_ratio={'easy': 4}, time_limit=20,
            status=QuizSession.STATUS_OPEN, opened_at=timezone.now(),
            visible_grades=['七年级'],
        )
        other.units.add(self.unit)
        other.hex_disabled_cards = [card['id'] for card in HEX_CARDS if card['id'] != 'time_expansion']
        other.save(update_fields=['hex_disabled_cards'])
        retry = self.client.post(
            f'/api/info/quizzes/{other.pk}/attempt/', {}, format='json', **auth(self.student),
        )
        other_attempt = QuizSubmission.objects.get(pk=retry.json()['attempt_id'])
        other_attempt.hex_opt_in = True
        other_attempt.save(update_fields=['hex_opt_in'])
        capped = self.client.post(
            f'/api/info/quizzes/{other.pk}/hex/draw/', {}, format='json', **auth(self.student),
        )
        self.assertEqual(capped.json()['hex']['effects']['extra_seconds'], 180)

    def test_last_stand_allows_saving_and_resume_after_original_deadline(self):
        now = timezone.now()
        original = now + timedelta(seconds=4)
        self.attempt.deadline_at = original
        self.attempt.save(update_fields=['deadline_at'])
        self.only_allow('last_stand')
        self.assertEqual(self.draw().json()['hex']['effects']['extra_seconds'], 90)
        self.attempt.refresh_from_db()
        self.assertEqual(self.attempt.deadline_at, original + timedelta(seconds=90))
        with patch('django.utils.timezone.now', return_value=original + timedelta(seconds=5)):
            url = f'/api/info/quizzes/{self.session.pk}/attempt/'
            resumed = self.client.post(url, {}, format='json', **auth(self.student)).json()
            self.assertEqual(resumed['attempt_id'], self.attempt.pk)
            self.assertEqual(resumed['remaining_seconds'], 85)
            response = self.client.put(
                url + 'answers/', {'attempt_id': self.attempt.pk, 'revision': 0, 'answers': {}},
                format='json', **auth(self.student),
            )
            self.assertEqual(response.status_code, 200)

    def test_redraw_away_from_gale_restores_original_deadline(self):
        from decimal import Decimal

        from points.models import PointsReason
        from points.services import award_points

        self.only_allow('gale')
        original_deadline = self.attempt.deadline_at
        self.assertEqual(self.draw().json()['hex']['card']['id'], 'gale')
        self.only_allow('death_immunity')
        award_points(self.student, Decimal('100.0'), reason=PointsReason.TEACHER_ADJUST)
        response = self.draw(refresh=True)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()['hex']['card']['id'], 'death_immunity')
        self.assertEqual(
            QuizSubmission.objects.get(pk=self.attempt.pk).deadline_at,
            original_deadline,
        )

    def test_redraw_away_from_legacy_gale_restores_original_deadline(self):
        from decimal import Decimal

        from points.models import PointsReason
        from points.services import award_points

        self.only_allow('gale')
        original_deadline = self.attempt.deadline_at
        self.draw()
        attempt = QuizSubmission.objects.get(pk=self.attempt.pk)
        attempt.hex_effects.pop('original_deadline_at')
        attempt.save(update_fields=['hex_effects'])
        self.only_allow('death_immunity')
        award_points(self.student, Decimal('100.0'), reason=PointsReason.TEACHER_ADJUST)
        self.draw(refresh=True)
        restored = QuizSubmission.objects.get(pk=self.attempt.pk).deadline_at
        self.assertLess(abs((restored - original_deadline).total_seconds()), 0.01)

    def test_catalog_lists_all_cards_for_teacher(self):
        response = self.client.get('/api/admin/info/hex/cards/', **auth(self.teacher))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()['cards']), len(HEX_CARDS))


class HexOptInTests(HexQuizMixin, APITestCase):
    """首答前「注入 / 老实答题」的选择。

    选择每场只做一次：拒绝注入后不能反悔，重做也不再有海克斯。
    """

    def setUp(self):
        setup_hex_quiz(self)

    def test_first_attempt_asks_for_choice(self):
        hex_state = self.hex_state()
        self.assertTrue(hex_state['enabled'])
        self.assertTrue(hex_state['first_attempt'])
        self.assertTrue(hex_state['choice_required'])
        self.assertIsNone(hex_state['opted_in'])
        self.assertIsNone(hex_state['card'])

    def test_draw_before_choice_is_rejected(self):
        response = self.draw()
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()['code'], 'hex_opt_in_required')

    def test_decline_blocks_draw(self):
        response = self.opt_in(False)
        self.assertEqual(response.status_code, 201)
        self.assertFalse(response.json()['hex']['opted_in'])
        self.assertFalse(response.json()['hex']['choice_required'])

        blocked = self.draw()
        self.assertEqual(blocked.status_code, 409)
        self.assertEqual(blocked.json()['code'], 'hex_declined')

    def test_inject_unlocks_draw(self):
        response = self.opt_in(True)
        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.json()['hex']['opted_in'])
        self.assertFalse(response.json()['hex']['choice_required'])

        drawn = self.draw()
        self.assertEqual(drawn.status_code, 201)
        self.assertTrue(drawn.json()['hex']['card'])

    def test_choice_cannot_be_changed(self):
        self.opt_in(False)
        again = self.opt_in(True)
        self.assertEqual(again.status_code, 200)
        self.assertFalse(again.json()['hex']['opted_in'])
        self.assertEqual(self.draw().json()['code'], 'hex_declined')

    def test_inject_must_be_boolean(self):
        response = self.client.post(
            f'/api/info/quizzes/{self.session.pk}/hex/opt-in/',
            {'inject': 'yes'}, format='json', **auth(self.student),
        )
        self.assertEqual(response.status_code, 400)

    def test_decline_then_retry_never_offers_hex(self):
        self.opt_in(False)
        self.submit()
        self.start_retry()

        hex_state = self.hex_state()
        self.assertFalse(hex_state['enabled'])
        self.assertFalse(hex_state['first_attempt'])
        self.assertFalse(hex_state['choice_required'])
        self.assertIsNone(hex_state['card'])

        self.assertEqual(self.draw().json()['code'], 'hex_first_attempt_only')
        self.assertEqual(self.opt_in(True).json()['code'], 'hex_first_attempt_only')

    def test_inject_then_retry_does_not_draw_again(self):
        self.opt_in(True)
        self.assertEqual(self.draw().status_code, 201)
        self.submit()
        self.start_retry()

        hex_state = self.hex_state()
        self.assertFalse(hex_state['enabled'])
        self.assertIsNone(hex_state['card'])
        self.assertEqual(self.draw().json()['code'], 'hex_first_attempt_only')

    def test_opt_in_rejected_when_hex_disabled(self):
        self.session.hex_enabled = False
        self.session.save(update_fields=['hex_enabled'])
        response = self.opt_in(True)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()['code'], 'hex_disabled')

    def test_opt_in_rejected_after_submit(self):
        self.submit()
        response = self.opt_in(True)
        self.assertEqual(response.status_code, 409)


class HexSettlementFixture(APITestCase):
    def setUp(self):
        self.teacher = make_teacher()
        self.student = make_student()
        self.unit = Unit.objects.create(
            grade='七年级', name='hex_settle', display_name='结算单元', order=1,
        )
        for index in range(10):
            Question.objects.create(
                unit=self.unit,
                difficulty='easy',
                category='基础',
                text=f'题目{index}',
                answer='A',
                explanation='',
                option_a=f'正确{index}',
                option_b=f'错误B{index}',
                option_c=f'错误C{index}',
                option_d=f'错误D{index}',
            )
        self.session = QuizSession.objects.create(
            title='结算小测',
            created_by=self.teacher,
            num_questions=10,
            difficulty_ratio={'easy': 10},
            time_limit=20,
            status=QuizSession.STATUS_OPEN,
            opened_at=timezone.now(),
            visible_grades=['七年级'],
        )
        self.session.units.add(self.unit)
        response = self.client.post(
            f'/api/info/quizzes/{self.session.pk}/attempt/', {}, format='json', **auth(self.student),
        )
        self.attempt = QuizSubmission.objects.get(pk=response.json()['attempt_id'])
        # 结算用例都建立在「首答已注入并抽到卡」之上
        self.attempt.hex_opt_in = True
        self.attempt.save(update_fields=['hex_opt_in'])

    def answers(self, wrong=0):
        items = self.attempt.snapshot_json['questions']
        result = {item['item_id']: item['correct_option'] for item in items}
        for item in items[:wrong]:
            result[item['item_id']] = next(
                letter for letter in 'ABCD' if letter != item['correct_option']
            )
        return result

    def submit(self, answers):
        fresh = QuizSubmission.objects.get(pk=self.attempt.pk)
        return self.client.post(
            f'/api/info/quizzes/{self.session.pk}/attempt/submit/',
            {
                'attempt_id': fresh.pk,
                'revision': fresh.answer_revision,
                'answers': answers,
            },
            format='json',
            **auth(self.student),
        )

    def set_card(self, card_id, params=None):
        self.attempt.hex_card = card_id
        self.attempt.hex_rarity = HEX_CARDS_BY_ID[card_id]['rarity']
        self.attempt.hex_drawn_at = timezone.now()
        self.attempt.hex_effects = {'params': params or {}, 'usage': {}, 'redraws': 0}
        self.attempt.save(update_fields=[
            'hex_card', 'hex_rarity', 'hex_drawn_at', 'hex_effects',
        ])


class HexSettlementTests(HexSettlementFixture):
    def test_baseline_without_card(self):
        response = self.submit(self.answers(wrong=2))
        self.assertEqual(response.json()['score'], 80.0)
        attempt = QuizSubmission.objects.get(pk=self.attempt.pk)
        self.assertIsNone(attempt.raw_score)

    def test_death_immunity_rounds_single_wrong_to_full(self):
        self.set_card('death_immunity')
        response = self.submit(self.answers(wrong=1))
        self.assertEqual(response.json()['score'], 100.0)
        attempt = QuizSubmission.objects.get(pk=self.attempt.pk)
        self.assertEqual(attempt.raw_score, 90.0)
        self.assertEqual(attempt.correct_count, 10)

    def test_death_immunity_does_not_save_two_wrong(self):
        self.set_card('death_immunity')
        response = self.submit(self.answers(wrong=2))
        self.assertEqual(response.json()['score'], 80.0)

    def test_gale_multiplies_and_caps_score(self):
        self.set_card('gale', {'time_factor': 0.5, 'score_multiplier': 1.5})
        response = self.submit(self.answers(wrong=2))
        # 80 × 1.5 = 120 → 封顶 100
        self.assertEqual(response.json()['score'], 100.0)
        attempt = QuizSubmission.objects.get(pk=self.attempt.pk)
        self.assertEqual(attempt.raw_score, 80.0)

    def test_gale_keeps_gradient_below_cap(self):
        self.set_card('gale', {'time_factor': 0.5, 'score_multiplier': 1.5})
        response = self.submit(self.answers(wrong=5))
        # 50 × 1.5 = 75
        self.assertEqual(response.json()['score'], 75.0)

    def test_gale_uses_additive_branch_when_it_is_higher(self):
        self.set_card('gale')
        self.assertEqual(self.submit(self.answers(wrong=7)).json()['score'], 50.0)
        self.attempt.refresh_from_db()
        self.assertEqual(self.attempt.raw_score, 30.0)

    def test_score_never_exceeds_hundred(self):
        for card_id in ('death_immunity', 'gale'):
            attempt = QuizSubmission.objects.get(pk=self.attempt.pk)
            attempt.status = QuizSubmission.STATUS_IN_PROGRESS
            attempt.current_marker = True
            attempt.save(update_fields=['status', 'current_marker'])
            self.set_card(card_id, {'score_multiplier': 1.5})
            response = self.submit(self.answers(wrong=0))
            self.assertLessEqual(response.json()['score'], 100.0)

    def test_result_payload_marks_exempted_question(self):
        self.set_card('death_immunity')
        self.submit(self.answers(wrong=1))
        response = self.client.get(
            f'/api/info/quizzes/{self.session.pk}/result/', **auth(self.student),
        )
        payload = response.json()
        self.assertEqual(payload['hex']['card']['id'], 'death_immunity')
        self.assertNotIn('raw_score', payload['hex'])
        self.assertEqual(QuizSubmission.objects.get(pk=self.attempt.pk).raw_score, 90.0)
        self.assertTrue(payload['question_results'][0]['exempted'])


class HexSkipOneTests(HexSettlementFixture):
    """「跳过一题」：受保护题按答对计分，分母保持不变。"""

    def skip(self, position=None, clear=False):
        payload = {'clear': True} if clear else {'position': position}
        return self.client.post(
            f'/api/info/quizzes/{self.session.pk}/hex/skip/',
            payload, format='json', **auth(self.student),
        )

    def test_skip_wrong_question_lifts_score_to_full(self):
        self.set_card('skip_one', {'skip': 1})
        # 保护第 1 道错题后按整卷十题计满分
        response = self.skip(1)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['skip_positions'], [1])

        result = self.submit(self.answers(wrong=1))
        self.assertEqual(result.json()['score'], 100.0)
        attempt = QuizSubmission.objects.get(pk=self.attempt.pk)
        self.assertEqual(attempt.total_count, 10)
        self.assertEqual(attempt.correct_count, 10)
        self.assertEqual(attempt.raw_score, 90.0)

    def test_protecting_correct_question_does_not_add_or_subtract_points(self):
        self.set_card('skip_one', {'skip': 1})
        self.skip(10)
        result = self.submit(self.answers(wrong=1))
        attempt = QuizSubmission.objects.get(pk=self.attempt.pk)
        self.assertEqual(attempt.total_count, 10)
        self.assertEqual(attempt.correct_count, 9)
        self.assertEqual(result.json()['score'], 90.0)
        self.assertEqual(attempt.raw_score, 90.0)

    def test_only_one_position_is_kept(self):
        self.set_card('skip_one', {'skip': 1})
        self.skip(3)
        response = self.skip(7)
        self.assertEqual(response.json()['skip_positions'], [7])

    def test_clear_removes_protection(self):
        self.set_card('skip_one', {'skip': 1})
        self.skip(1)
        response = self.skip(clear=True)
        self.assertEqual(response.json()['skip_positions'], [])
        result = self.submit(self.answers(wrong=1))
        self.assertEqual(result.json()['score'], 90.0)

    def test_requires_skip_one_card(self):
        self.set_card('death_immunity')
        self.assertEqual(self.skip(1).status_code, 409)

    def test_rejects_invalid_position(self):
        self.set_card('skip_one', {'skip': 1})
        self.assertEqual(self.skip(99).status_code, 400)

    def test_result_keeps_protected_wrong_question_for_review(self):
        self.set_card('skip_one', {'skip': 1})
        self.skip(1)
        self.submit(self.answers(wrong=1))
        result = self.client.get(
            f'/api/info/quizzes/{self.session.pk}/result/', **auth(self.student),
        ).json()
        self.assertEqual(result['hex']['protected_position'], 1)
        self.assertEqual(result['hex']['score_bonus'], 10.0)
        self.assertEqual(len(result['question_results']), 1)
        self.assertTrue(result['question_results'][0]['protected'])

    def test_protection_counts_a_blank_question_and_keeps_all_ten_questions(self):
        self.set_card('skip_one')
        self.skip(1)
        answers = self.answers(wrong=3)
        answers.pop(self.attempt.snapshot_json['questions'][0]['item_id'])
        result = self.submit(answers).json()
        self.assertEqual((result['score'], result['total_count']), (80.0, 10))

    def test_historical_records_keep_old_skip_rules_in_review(self):
        self.set_card('skip_one')
        self.skip(1)
        self.submit(self.answers(wrong=2))
        QuizSubmission.objects.filter(pk=self.attempt.pk).update(
            score=88.9, total_count=9, correct_count=8, hex_effects={'skip_positions': [1]},
        )
        result = self.client.get(
            f'/api/info/quizzes/{self.session.pk}/result/', **auth(self.student),
        ).json()
        self.assertEqual(result['hex']['skip_positions'], [1])
        self.assertIsNone(result['hex']['protected_position'])
        self.assertEqual(len(result['question_results']), 1)


class PrismaticSettlementTests(HexSettlementFixture):
    def result(self, student=None):
        return self.client.get(
            f'/api/info/quizzes/{self.session.pk}/result/', **auth(student or self.student),
        ).json()

    def reward(self, student=None, source=PERSONAL_REWARD):
        return PointsLedger.objects.filter(
            user=student or self.student, reason=PointsReason.HEX_REWARD, source_type=source,
        )

    def submit_other(self, student):
        url = f'/api/info/quizzes/{self.session.pk}/attempt/'
        attempt = self.client.post(url, {}, format='json', **auth(student)).json()
        result = self.client.post(url + 'submit/', {
            'attempt_id': attempt['attempt_id'], 'revision': attempt['revision'], 'answers': {},
        }, format='json', **auth(student))
        self.assertEqual(result.status_code, 200)

    def test_jackpot_credits_once_and_stays_separate_from_quiz_points(self):
        self.set_card('prism_jackpot')
        self.assertFalse(self.reward().exists())
        self.assertEqual(self.submit(self.answers(wrong=2)).status_code, 200)
        self.assertEqual(self.submit(self.answers(wrong=2)).status_code, 200)
        self.assertEqual(self.reward().get().delta, Decimal('1000.0'))
        self.assertEqual(self.result()['hex']['bonus_points'], '1000.0')

    def test_fivefold_uses_its_own_attempt_even_after_a_higher_retry(self):
        self.set_card('prism_fivefold')
        self.assertEqual(self.submit(self.answers(wrong=2)).json()['score'], 80.0)
        self.assertEqual(self.reward().get().delta, Decimal('400.0'))
        self.assertEqual(self.result()['hex']['bonus_points'], '400.0')
        retry = self.client.post(
            f'/api/info/quizzes/{self.session.pk}/attempt/', {}, format='json', **auth(self.student),
        )
        self.attempt = QuizSubmission.objects.get(pk=retry.json()['attempt_id'])
        self.submit(self.answers())
        self.assertEqual(self.reward().get().delta, Decimal('400.0'))

    def test_perfect_preserves_original_score_and_review(self):
        self.set_card('prism_perfect')
        result = self.submit(self.answers(wrong=4)).json()
        self.assertEqual((result['score'], result['correct_count']), (100.0, 6))
        self.attempt.refresh_from_db()
        self.assertEqual(self.attempt.raw_score, 60.0)
        detail = self.result()
        self.assertEqual(len(detail['question_results']), 4)
        self.assertTrue(detail['hex']['full_score_awarded'])
        self.assertNotIn('raw_score', detail['hex'])

    def test_rescue_marks_only_three_answered_wrong_items(self):
        self.set_card('prism_rescue')
        answers = self.answers(wrong=5)
        items = self.attempt.snapshot_json['questions']
        answers.pop(items[0]['item_id'])
        result = self.submit(answers).json()
        self.assertEqual((result['score'], result['correct_count']), (80.0, 8))
        self.attempt.refresh_from_db()
        self.assertEqual(self.attempt.raw_score, 50.0)
        detail = self.result()
        self.assertEqual(detail['hex']['rescued_count'], 3)
        self.assertEqual(
            {item['item_id'] for item in detail['question_results'] if item.get('rescued')},
            {item['item_id'] for item in items[1:4]},
        )

    def test_expired_submission_does_not_trigger_prismatic_effects(self):
        for card in ('prism_jackpot', 'prism_perfect', 'prism_rescue'):
            with self.subTest(card=card):
                self.set_card(card)
                self.attempt.deadline_at = timezone.now() - timedelta(seconds=10)
                self.attempt.save(update_fields=['deadline_at'])
                result = self.submit(self.answers()).json()
                self.assertEqual(result['status'], QuizSubmission.STATUS_TIMED_OUT)
                self.assertEqual(result['score'], 0.0)
                self.assertFalse(self.reward().exists())
                retry = self.client.post(
                    f'/api/info/quizzes/{self.session.pk}/attempt/', {}, format='json', **auth(self.student),
                )
                self.attempt = QuizSubmission.objects.get(pk=retry.json()['attempt_id'])

    def test_class_joy_credits_earlier_and_later_classmates_once(self):
        def make_classmate(name, number, class_num='1'):
            return CustomUser.objects.create_user(
                username=name, password='test123', role='student',
                grade='七年级', class_num=class_num, student_number=number,
            )

        earlier = make_classmate('hex_earlier', '2')
        later = make_classmate('hex_later', '3')
        other_class = make_classmate('hex_other_class', '1', '2')
        self.submit_other(earlier)
        self.submit_other(other_class)
        self.assertFalse(self.reward(earlier, CLASSMATE_REWARD).exists())
        self.set_card('prism_class_joy')
        self.submit(self.answers())
        self.submit(self.answers())
        self.assertEqual(self.reward().get().delta, Decimal('300.0'))
        self.assertEqual(self.reward(earlier, CLASSMATE_REWARD).get().delta, Decimal('20.0'))
        self.assertEqual(self.result(earlier)['hex']['classmate_points'], '20.0')
        self.assertFalse(self.reward(later, CLASSMATE_REWARD).exists())
        self.assertFalse(self.reward(other_class, CLASSMATE_REWARD).exists())
        self.assertFalse(self.reward(self.student, CLASSMATE_REWARD).exists())
        self.submit_other(later)
        self.submit_other(later)
        self.assertEqual(self.reward(later, CLASSMATE_REWARD).get().delta, Decimal('20.0'))


class PurpleSettlementTests(HexSettlementFixture):
    def reward(self):
        return PointsLedger.objects.filter(user=self.student, source_type=PURPLE_REWARD)

    def result(self):
        return self.client.get(
            f'/api/info/quizzes/{self.session.pk}/result/', **auth(self.student),
        ).json()

    def retry(self):
        response = self.client.post(
            f'/api/info/quizzes/{self.session.pk}/attempt/', {}, format='json', **auth(self.student),
        )
        self.assertEqual(response.status_code, 201)
        self.attempt = QuizSubmission.objects.get(pk=response.json()['attempt_id'])

    def set_difficulty(self, positions, difficulty):
        for item in self.attempt.snapshot_json['questions']:
            if item['position'] in positions:
                item['difficulty'] = difficulty
        self.attempt.save(update_fields=['snapshot_json'])

    def test_pool_uses_the_actual_paper_difficulty(self):
        eligible = lambda: {card['id'] for card in available_cards(self.attempt)}
        self.assertNotIn('hard_hunter', eligible())
        self.assertIn('easy_mastery', eligible())
        self.set_difficulty(range(1, 8), 'medium')
        self.set_difficulty([8], 'hard')
        self.assertIn('hard_hunter', eligible())
        self.assertNotIn('easy_mastery', eligible())

    def test_hard_hunter_rewards_only_correct_hard_questions_and_caps_bonus(self):
        self.set_difficulty([2, 4, 5, 6], 'hard')
        self.set_card('hard_hunter')
        result = self.submit(self.answers(wrong=3)).json()
        self.assertEqual((result['score'], result['correct_count']), (82.0, 7))
        self.assertEqual(self.result()['hex']['score_bonus'], 12.0)

    def test_partial_refund_marks_only_two_answered_wrong_questions(self):
        self.set_card('partial_refund')
        answers = self.answers(wrong=4)
        items = self.attempt.snapshot_json['questions']
        answers.pop(items[0]['item_id'])
        result = self.submit(answers).json()
        self.assertEqual((result['score'], result['correct_count']), (70.0, 6))
        detail = self.result()
        self.assertEqual(detail['hex']['score_bonus'], 10.0)
        self.assertEqual(
            {item['item_id'] for item in detail['question_results'] if item['partial_credit']},
            {items[1]['item_id'], items[2]['item_id']},
        )

    def test_violet_gift_can_only_be_awarded_once_per_card_per_session(self):
        self.set_card('violet_gift')
        self.assertFalse(self.reward().exists())
        self.submit(self.answers())
        self.submit(self.answers())
        self.assertEqual(self.reward().get().delta, Decimal('120.0'))
        self.assertEqual(self.result()['hex']['purple_bonus_points'], '120.0')
        self.retry()
        self.assertNotIn('violet_gift', {card['id'] for card in available_cards(self.attempt)})
        self.set_card('violet_gift')
        self.submit(self.answers())
        self.assertEqual(self.reward().count(), 1)
        self.assertIsNone(self.result()['hex']['purple_bonus_points'])

    def test_easy_mastery_requires_every_easy_question_correct(self):
        self.set_card('easy_mastery')
        missing = self.answers()
        missing.pop(self.attempt.snapshot_json['questions'][0]['item_id'])
        self.submit(missing)
        self.assertFalse(self.reward().exists())
        self.retry()
        self.set_difficulty([1], 'medium')
        self.set_card('easy_mastery')
        self.submit(self.answers(wrong=1))
        self.assertEqual(self.reward().get().delta, Decimal('160.0'))

    def test_elite_bounty_requires_ninety_raw_score(self):
        self.set_card('elite_bounty')
        self.submit(self.answers(wrong=2))
        self.assertFalse(self.reward().exists())
        self.retry()
        self.set_card('elite_bounty')
        self.submit(self.answers(wrong=1))
        self.assertEqual(self.reward().get().delta, Decimal('100.0'))


class PurpleInteractiveTests(HexSettlementFixture):
    @property
    def items(self):
        return self.attempt.snapshot_json['questions']

    def request_payload(self, **kwargs):
        self.attempt.refresh_from_db()
        return {'attempt_id': self.attempt.pk, 'revision': self.attempt.answer_revision, **kwargs}

    def save(self, answers, **kwargs):
        return self.client.put(
            f'/api/info/quizzes/{self.session.pk}/attempt/answers/',
            self.request_payload(answers=answers, **kwargs), format='json', **auth(self.student),
        )

    def use(self, *item_ids):
        return self.client.post(
            f'/api/info/quizzes/{self.session.pk}/hex/use/',
            self.request_payload(item_ids=list(item_ids)), format='json', **auth(self.student),
        )

    def test_insurance_recovers_on_resume_and_scores_two_backup_hits(self):
        self.set_card('double_insurance')
        backups = {item['item_id']: item['correct_option'] for item in self.items[:2]}
        answers = self.answers(wrong=3)
        self.assertEqual(self.save(answers, backup_answers=backups).status_code, 200)
        resumed = self.client.get(f'/api/info/quizzes/{self.session.pk}/attempt/', **auth(self.student)).json()
        self.assertEqual(resumed['saved_answers'], answers)
        self.assertEqual(resumed['hex']['effects']['backup_answers'], backups)
        self.assertEqual(self.submit(answers).json()['score'], 90.0)
        self.attempt.refresh_from_db()
        self.assertEqual(self.attempt.raw_score, 70.0)
        result = self.client.get(f'/api/info/quizzes/{self.session.pk}/result/', **auth(self.student)).json()
        self.assertEqual(sum(item['backup_hit'] for item in result['question_results']), 2)

    def test_backup_rejects_missing_card_equal_answer_and_third_question(self):
        backups = {item['item_id']: item['correct_option'] for item in self.items[:3]}
        answers = self.answers(wrong=3)
        first = self.items[0]['item_id']
        self.assertEqual(self.save(answers, backup_answers={first: backups[first]}).status_code, 409)
        self.set_card('double_insurance')
        self.assertEqual(self.save(answers, backup_answers=backups).json()['code'], 'hex_backup_limit')
        self.assertEqual(self.save(answers, backup_answers={first: answers[first]}).json()['code'], 'invalid_backup_answer')
        self.assertEqual(self.save({}, backup_answers={first: backups[first]}).json()['code'], 'invalid_backup_answer')
        self.assertEqual(self.save(answers, backup_answers={first: backups[first]}).status_code, 200)
        self.assertEqual(self.save(answers, backup_answers={}).status_code, 200)
        self.attempt.refresh_from_db()
        self.assertEqual(self.attempt.hex_effects['backup_answers'], {})

    def test_core_bet_requires_unanswered_questions_with_a_challenge_and_locks_selection(self):
        self.set_card('core_bet')
        ids = [item['item_id'] for item in self.items]
        self.assertEqual(self.use(ids[0], ids[1]).status_code, 400)
        self.items[1]['difficulty'] = 'medium'
        self.attempt.save(update_fields=['snapshot_json'])
        self.assertEqual(self.save({ids[2]: self.items[2]['correct_option']}).status_code, 200)
        self.assertEqual(self.use(ids[1], ids[2]).status_code, 400)
        response = self.use(ids[0], ids[1])
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['hex']['effects']['interaction']['picked_item_ids'], ids[:2])
        self.assertEqual(self.use(ids[1], ids[3]).status_code, 409)
        answers = self.answers()
        for item in self.items[2:5]:
            del answers[item['item_id']]
        self.assertEqual(self.submit(answers).json()['score'], 82.0)

    def test_elimination_reveals_only_wrong_options_and_respects_limits(self):
        for card, limit, exclusions in [('lamp', 2, 1), ('double_choice', 1, 2)]:
            with self.subTest(card=card):
                self.set_card(card)
                for item in self.items[:limit]:
                    response = self.use(item['item_id'])
                    self.assertEqual(response.status_code, 200)
                    excluded = response.json()['hex']['effects']['interaction']['excluded_options'][item['item_id']]
                    self.assertEqual(len(excluded), exclusions)
                    self.assertNotIn(item['correct_option'], excluded)
                    self.assertEqual(self.use(item['item_id']).status_code, 409)
                self.assertEqual(self.use(self.items[limit]['item_id']).status_code, 409)

    def test_review_is_once_and_scoped_to_saved_answers(self):
        ids = [item['item_id'] for item in self.items[:3]]
        answers = {item_id: self.answers(wrong=1)[item_id] for item_id in ids}
        self.set_card('omniscient')
        self.assertEqual(self.use().json()['code'], 'hex_no_answers')
        self.save(answers)
        payload = self.use().json()['hex']['effects']['interaction']['review']
        self.assertEqual(payload, {'answered_count': 3, 'wrong_count': 1})
        self.assertEqual(self.use().status_code, 409)
        self.set_card('red_alert')
        payload = self.use().json()['hex']['effects']['interaction']['review']
        self.assertEqual(payload, {'answered_count': 3, 'item_id': ids[0]})
        self.assertEqual(self.use().status_code, 409)


class FinalPurpleTests(HexSettlementFixture):
    def add_spare(self, name, difficulty='easy'):
        return Question.objects.create(
            unit=self.unit, difficulty=difficulty, text=name, answer='A',
            option_a='正确', option_b='错 B', option_c='错 C', option_d='错 D',
        )

    def use(self, ids):
        self.attempt.refresh_from_db()
        return self.client.post(
            f'/api/info/quizzes/{self.session.pk}/hex/use/',
            {'attempt_id': self.attempt.pk, 'revision': self.attempt.answer_revision, 'item_ids': ids},
            format='json', **auth(self.student),
        )

    def new_attempt(self, session=None):
        response = self.client.post(
            f'/api/info/quizzes/{(session or self.session).pk}/attempt/',
            {}, format='json', **auth(self.student),
        )
        self.assertEqual(response.status_code, 201)
        return QuizSubmission.objects.get(pk=response.json()['attempt_id'])

    def test_easy_shuffle_requires_two_spares_and_replaces_three_before_answers(self):
        ids = lambda: {card['id'] for card in available_cards(self.attempt)}
        self.assertNotIn('easy_shuffle', ids())
        self.add_spare('备题 1')
        self.assertNotIn('easy_shuffle', ids())
        self.add_spare('备题 2')
        self.add_spare('备题 3')
        self.assertIn('easy_shuffle', ids())
        self.set_card('easy_shuffle')
        items = self.attempt.snapshot_json['questions']
        selected = [item['item_id'] for item in items[:3]]
        old_sources = {item['source_question_id'] for item in items}
        response = self.use(selected)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['hex']['effects']['interaction']['replaced_positions'], [1, 2, 3])
        self.assertNotIn('retired_source_ids', data['hex']['effects'])
        self.assertTrue(all('correct_option' not in item and 'source_question_id' not in item for item in data['questions']))
        self.attempt.refresh_from_db()
        updated = self.attempt.snapshot_json['questions']
        self.assertEqual(len({item['source_question_id'] for item in updated}), 10)
        self.assertTrue(all(item['source_question_id'] not in old_sources for item in updated[:3]))
        self.assertEqual([item['position'] for item in updated], list(range(1, 11)))
        self.assertEqual(self.use([updated[0]['item_id']]).status_code, 409)

    def test_swap_preserves_difficulty_and_only_clears_the_old_answer(self):
        self.set_card('same_tier_swap')
        self.attempt.snapshot_json['questions'][0]['difficulty'] = 'hard'
        self.attempt.save(update_fields=['snapshot_json'])
        first, second = self.attempt.snapshot_json['questions'][:2]
        self.add_spare('仅易题')
        self.assertEqual(self.use([first['item_id']]).status_code, 400)
        self.add_spare('困难备题', 'hard')
        import json
        self.attempt.answers_json = json.dumps({first['item_id']: 'A', second['item_id']: 'B'})
        self.attempt.save(update_fields=['answers_json'])
        response = self.use([first['item_id']])
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['saved_answers'], {second['item_id']: 'B'})
        self.attempt.refresh_from_db()
        self.assertEqual(self.attempt.snapshot_json['questions'][0]['difficulty'], 'hard')

    def test_downgrade_uses_easy_spare_at_full_value(self):
        self.set_card('downgrade')
        first = self.attempt.snapshot_json['questions'][0]
        first['difficulty'] = 'medium'
        self.attempt.save(update_fields=['snapshot_json'])
        self.add_spare('降维备题')
        self.assertEqual(self.use([first['item_id']]).status_code, 200)
        self.attempt.refresh_from_db()
        first = self.attempt.snapshot_json['questions'][0]
        self.assertEqual(first['difficulty'], 'easy')
        self.assertEqual(self.submit({first['item_id']: first['correct_option']}).json()['score'], 10.0)

    def test_self_improvement_uses_historical_raw_score_not_boosted_score(self):
        self.assertNotIn('self_improvement', {card['id'] for card in available_cards(self.attempt)})
        self.set_card('prism_perfect')
        self.assertEqual(self.submit(self.answers(wrong=3)).json()['score'], 100.0)
        self.attempt = self.new_attempt()
        # 重做不再抽卡：直接注入卡面，单独验证「按历史原始分而不是加成后的分」结算
        self.set_card('self_improvement')
        target = self_improvement_target(self.attempt)
        self.assertEqual(target, 80.0)
        effects = dict(self.attempt.hex_effects)
        effects['target_raw_score'] = target
        self.attempt.hex_effects = effects
        self.attempt.save(update_fields=['hex_effects'])
        self.assertEqual(self.submit(self.answers(wrong=2)).json()['score'], 80.0)
        reward = PointsLedger.objects.get(user=self.student, source_type=PURPLE_REWARD)
        self.assertEqual(reward.delta, Decimal('200.0'))

    def test_coupon_is_awarded_once_and_redeemed_across_sessions_at_half_cost(self):
        self.set_card('redraw_coupon')
        self.submit({})
        self.submit({})
        coupon = HexRedrawCoupon.objects.get(user=self.student)
        self.assertEqual(coupon.awarded_attempt_id, self.attempt.pk)

        other = QuizSession.objects.create(
            title='另一个小测', created_by=self.teacher, num_questions=4,
            status=QuizSession.STATUS_OPEN, time_limit=20,
        )
        other.units.add(self.unit)
        other_attempt = self.new_attempt(other)
        # 另一场小测的首次作答：先选注入才可抽卡
        other_attempt.hex_opt_in = True
        other_attempt.save(update_fields=['hex_opt_in'])
        url = f'/api/info/quizzes/{other.pk}/hex/draw/'
        draw = self.client.post(url, {}, format='json', **auth(self.student))
        self.assertEqual(draw.json()['hex']['redraw']['cost'], 50)
        rejected = self.client.post(url, {'refresh': True}, format='json', **auth(self.student))
        self.assertEqual(rejected.status_code, 409)
        coupon.refresh_from_db()
        self.assertIsNone(coupon.consumed_at)
        award_points(self.student, 150, reason=PointsReason.TEACHER_ADJUST)
        used = self.client.post(url, {'refresh': True}, format='json', **auth(self.student)).json()
        self.assertEqual(used['hex']['redraw']['cost'], 100)
        self.assertEqual(used['hex']['redraw']['balance'], '100.0')
        coupon.refresh_from_db()
        self.assertEqual(coupon.consumed_attempt.session_id, other.pk)
        second = self.client.post(url, {'refresh': True}, format='json', **auth(self.student)).json()
        self.assertEqual(second['hex']['redraw']['balance'], '0.0')
