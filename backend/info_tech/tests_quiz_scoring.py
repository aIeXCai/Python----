"""分块卷面分（PRD 2026-11-28）：选择题 / 操作题各自设总分，块内再分配。

口径：
- 选择题块：choice_points 等权平分到每题。
- 操作题块：题库分值当权重，等比缩放到 operation_points。
- 单题得分 = 卷面分 × 得分率；操作题得分率 = 答对小项 / 小项总数。
- 对外 score 仍是百分制，points / max_points 记录卷面分。

运行：python manage.py test info_tech.tests_quiz_scoring
"""
import random
from decimal import Decimal

from django.test import TestCase, override_settings
from rest_framework.test import APITestCase

from users.models import CustomUser

from .hex_services import settle_score
from .models import OperationQuestion, OperationScenario, Question, QuizSession, QuizSubmission, Unit
from .operation_grading import answer_ratio, grade_operation_item
from .quiz_snapshot import allocate_points, build_quiz_snapshot, paper_points_preview


class AllocatePointsTest(TestCase):
    def test_sum_is_exact(self):
        cases = [
            ([2, 4, 3, 2], 20, [3.6, 7.3, 5.5, 3.6]),
            ([1, 1, 1], 100, [33.3, 33.3, 33.4]),
            ([1, 1, 1], 10, [3.3, 3.3, 3.4]),
            ([3, 1], 20, [15.0, 5.0]),
        ]
        for weights, total, expected in cases:
            with self.subTest(weights=weights, total=total):
                result = allocate_points(weights, total)
                self.assertEqual(result, expected)
                self.assertEqual(round(sum(result), 1), total)

    def test_equal_weights_are_average(self):
        self.assertEqual(allocate_points([1] * 10, 80), [8.0] * 10)

    def test_zero_weights_falls_back_to_even(self):
        self.assertEqual(allocate_points([0, 0], 10), [5.0, 5.0])


class ScoringFixture(APITestCase):
    def setUp(self):
        self.teacher = CustomUser.objects.create_user(
            username='score-teacher', password='test', role='teacher', managed_grade='八年级',
        )
        self.student = CustomUser.objects.create_user(
            username='score-student', password='test', role='student',
            grade='八年级', class_num='1', student_number='01',
        )
        self.big = Unit.objects.create(
            grade='八年级', name='score_big', display_name='评分测试', order=90,
        )
        self.choice_unit = Unit.objects.create(
            grade='八年级', name='score_choice', display_name='选择题小节', parent=self.big,
        )
        self.operation_unit = Unit.objects.create(
            grade='八年级', name='score_op', display_name='操作题小节', parent=self.big,
        )
        # 20 道选择题，便于测「答对 7/10」
        self.choices = [
            Question.objects.create(
                unit=self.choice_unit, text=f'选择题{index}', answer='A', score=2,
                difficulty='easy', option_a='甲', option_b='乙', option_c='丙', option_d='丁',
            )
            for index in range(20)
        ]
        self.section_questions = [
            OperationQuestion.objects.create(
                unit=self.operation_unit, kind='match', text='请连线', score=4,
                payload_json={'left': ['温度', '湿度'], 'right': ['传感器A', '传感器B']},
                answer_json={'right_for_left': [1, 0]},
            ),
            OperationQuestion.objects.create(
                unit=self.operation_unit, kind='choice_match', text='请填空', score=3,
                payload_json={'groups': [
                    {'stem': '测温度用____', 'options': ['湿度计', '温度计']},
                    {'stem': '测湿度用____', 'options': ['湿度计', '温度计']},
                ]},
                answer_json={'correct': [1, 0]},
            ),
            OperationQuestion.objects.create(
                unit=self.operation_unit, kind='order', text='请排序', score=2,
                payload_json={'steps': ['采集', '传输', '处理']},
                answer_json={'order': [0, 1, 2]},
            ),
            OperationQuestion.objects.create(
                unit=self.operation_unit, kind='single_choice', text='选一个', score=1,
                payload_json={'options': ['甲', '乙', '丙', '丁']},
                answer_json={'correct': 2},
            ),
        ]

    def _session(self, *, num_questions=10, operations=None, choice_points=0, operation_points=0):
        session = QuizSession.objects.create(
            title='分块评分小测', created_by=self.teacher, num_questions=num_questions,
            choice_points=Decimal(str(choice_points)),
            operation_points=Decimal(str(operation_points)),
            difficulty_ratio={'easy': num_questions} if num_questions else {},
        )
        if num_questions:
            session.units.set([self.choice_unit])
        # [] 与「未传」要区分开：纯选择题小测就是空操作题
        operation_list = self.section_questions if operations is None else operations
        session.operation_questions.set([q.pk for q in operation_list])
        return session

    def _attempt(self, session, rng_seed=7):
        snapshot = build_quiz_snapshot(session, rng=random.Random(rng_seed))
        attempt = QuizSubmission.objects.create(
            user=self.student, session=session, snapshot_json=snapshot,
            snapshot_version=2, answers_json='{}', total_count=snapshot['question_count'],
        )
        return attempt, snapshot

    @staticmethod
    def _full_answers(snapshot):
        answers = {}
        for item in snapshot['questions']:
            kind = item.get('kind')
            if kind in ('choice', 'single_choice'):
                answers[item['item_id']] = item['correct_option']
            elif kind in ('match', 'choice_match'):
                answers[item['item_id']] = dict(item['answer'])
            elif kind == 'order':
                answers[item['item_id']] = list(item['answer'])
        return answers


class SnapshotPointsTest(ScoringFixture):
    def test_choice_block_splits_evenly(self):
        session = self._session(num_questions=10, operations=[], choice_points=80)
        _, snapshot = self._attempt(session)
        self.assertEqual(snapshot['max_points'], 80)
        self.assertEqual([item['points'] for item in snapshot['questions']], [8.0] * 10)
        self.assertEqual(snapshot['choice_points'], 80)
        self.assertEqual(snapshot['operation_points'], 0)

    def test_operation_block_scales_by_question_score(self):
        session = self._session(num_questions=0, operation_points=20)
        _, snapshot = self._attempt(session)
        by_kind = {item['kind']: item['points'] for item in snapshot['questions']}
        # 权重 4 : 3 : 2 : 1，合计 10 → 20 分按比例放大
        self.assertEqual(by_kind, {'match': 8.0, 'choice_match': 6.0, 'order': 4.0, 'single_choice': 2.0})
        self.assertEqual(snapshot['max_points'], 20)

    def test_mixed_paper_splits_three_ways(self):
        session = self._session(num_questions=10, choice_points=80, operation_points=20)
        _, snapshot = self._attempt(session)
        self.assertEqual(snapshot['choice_points'], 80)
        self.assertEqual(snapshot['operation_points'], 20)
        self.assertEqual(snapshot['max_points'], 100)

    def test_unset_points_keep_legacy_totals(self):
        session = self._session(num_questions=10, operations=[], operation_points=0, choice_points=0)
        _, snapshot = self._attempt(session)
        # 老口径：题库分值直接累加，选择题每题 2 分
        self.assertEqual(snapshot['choice_points'], 20)
        self.assertEqual(snapshot['max_points'], 20)

    def test_scenario_single_choice_counts_in_operation_block(self):
        session = self._session(num_questions=0, operations=[self.section_questions[3]], operation_points=20)
        _, snapshot = self._attempt(session)
        self.assertEqual(snapshot['choice_points'], 0)
        self.assertEqual(snapshot['operation_points'], 20)


class SettleScoreByPointsTest(ScoringFixture):
    def _settle(self, session, answers):
        attempt, snapshot = self._attempt(session)
        result = settle_score(attempt, snapshot['questions'], answers, valid_submission=True)
        return result, snapshot

    def test_all_correct_scores_full_points(self):
        session = self._session(num_questions=10, choice_points=80, operation_points=20)
        attempt, snapshot = self._attempt(session)
        result = settle_score(
            attempt, snapshot['questions'], self._full_answers(snapshot), valid_submission=True,
        )
        correct, score, raw_score, _, points, max_points = result
        self.assertEqual((score, points, max_points, correct), (100.0, 100.0, 100.0, 14))

    def test_choice_only_partial_lands_on_points(self):
        session = self._session(num_questions=10, operations=[], choice_points=80)
        attempt, snapshot = self._attempt(session)
        answers = self._full_answers(snapshot)
        # 前 3 题（打乱后的卷面顺序）答错
        for item in snapshot['questions'][:3]:
            answers[item['item_id']] = next(
                letter for letter in 'ABCD' if letter != item['correct_option']
            )
        _, score, _, _, points, max_points = settle_score(
            attempt, snapshot['questions'], answers, valid_submission=True,
        )
        self.assertEqual(points, 56.0)      # 7 × 8
        self.assertEqual(max_points, 80.0)
        self.assertEqual(score, 70.0)       # 百分制仍按比例

    def test_operation_item_gives_partial_credit_by_subitem(self):
        session = self._session(num_questions=0, operations=self.section_questions[:1], operation_points=20)
        attempt, snapshot = self._attempt(session)
        item = snapshot['questions'][0]
        self.assertEqual(item['kind'], 'match')
        left_ids = [row['id'] for row in item['left']]
        # 只连对第一对
        answer = {left_ids[0]: item['answer'][left_ids[0]]}
        _, score, _, _, points, _ = settle_score(
            attempt, snapshot['questions'], {item['item_id']: answer}, valid_submission=True,
        )
        self.assertEqual(points, 10.0)   # 20 分 × 1/2
        self.assertEqual(score, 50.0)

    def test_ordering_gives_credit_per_position(self):
        session = self._session(num_questions=0, operations=[self.section_questions[2]], operation_points=20)
        attempt, snapshot = self._attempt(session)
        item = snapshot['questions'][0]
        correct = list(item['answer'])
        # 第一、二位对，第三位错
        third = [step['id'] for step in item['steps'] if step['id'] != correct[2]][0]
        answer = [correct[0], correct[1], third]
        _, _, _, _, points, _ = settle_score(
            attempt, snapshot['questions'], {item['item_id']: answer}, valid_submission=True,
        )
        self.assertEqual(points, round(20 * 2 / 3, 2))

    def test_unset_points_still_behave_like_before(self):
        session = self._session(num_questions=10, operations=[])
        attempt, snapshot = self._attempt(session)
        answers = self._full_answers(snapshot)
        for item in snapshot['questions'][:5]:
            answers[item['item_id']] = next(
                letter for letter in 'ABCD' if letter != item['correct_option']
            )
        _, score, raw_score, _, points, max_points = settle_score(
            attempt, snapshot['questions'], answers, valid_submission=True,
        )
        self.assertEqual((score, raw_score, points, max_points), (50.0, 50.0, 10.0, 20.0))


class OperationGradingTest(TestCase):
    def test_choice_match_counts_each_blank(self):
        item = {
            'kind': 'choice_match',
            'answer': {'G1': 'B', 'G2': 'A', 'G3': 'C'},
        }
        self.assertEqual(grade_operation_item(item, {'G1': 'B', 'G2': 'X'}), (1, 3))
        self.assertAlmostEqual(answer_ratio(item, {'G1': 'B', 'G2': 'A', 'G3': 'C'}), 1.0)

    def test_order_rejects_wrong_length(self):
        item = {'kind': 'order', 'answer': ['S1', 'S2', 'S3']}
        self.assertEqual(grade_operation_item(item, ['S1', 'S2']), (0, 3))
        self.assertEqual(grade_operation_item(item, ['S2', 'S1', 'S3']), (1, 3))

    def test_single_choice_is_one_subitem(self):
        item = {'kind': 'single_choice', 'correct_option': 'C'}
        self.assertEqual(grade_operation_item(item, 'C'), (1, 1))
        self.assertEqual(grade_operation_item(item, 'A'), (0, 1))


class SessionPointsApiTest(ScoringFixture):
    def test_create_rejects_choice_points_without_choice_questions(self):
        self.client.force_authenticate(user=self.teacher)
        response = self.client.post('/api/admin/info/sessions/create/', {
            'title': '纯操作题', 'units': [], 'num_questions': 0,
            'operation_questions': [self.section_questions[0].pk],
            'choice_points': 50, 'operation_points': 20,
            'visible_grades': ['八年级'],
        }, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['choice_points'], 0)
        self.assertEqual(response.data['operation_points'], 20.0)
        self.assertEqual(response.data['paper_points'], 20.0)

    def test_paper_points_preview_uses_defaults(self):
        session = self._session(num_questions=5, operations=[], choice_points=0)
        self.assertEqual(
            paper_points_preview(session, choice_count=5, operation_questions=[]), 10.0,
        )
