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
from .hex_rewards import (
    CLASSMATE_REWARD,
    GOLD_REWARD,
    PERSONAL_REWARD,
    PURPLE_REWARD,
    self_improvement_target,
)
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
        # 卡池已全部实现，这里临时把一张卡标成未实现，验证抽卡仍会过滤掉它
        card = HEX_CARDS_BY_ID['wrong_shuffle']
        card['implemented'] = False
        try:
            self.only_allow('wrong_shuffle')
            response = self.draw()
        finally:
            card['implemented'] = True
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


class HexRepeatDrawTests(HexQuizMixin, APITestCase):
    """场次开关「允许重复抽取海克斯」：默认关，打开后每次作答都抽、不再问注入。"""

    def setUp(self):
        self.attempt = setup_hex_quiz(self)
        self.session.hex_repeat_draw = True
        self.session.save(update_fields=['hex_repeat_draw'])

    def test_first_attempt_skips_the_opt_in_dialog(self):
        hex_state = self.hex_state()
        self.assertTrue(hex_state['enabled'])
        self.assertTrue(hex_state['repeat_draw'])
        self.assertFalse(hex_state['asks_opt_in'])
        self.assertFalse(hex_state['choice_required'])
        self.assertTrue(hex_state['opted_in'])
        self.assertIsNone(hex_state['card'])

        drawn = self.draw()
        self.assertEqual(drawn.status_code, 201)
        self.assertTrue(drawn.json()['hex']['card'])

    def test_opt_in_endpoint_is_a_noop_and_does_not_record_a_choice(self):
        response = self.opt_in(False)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()['hex']['choice_required'])
        self.assertIsNone(QuizSubmission.objects.get(pk=self.attempt.pk).hex_opt_in)
        # 没记录成「拒绝」，所以照样能抽
        self.assertEqual(self.draw().status_code, 201)

    def test_retry_draws_a_fresh_card(self):
        self.assertEqual(self.draw().status_code, 201)
        self.submit()
        self.start_retry()

        hex_state = self.hex_state()
        self.assertTrue(hex_state['enabled'])
        self.assertFalse(hex_state['first_attempt'])
        self.assertFalse(hex_state['choice_required'])
        self.assertIsNone(hex_state['card'])

        drawn = self.draw()
        self.assertEqual(drawn.status_code, 201)
        self.assertTrue(drawn.json()['hex']['card'])

    def test_switch_off_keeps_the_old_first_attempt_only_rule(self):
        self.session.hex_repeat_draw = False
        self.session.save(update_fields=['hex_repeat_draw'])
        self.attempt.hex_opt_in = True
        self.attempt.save(update_fields=['hex_opt_in'])
        self.draw()
        self.submit()
        self.start_retry()

        self.assertFalse(self.hex_state()['enabled'])
        self.assertEqual(self.draw().json()['code'], 'hex_first_attempt_only')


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

    def test_death_immunity_rescues_only_the_first_wrong_question(self):
        """牌库 PRD 口径：救题号最前的一道错题，不是把整卷拉满。错 2 题 80 → 90。"""
        self.set_card('death_immunity')
        response = self.submit(self.answers(wrong=2))
        self.assertEqual(response.json()['score'], 90.0)
        attempt = QuizSubmission.objects.get(pk=self.attempt.pk)
        self.assertEqual(attempt.raw_score, 80.0)
        self.assertEqual(attempt.correct_count, 9)

    def test_death_immunity_matches_prd_example_seventy_to_eighty(self):
        """PRD 例子：10 题等分卷答对 7 题，原始分 70，最终分 80。"""
        self.set_card('death_immunity')
        response = self.submit(self.answers(wrong=3))
        self.assertEqual(response.json()['score'], 80.0)
        attempt = QuizSubmission.objects.get(pk=self.attempt.pk)
        self.assertEqual(attempt.raw_score, 70.0)
        self.assertEqual(attempt.correct_count, 8)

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


class GoldUsefulSettlementTests(HexSettlementFixture):
    """金色「很有用」：4 张改分卡 + 6 张积分卡（牌库 PRD 2026-11-25 定稿）。"""

    def gold_points(self):
        return sum(
            Decimal(value) for value in PointsLedger.objects.filter(
                user=self.student, reason=PointsReason.HEX_REWARD,
                source_type=GOLD_REWARD,
            ).values_list('delta', flat=True)
        )

    def mark_difficulty(self, index, difficulty):
        snapshot = self.attempt.snapshot_json
        snapshot['questions'][index]['difficulty'] = difficulty
        self.attempt.snapshot_json = snapshot
        self.attempt.save(update_fields=['snapshot_json'])

    # ── 改分卡 ────────────────────────────────────────────────────────────
    def test_easy_buffer_adds_half_question_capped_at_five(self):
        self.set_card('easy_buffer')
        response = self.submit(self.answers(wrong=1))
        # 90 + 10×0.5 = 95，未触及 5 分上限
        self.assertEqual(response.json()['score'], 95.0)

    def test_easy_buffer_never_adds_more_than_five(self):
        """单题分值再大也只补 5 分：上限按卷面 5% 计，不是按题分一半。"""
        snapshot = self.attempt.snapshot_json
        for index, item in enumerate(snapshot['questions']):
            item['points'] = 40 if index == 0 else 60 / 9
        self.attempt.snapshot_json = snapshot
        self.attempt.save(update_fields=['snapshot_json'])
        self.set_card('easy_buffer')
        # 只错那道 40 分的大题：原始分 60，补 min(20, 5) = 5
        self.assertEqual(self.submit(self.answers(wrong=1)).json()['score'], 65.0)

    def test_last_question_bonus_counts_the_final_position(self):
        self.set_card('last_question_bonus')
        # 前 5 题错、后 5 题对：50 + 10 = 60
        self.assertEqual(self.submit(self.answers(wrong=5)).json()['score'], 60.0)

    def test_last_question_bonus_ignores_wrong_last_question(self):
        self.set_card('last_question_bonus')
        items = self.attempt.snapshot_json['questions']
        answers = {item['item_id']: item['correct_option'] for item in items}
        last = items[-1]
        answers[last['item_id']] = next(
            letter for letter in 'ABCD' if letter != last['correct_option']
        )
        self.assertEqual(self.submit(answers).json()['score'], 90.0)

    def test_streak_bonus_needs_three_in_a_row(self):
        self.set_card('streak_bonus')
        # 前 4 题错，从第 5 题起连续 6 题对：60 + 5 = 65
        self.assertEqual(self.submit(self.answers(wrong=4)).json()['score'], 65.0)

    def test_streak_bonus_does_not_fire_when_broken(self):
        self.set_card('streak_bonus')
        items = self.attempt.snapshot_json['questions']
        answers = {item['item_id']: item['correct_option'] for item in items}
        # 每隔一题错一题，最长连对只有 1
        for index in range(0, len(items), 2):
            item = items[index]
            answers[item['item_id']] = next(
                letter for letter in 'ABCD' if letter != item['correct_option']
            )
        self.assertEqual(self.submit(answers).json()['score'], 50.0)

    # ── 积分卡 ────────────────────────────────────────────────────────────
    def test_pass_supply_pays_at_sixty(self):
        self.set_card('pass_supply')
        response = self.submit(self.answers(wrong=4))
        self.assertEqual(response.json()['score'], 60.0)
        self.assertEqual(self.gold_points(), Decimal('25'))

    def test_pass_supply_skips_below_sixty(self):
        self.set_card('pass_supply')
        self.submit(self.answers(wrong=5))
        self.assertEqual(self.gold_points(), Decimal('0'))

    def test_eighty_catch_pays_at_eighty(self):
        self.set_card('eighty_catch')
        self.submit(self.answers(wrong=2))
        self.assertEqual(self.gold_points(), Decimal('45'))

    def test_mid_hard_bounty_needs_a_correct_hard_question(self):
        self.set_card('mid_hard_bounty')
        self.mark_difficulty(0, 'hard')
        self.submit(self.answers(wrong=0))
        self.assertEqual(self.gold_points(), Decimal('35'))

    def test_mid_hard_bounty_skips_when_challenge_question_is_wrong(self):
        self.set_card('mid_hard_bounty')
        self.mark_difficulty(0, 'hard')
        # 只把难题答错，其余全对
        self.submit(self.answers(wrong=1))
        self.assertEqual(self.gold_points(), Decimal('0'))

    def test_wrong_refund_pays_five_per_wrong_question(self):
        self.set_card('wrong_refund')
        self.submit(self.answers(wrong=3))
        self.assertEqual(self.gold_points(), Decimal('15'))

    def test_wrong_refund_caps_at_twenty_five(self):
        self.set_card('wrong_refund')
        self.submit(self.answers(wrong=6))
        self.assertEqual(self.gold_points(), Decimal('25'))

    def test_wrong_refund_does_not_count_blank_answers(self):
        self.set_card('wrong_refund')
        answers = self.answers(wrong=0)
        for item in self.attempt.snapshot_json['questions'][:4]:
            answers.pop(item['item_id'], None)
        self.submit(answers)
        self.assertEqual(self.gold_points(), Decimal('0'))

    def test_double_points_doubles_the_final_score(self):
        self.set_card('double_points')
        self.submit(self.answers(wrong=2))
        # 80 × 2 = 160
        self.assertEqual(self.gold_points(), Decimal('160'))

    def test_double_points_caps_at_two_hundred(self):
        self.set_card('double_points')
        self.submit(self.answers(wrong=0))
        self.assertEqual(self.gold_points(), Decimal('200'))

    def test_finish_medal_pays_when_fast_and_above_eighty(self):
        self.set_card('finish_medal')
        self.submit(self.answers(wrong=0))
        self.assertEqual(self.gold_points(), Decimal('50'))

    def test_finish_medal_skips_when_submitted_late(self):
        self.set_card('finish_medal')
        # 20 分钟小测的第 80% 是 16 分钟，这里改成 18 分钟才交
        self.attempt.started_at = timezone.now() - timedelta(minutes=18)
        self.attempt.save(update_fields=['started_at'])
        self.submit(self.answers(wrong=0))
        self.assertEqual(self.gold_points(), Decimal('0'))


class GoldUsefulDrawTests(HexQuizMixin, HexSettlementFixture):
    """需要走抽卡路径的两张：加时沙漏、换卡回礼。"""

    def test_hourglass_adds_capped_sixty_seconds(self):
        self.only_allow('hourglass')
        before = QuizSubmission.objects.get(pk=self.attempt.pk).deadline_at
        response = self.draw()
        self.assertEqual(response.status_code, 201)
        after = QuizSubmission.objects.get(pk=self.attempt.pk).deadline_at
        # 20 分钟 × 15% = 180 秒，被 60 秒上限截住
        self.assertAlmostEqual((after - before).total_seconds(), 60, delta=2)

    def test_redraw_gift_refunds_points_and_grants_a_free_redraw(self):
        from points.services import balance_for

        self.only_allow('redraw_gift', 'freeze')
        award_points(self.student, 200, reason=PointsReason.TEACHER_ADJUST)
        first = self.draw().json()
        self.assertEqual(first['hex']['card']['id'], 'freeze')

        gift = self.draw(refresh=True).json()
        self.assertEqual(gift['hex']['card']['id'], 'redraw_gift')
        self.assertEqual(gift['hex']['redraw']['cost'], 0)
        self.assertTrue(gift['hex']['redraw']['free_available'])
        # 花 100 又退 100，余额没变
        self.assertEqual(balance_for(self.student), Decimal('200'))

        free = self.draw(refresh=True).json()
        self.assertEqual(free['hex']['card']['id'], 'freeze')
        self.assertEqual(balance_for(self.student), Decimal('200'))

    def test_redraw_gift_is_not_offered_on_the_first_free_draw(self):
        self.only_allow('redraw_gift')
        response = self.draw()
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()['code'], 'hex_pool_empty')


class GoldInteractiveTests(HexSettlementFixture):
    """单题排雷、定点复核、熟题换挡。"""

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

    def add_spares(self, count=3):
        for index in range(count):
            Question.objects.create(
                unit=self.unit, difficulty='easy', category='基础',
                text=f'备用{index}', answer='A', explanation='',
                option_a='甲', option_b='乙', option_c='丙', option_d='丁',
            )

    def test_single_mine_excludes_one_option_and_uses_up(self):
        self.set_card('single_mine')
        first = self.use(self.items[0]['item_id'])
        self.assertEqual(first.status_code, 200)
        excluded = first.json()['hex']['effects']['interaction']['excluded_options']
        self.assertEqual(len(excluded[self.items[0]['item_id']]), 1)
        self.assertNotIn(
            self.items[0]['correct_option'], excluded[self.items[0]['item_id']],
        )
        # 只有一次机会
        self.assertEqual(self.use(self.items[1]['item_id']).status_code, 409)

    def test_spot_check_tells_right_or_wrong_without_the_answer(self):
        self.set_card('spot_check')
        target = self.items[0]['item_id']
        self.save({target: self.items[0]['correct_option']})
        body = self.use(target).json()
        check = body['hex']['effects']['interaction']['spot_check']
        self.assertEqual(check['item_id'], target)
        self.assertTrue(check['correct'])
        self.assertNotIn('correct_option', str(check))

    def test_spot_check_flags_a_wrong_answer(self):
        self.set_card('spot_check')
        target = self.items[0]['item_id']
        wrong = next(letter for letter in 'ABCD' if letter != self.items[0]['correct_option'])
        self.save({target: wrong})
        body = self.use(target).json()
        self.assertFalse(body['hex']['effects']['interaction']['spot_check']['correct'])

    def test_spot_check_requires_an_answer(self):
        self.set_card('spot_check')
        self.assertEqual(self.use(self.items[0]['item_id']).status_code, 400)

    def test_easy_swap_gold_replaces_one_easy_question(self):
        self.add_spares()
        self.set_card('easy_swap_gold')
        target = self.items[0]['item_id']
        response = self.use(target)
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body['hex']['effects']['interaction']['replaced_positions'], [1])
        self.assertEqual(len(body['questions']), 10)
        # 换进来的题占了原位置，且原答案被清空
        self.assertEqual(body['questions'][0]['position'], 1)
        self.assertNotIn(target, body['saved_answers'])

    def test_single_mine_never_excludes_the_selected_answer(self):
        self.set_card('single_mine')
        target = self.items[0]
        wrong = next(letter for letter in 'ABCD' if letter != target['correct_option'])
        self.save({target['item_id']: wrong})
        body = self.use(target['item_id']).json()
        excluded = body['hex']['effects']['interaction']['excluded_options'][target['item_id']]
        self.assertNotIn(wrong, excluded)


class GoldMehCardTests(HexQuizMixin, APITestCase):
    """金色「完全鸡肋」6 张：能抽到、只改表现、不动分数与积分。"""

    MEH_IDS = ['gut_feeling', 'gold_numbers', 'lucky_number', 'confetti', 'gold_seal', 'energy_bar']

    def setUp(self):
        self.attempt = setup_hex_quiz(self)
        self.attempt.hex_opt_in = True
        self.attempt.save(update_fields=['hex_opt_in'])

    def test_six_meh_cards_are_defined_and_drawable(self):
        from .hex_cards import GOLD_TIER_MEH, HEX_CARDS_BY_ID, drawable_cards

        for card_id in self.MEH_IDS:
            card = HEX_CARDS_BY_ID[card_id]
            self.assertEqual(card['rarity'], 'gold', card_id)
            self.assertEqual(card['tier'], GOLD_TIER_MEH, card_id)
            self.assertTrue(card['implemented'], card_id)
        drawable = {card['id'] for card in drawable_cards()}
        self.assertLessEqual(set(self.MEH_IDS), drawable)

    def test_meh_group_gets_ten_percent_of_gold(self):
        from .hex_cards import gold_tier_weights

        # 「有点用」还没开发，它的 35% 让给其余两组：55/65 与 10/65
        weights = gold_tier_weights({'useful', 'meh'})
        self.assertAlmostEqual(weights['useful'], 55 / 65, places=6)
        self.assertAlmostEqual(weights['meh'], 10 / 65, places=6)
        self.assertNotIn('soso', weights)

    def test_lucky_number_is_fixed_when_drawn(self):
        self.only_allow('lucky_number')
        drawn = self.draw()
        self.assertEqual(drawn.status_code, 201)
        self.assertEqual(drawn.json()['hex']['card']['id'], 'lucky_number')

        number = drawn.json()['hex']['effects']['params']['lucky_number']
        self.assertIsInstance(number, int)
        self.assertGreaterEqual(number, 1)
        self.assertLessEqual(number, 99)
        # 刷新页面重读状态，数字不能变
        self.assertEqual(self.hex_state()['effects']['params']['lucky_number'], number)

    def test_meh_card_does_not_change_score_or_points(self):
        self.only_allow('energy_bar')
        self.assertEqual(self.draw().json()['hex']['card']['id'], 'energy_bar')
        self.submit()

        attempt = QuizSubmission.objects.get(pk=self.attempt.pk)
        self.assertEqual(attempt.status, QuizSubmission.STATUS_SUBMITTED)
        self.assertEqual(attempt.hex_card, 'energy_bar')
        self.assertEqual(attempt.raw_score, 0.0)
        self.assertEqual(attempt.score, 0.0)
        self.assertFalse(
            PointsLedger.objects.filter(
                user=self.student, reason=PointsReason.HEX_REWARD, source_type=GOLD_REWARD,
            ).exists()
        )


class GrayReshapeCardTests(HexQuizMixin, APITestCase):
    """灰色三张：手滑、错题洗牌、题海无边（前两张之前是空卡 / 不可抽）。"""

    def setUp(self):
        self.attempt = setup_hex_quiz(self)
        self.attempt.hex_opt_in = True
        self.attempt.save(update_fields=['hex_opt_in'])

    # ── 工具 ──────────────────────────────────────────────────────────────

    def snapshot_items(self):
        self.attempt.refresh_from_db()
        return self.attempt.snapshot_json['questions']

    def answers(self, wrong_positions=()):
        """按快照的 correct_option 造一份全对答案，指定题号改成错答。"""
        payload = {}
        for item in self.snapshot_items():
            letter = item['correct_option']
            if item['position'] in wrong_positions:
                letter = next(option for option in 'ABCD' if option != letter)
            payload[item['item_id']] = letter
        return payload

    def submit_answers(self, answers):
        self.attempt.refresh_from_db()
        return self.client.post(
            f'/api/info/quizzes/{self.session.pk}/attempt/submit/',
            {
                'attempt_id': self.attempt.pk,
                'revision': self.attempt.answer_revision,
                'answers': answers,
            },
            format='json',
            **auth(self.student),
        )

    def shuffle(self, position=1):
        return self.client.post(
            f'/api/info/quizzes/{self.session.pk}/hex/shuffle/',
            {'attempt_id': self.attempt.pk, 'position': position},
            format='json',
            **auth(self.student),
        )

    def rewind_shuffle_clock(self, seconds=11):
        """把上次洗牌时间往前拨，绕过 10 秒冷却，便于连续测次数上限。"""
        self.attempt.refresh_from_db()
        effects = dict(self.attempt.hex_effects or {})
        state = dict(effects.get('shuffle') or {})
        state['last_at'] = (timezone.now() - timedelta(seconds=seconds)).isoformat()
        effects['shuffle'] = state
        self.attempt.hex_effects = effects
        self.attempt.save(update_fields=['hex_effects'])

    def add_spares(self, count=8):
        """补足备用题：同一题要连换 3 次，题库只有 6 道不够用。"""
        for index in range(100, 100 + count):
            Question.objects.create(
                unit=self.unit, difficulty='easy', category='基础',
                text=f'备用题目{index}', answer='A', explanation='',
                option_a='正确', option_b='错误B', option_c='错误C', option_d='错误D',
            )

    # ── 卡池 ──────────────────────────────────────────────────────────────

    def test_three_cards_are_defined_and_drawable(self):
        from .hex_cards import drawable_cards

        drawable = {card['id'] for card in drawable_cards()}
        for card_id in ('slip', 'wrong_shuffle', 'question_sea'):
            card = HEX_CARDS_BY_ID[card_id]
            self.assertEqual(card['rarity'], 'gray', card_id)
            self.assertTrue(card['implemented'], card_id)
            self.assertIn(card_id, drawable)

    # ── 题海无边 ──────────────────────────────────────────────────────────

    def test_question_sea_appends_spare_questions_as_bonus(self):
        self.only_allow('question_sea')
        drawn = self.draw()
        self.assertEqual(drawn.status_code, 201)
        self.assertEqual(drawn.json()['hex']['card']['id'], 'question_sea')

        items = self.snapshot_items()
        # 题库 6 道、卷面取 4 道 → 备用只有 2 道，全加进来
        self.assertEqual(len(items), 6)
        self.assertEqual(len(drawn.json()['questions']), 6)
        bonus = [item for item in items if item.get('bonus_only')]
        self.assertEqual(len(bonus), 2)
        self.assertTrue(all(item['points'] == 0 for item in bonus))
        self.assertEqual(
            set(drawn.json()['hex']['effects']['sea_item_ids']),
            {item['item_id'] for item in bonus},
        )
        # 追加题排在卷尾，题号连续
        self.assertEqual([item['position'] for item in bonus], [5, 6])

    def test_question_sea_gives_four_points_per_correct_bonus_question(self):
        self.only_allow('question_sea')
        self.draw()
        # 原卷 4 题错 1 题 → 75 分；附加 2 题全对 → +8
        response = self.submit_answers(self.answers(wrong_positions=(1,)))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['score'], 83.0)
        attempt = QuizSubmission.objects.get(pk=self.attempt.pk)
        self.assertEqual(attempt.raw_score, 75.0)
        self.assertEqual((attempt.hex_effects or {}).get('sea_item_ids') and True, True)

    def test_question_sea_never_pushes_score_over_hundred(self):
        self.only_allow('question_sea')
        self.draw()
        response = self.submit_answers(self.answers())
        self.assertEqual(response.json()['score'], 100.0)

    def test_redraw_away_from_question_sea_restores_original_paper(self):
        """换掉题海无边时，追加的 0 分题必须一起撤掉。

        否则会出现「卡面写着小字诅咒、卷子却有 15 题」：那几道题 points=0，
        换卡后 sea_item_ids 被重置，它们既拿不到 +4 奖励，又永远算 0 分。
        """
        self.only_allow('question_sea')
        self.assertEqual(self.draw().json()['hex']['card']['id'], 'question_sea')
        self.assertEqual(len(self.snapshot_items()), 6)

        # 换卡要 100 积分，这里直接塞一次免费刷新
        self.attempt.refresh_from_db()
        self.attempt.hex_effects = {**self.attempt.hex_effects, 'free_redraws': 1}
        self.attempt.save(update_fields=['hex_effects'])
        self.only_allow('tiny_font')
        redraw = self.draw(refresh=True)

        self.assertIn(redraw.status_code, (200, 201))
        self.assertEqual(redraw.json()['hex']['card']['id'], 'tiny_font')
        items = self.snapshot_items()
        self.assertEqual(len(items), 4)
        self.assertFalse(any(item.get('bonus_only') for item in items))
        self.assertEqual([item['position'] for item in items], [1, 2, 3, 4])
        # 换卡接口要顺带把回滚后的试卷发给前端，否则页面还挂着 6 题
        self.assertEqual(len(redraw.json()['questions']), 4)

    # ── 错题洗牌 ──────────────────────────────────────────────────────────

    def test_wrong_shuffle_replaces_current_question_and_clears_answer(self):
        self.only_allow('wrong_shuffle')
        drawn = self.draw()
        self.assertEqual(drawn.json()['hex']['card']['id'], 'wrong_shuffle')

        before = next(item for item in self.snapshot_items() if item['position'] == 1)
        # 先答这道题，洗牌后答案必须被清掉
        self.client.put(
            f'/api/info/quizzes/{self.session.pk}/attempt/answers/',
            {
                'attempt_id': self.attempt.pk,
                'revision': 0,
                'answers': {before['item_id']: before['correct_option']},
            },
            format='json',
            **auth(self.student),
        )

        response = self.shuffle(position=1)
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload['shuffle']['replaced'])
        self.assertEqual(payload['shuffle']['used'], 1)
        self.assertNotIn(before['item_id'], payload['saved_answers'])

        after = next(item for item in self.snapshot_items() if item['position'] == 1)
        self.assertNotEqual(after['item_id'], before['item_id'])
        self.assertNotEqual(after['source_question_id'], before['source_question_id'])
        self.assertEqual(after['points'], before['points'])
        self.assertEqual(len(payload['questions']), 4)

    def test_wrong_shuffle_enforces_cooldown_and_limits(self):
        self.add_spares()
        self.only_allow('wrong_shuffle')
        self.draw()

        first = self.shuffle().json()['shuffle']
        self.assertTrue(first['replaced'])
        # 立刻再请求：冷却中，静默跳过
        cooled = self.shuffle().json()['shuffle']
        self.assertFalse(cooled['replaced'])
        self.assertEqual(cooled['reason'], 'cooldown')

        # 同一题最多换 3 次
        for _ in range(2):
            self.rewind_shuffle_clock()
            self.assertTrue(self.shuffle().json()['shuffle']['replaced'])
        self.rewind_shuffle_clock()
        blocked = self.shuffle().json()['shuffle']
        self.assertFalse(blocked['replaced'])
        self.assertEqual(blocked['reason'], 'item_limit')

        # 换别的题还能继续，直到全场 8 次用完
        self.rewind_shuffle_clock()
        self.assertTrue(self.shuffle(position=2).json()['shuffle']['replaced'])
        effects = dict(self.attempt.hex_effects or {})
        effects['shuffle'] = {**(effects.get('shuffle') or {}), 'count': 8}
        self.attempt.hex_effects = effects
        self.attempt.save(update_fields=['hex_effects'])
        self.rewind_shuffle_clock()
        exhausted = self.shuffle(position=3).json()['shuffle']
        self.assertFalse(exhausted['replaced'])
        self.assertEqual(exhausted['reason'], 'exhausted')

    def test_wrong_shuffle_skips_silently_without_spares(self):
        self.only_allow('wrong_shuffle')
        self.draw()
        items = self.snapshot_items()
        # 把库里其余题全部标成「用过」，备用池就空了
        effects = dict(self.attempt.hex_effects or {})
        effects['retired_source_ids'] = list(
            Question.objects.filter(unit=self.unit).values_list('pk', flat=True)
        )
        self.attempt.hex_effects = effects
        self.attempt.save(update_fields=['hex_effects'])

        response = self.shuffle(position=1)
        self.assertEqual(response.status_code, 200)
        payload = response.json()['shuffle']
        self.assertFalse(payload['replaced'])
        self.assertEqual(payload['reason'], 'no_spares')
        # 换不了题也不能动原卷
        self.assertEqual(len(self.snapshot_items()), len(items))

    def test_wrong_shuffle_state_reports_remaining(self):
        self.only_allow('wrong_shuffle')
        self.draw()
        state = self.hex_state()
        self.assertEqual(state['shuffle']['remaining'], 8)
        self.shuffle()
        self.assertEqual(self.hex_state()['shuffle']['remaining'], 7)


class TimeStopCardTests(HexQuizMixin, APITestCase):
    """紫色「时间静止」：主动暂停倒计时，累计 2 分钟，可分段使用。"""

    def setUp(self):
        self.attempt = setup_hex_quiz(self)
        self.attempt.hex_opt_in = True
        self.attempt.save(update_fields=['hex_opt_in'])

    # ── 工具 ──────────────────────────────────────────────────────────────

    def draw_time_stop(self):
        self.only_allow('time_stop')
        response = self.draw()
        self.assertIn(response.status_code, (200, 201))
        state = response.json()['hex']
        self.assertEqual(state['card']['id'], 'time_stop')
        self.attempt.refresh_from_db()
        return state

    def toggle(self, action):
        self.attempt.refresh_from_db()
        return self.client.post(
            f'/api/info/quizzes/{self.session.pk}/hex/time-stop/',
            {
                'attempt_id': self.attempt.pk,
                'revision': self.attempt.answer_revision,
                'action': action,
            },
            format='json', **auth(self.student),
        )

    def state(self):
        self.attempt.refresh_from_db()
        return (self.attempt.hex_effects or {}).get('time_stop') or {}

    def rewind_pause(self, seconds):
        """把暂停起点往前拨，模拟已经暂停了 N 秒。"""
        self.attempt.refresh_from_db()
        effects = dict(self.attempt.hex_effects or {})
        state = dict(effects.get('time_stop') or {})
        state['paused_at'] = (timezone.now() - timedelta(seconds=seconds)).isoformat()
        effects['time_stop'] = state
        self.attempt.hex_effects = effects
        self.attempt.save(update_fields=['hex_effects'])

    # ── 用例 ──────────────────────────────────────────────────────────────

    def test_draw_initializes_quota_without_touching_deadline(self):
        before = self.attempt.deadline_at
        state = self.draw_time_stop()
        self.assertEqual(state['time_stop']['quota'], 120)
        self.assertEqual(state['time_stop']['used'], 0)
        self.assertEqual(state['time_stop']['remaining'], 120)
        self.assertFalse(state['time_stop']['paused'])
        # 抽到卡时不改截止时间，全靠学生自己按需暂停
        self.assertEqual(self.attempt.deadline_at, before)

    def test_pause_keeps_deadline_and_resume_adds_paused_seconds(self):
        self.draw_time_stop()
        deadline = self.attempt.deadline_at

        response = self.toggle('pause')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(self.state()['paused_at'])
        self.assertEqual(self.attempt.deadline_at, deadline)

        self.rewind_pause(30)
        response = self.toggle('resume')
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(self.state()['paused_at'])
        added = (self.attempt.deadline_at - deadline).total_seconds()
        self.assertGreaterEqual(added, 29)
        # 上限留宽：CI 或并行跑测试时，rewind 与 resume 之间可能真实走上几秒
        self.assertLessEqual(added, 45)
        used = self.attempt.hex_effects['time_stop']['used']
        self.assertGreaterEqual(used, 30)
        self.assertLessEqual(used, 45)

    def test_pause_twice_is_idempotent(self):
        self.draw_time_stop()
        self.toggle('pause')
        first = self.state()['paused_at']
        self.assertEqual(self.toggle('pause').status_code, 200)
        self.assertEqual(self.state()['paused_at'], first)

    def test_resume_without_pause_is_idempotent(self):
        self.draw_time_stop()
        deadline = self.attempt.deadline_at
        self.assertEqual(self.toggle('resume').status_code, 200)
        self.assertEqual(self.attempt.deadline_at, deadline)
        self.assertEqual(self.attempt.hex_effects['time_stop']['used'], 0)

    def test_resume_clamps_to_remaining_quota(self):
        self.draw_time_stop()
        deadline = self.attempt.deadline_at
        self.toggle('pause')
        self.rewind_pause(300)  # 停了 5 分钟，但额度只有 2 分钟
        self.assertEqual(self.toggle('resume').status_code, 200)
        self.attempt.refresh_from_db()
        added = (self.attempt.deadline_at - deadline).total_seconds()
        self.assertGreaterEqual(added, 119)
        self.assertLessEqual(added, 121)
        self.assertEqual(self.attempt.hex_effects['time_stop']['used'], 120)

    def test_pause_rejected_when_quota_used_up(self):
        self.draw_time_stop()
        effects = dict(self.attempt.hex_effects)
        effects['time_stop'] = {'quota': 120, 'used': 120, 'paused_at': None}
        self.attempt.hex_effects = effects
        self.attempt.save(update_fields=['hex_effects'])
        response = self.toggle('pause')
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()['code'], 'hex_quota_used')

    def test_paused_attempt_does_not_time_out(self):
        """暂停期间即使原 deadline 已过，剩余时间也不归零、答案仍可保存。"""
        self.draw_time_stop()
        self.toggle('pause')
        self.rewind_pause(30)
        # 把截止时间推到过去，模拟原倒计时已经走完
        self.attempt.refresh_from_db()
        self.attempt.deadline_at = timezone.now() - timedelta(seconds=10)
        self.attempt.save(update_fields=['deadline_at'])

        payload = self.client.get(
            f'/api/info/quizzes/{self.session.pk}/attempt/', **auth(self.student),
        ).json()
        self.assertGreater(payload['remaining_seconds'], 0)

        # 学生端不下发正确答案，从快照里取
        first = (self.attempt.snapshot_json or {})['questions'][0]
        saved = self.client.put(
            f'/api/info/quizzes/{self.session.pk}/attempt/answers/',
            {
                'attempt_id': self.attempt.pk,
                'revision': payload['revision'],
                'answers': {first['item_id']: first['correct_option']},
            },
            format='json', **auth(self.student),
        )
        self.assertEqual(saved.status_code, 200)

    def test_time_stop_not_drawable_without_time_limit(self):
        """不限时场没有倒计时可暂停，抽卡池里不该出现它。"""
        self.session.time_limit = None
        self.session.save(update_fields=['time_limit'])
        self.attempt.refresh_from_db()
        self.attempt.deadline_at = None
        self.attempt.save(update_fields=['deadline_at'])
        ids = [card['id'] for card in available_cards(self.attempt)]
        self.assertNotIn('time_stop', ids)


class NewGrayCardPoolTests(HexQuizMixin, APITestCase):
    """2026-12-01 新增的 7 张灰卡：定义、参数与可抽性。

    这 7 张全部是纯前端表现层（LAYER_FRONTEND），后端只负责把它们放进池子，
    所以这里不测效果，只保证：定义存在、已实现、能抽到、参数与文档一致。
    """

    NEW_GRAY = {
        'time_illusion', 'ink_blot', 'option_echo', 'hold_unlock',
        'number_fog', 'progress_fog', 'text_shed',
    }

    def setUp(self):
        self.attempt = setup_hex_quiz(self)
        self.attempt.hex_opt_in = True
        self.attempt.save(update_fields=['hex_opt_in'])

    def test_gray_pool_has_thirty_cards(self):
        from .hex_cards import HEX_CARDS_BY_RARITY

        gray = HEX_CARDS_BY_RARITY['gray']
        self.assertEqual(len(gray), 30)
        self.assertEqual({card['id'] for card in gray} & self.NEW_GRAY, self.NEW_GRAY)

    def test_all_new_gray_cards_are_implemented_and_drawable(self):
        from .hex_cards import drawable_cards

        from .hex_cards import LAYER_FRONTEND

        drawable = {card['id'] for card in drawable_cards()}
        for card_id in self.NEW_GRAY:
            card = HEX_CARDS_BY_ID[card_id]
            self.assertEqual(card['rarity'], 'gray', card_id)
            self.assertEqual(card['layer'], LAYER_FRONTEND, card_id)
            self.assertTrue(card['implemented'], card_id)
            self.assertIn(card_id, drawable, card_id)

    def test_params_match_the_final_spec(self):
        """五处定稿调整：墨点 5 秒、残影 3 秒、长按 3 秒、题号 0–99 / 10 秒、字迹 8+10 秒。"""
        self.assertEqual(HEX_CARDS_BY_ID['ink_blot']['params']['hold_ms'], 5000)
        self.assertEqual(HEX_CARDS_BY_ID['option_echo']['params']['hold_ms'], 3000)
        self.assertEqual(HEX_CARDS_BY_ID['hold_unlock']['params']['hold_ms'], 3000)

        fog = HEX_CARDS_BY_ID['number_fog']['params']
        self.assertEqual((fog['min'], fog['max'], fog['interval']), (0, 99, 10))

        shed = HEX_CARDS_BY_ID['text_shed']['params']
        self.assertEqual((shed['delay_ms'], shed['hidden_ms']), (5000, 10000))

    def test_monitor_notice_card_is_gone(self):
        """撤掉「监考提示」，不留一张同 id 的空卡。"""
        self.assertNotIn('monitor_notice', HEX_CARDS_BY_ID)

    def test_each_new_card_can_be_drawn(self):
        """逐张只留一张可抽，确认抽卡链路不会因为新卡缺后置处理而报错。"""
        for card_id in sorted(self.NEW_GRAY):
            with self.subTest(card=card_id):
                self.attempt.refresh_from_db()
                self.attempt.hex_card = ''
                self.attempt.hex_rarity = ''
                self.attempt.hex_effects = {}
                self.attempt.save(update_fields=['hex_card', 'hex_rarity', 'hex_effects'])
                self.only_allow(card_id)
                drawn = self.draw()
                self.assertEqual(drawn.status_code, 201, drawn.json())
                self.assertEqual(drawn.json()['hex']['card']['id'], card_id)
