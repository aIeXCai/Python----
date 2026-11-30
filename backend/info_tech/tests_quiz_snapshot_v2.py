"""M2：快照 v2（选择 + 操作统一编号、按人打乱、答案不下发）与组卷序列化。

运行：python manage.py test info_tech.tests_quiz_snapshot_v2
"""

import random

from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APITestCase

from info_tech.models import OperationQuestion, OperationScenario, Question, QuizSession, Unit
from info_tech.quiz_snapshot import (
    SnapshotBuildError,
    build_quiz_snapshot,
    student_snapshot_questions,
)
from users.models import CustomUser


class SnapshotV2TestCase(APITestCase):
    def setUp(self):
        self.teacher = CustomUser.objects.create_user(
            username='v2-teacher', password='test', role='teacher', managed_grade='八年级',
        )
        self.big = Unit.objects.create(
            grade='八年级', name='operation_review', display_name='操作题专项（结业复习）', order=90,
        )
        self.section = Unit.objects.create(
            grade='八年级', name='operation_iot', display_name='二、物联网', parent=self.big, order=2,
        )
        self.choice_unit = Unit.objects.create(
            grade='八年级', name='unit_1_1', display_name='1.1 变量的概念', parent=self.big,
        )
        self.choice_1 = Question.objects.create(
            unit=self.choice_unit, text='选择题一', option_a='甲', option_b='乙',
            option_c='丙', option_d='丁', answer='A', score=2, difficulty='easy',
        )
        self.choice_2 = Question.objects.create(
            unit=self.choice_unit, text='选择题二', option_a='甲', option_b='乙',
            option_c='丙', option_d='丁', answer='C', score=2, difficulty='medium',
        )
        self.match = OperationQuestion.objects.create(
            unit=self.section, kind='match', text='请连线', score=4,
            payload_json={'left': ['温度', '湿度'], 'right': ['传感器A', '传感器B']},
            answer_json={'right_for_left': [1, 0]},
        )
        self.choice_match = OperationQuestion.objects.create(
            unit=self.section, kind='choice_match', text='请填空', score=3,
            payload_json={'groups': [
                {'stem': '测温度用____', 'options': ['湿度计', '温度计', '气压计']},
                {'stem': '测湿度用____', 'options': ['湿度计', '温度计']},
            ]},
            answer_json={'correct': [1, 0]},
        )
        self.order = OperationQuestion.objects.create(
            unit=self.section, kind='order', text='请排序', score=2,
            payload_json={'steps': ['采集', '传输', '处理']},
            answer_json={'order': [0, 1, 2]},
        )

    def _session(self, *, num_questions=0, operations=()):
        session = QuizSession.objects.create(
            title='测试小测', created_by=self.teacher, num_questions=num_questions,
        )
        if num_questions:
            session.units.set([self.choice_unit])
        session.operation_questions.set([q.pk for q in operations])
        return session


class SnapshotV2StructureTest(SnapshotV2TestCase):
    def test_pure_operation_quiz_uses_continuous_positions(self):
        session = self._session(operations=[self.match, self.choice_match, self.order])
        snapshot = build_quiz_snapshot(session, rng=random.Random(7))

        self.assertEqual(snapshot['schema_version'], 2)
        self.assertEqual(snapshot['question_count'], 3)
        self.assertEqual([item['position'] for item in snapshot['questions']], [1, 2, 3])
        self.assertEqual(snapshot['max_points'], 4 + 3 + 2)
        self.assertTrue(all(item['kind'] != 'choice' for item in snapshot['questions']))

    def test_mixed_quiz_numbers_choices_first_then_operations(self):
        session = self._session(num_questions=2, operations=[self.match, self.order])
        snapshot = build_quiz_snapshot(session, rng=random.Random(3))

        kinds = [item['kind'] for item in snapshot['questions']]
        self.assertEqual(kinds[:2], ['choice', 'choice'])
        self.assertEqual(sorted(kinds[2:]), ['match', 'order'])
        self.assertEqual([item['position'] for item in snapshot['questions']], [1, 2, 3, 4])
        self.assertEqual(snapshot['max_points'], 2 + 2 + 4 + 2)

    def test_empty_quiz_is_rejected(self):
        session = self._session()
        with self.assertRaises(SnapshotBuildError):
            build_quiz_snapshot(session, rng=random.Random(1))

    def test_choice_question_carries_kind_and_score(self):
        """hex 换题复用 snapshot_question，缺 kind/score 会在 v2 判分时错位。"""
        session = self._session(num_questions=1)
        snapshot = build_quiz_snapshot(session, rng=random.Random(5))
        item = snapshot['questions'][0]
        self.assertEqual(item['kind'], 'choice')
        self.assertEqual(item['score'], 2)


class SnapshotV2AnswerMappingTest(SnapshotV2TestCase):
    def test_match_answer_points_at_shuffled_right_ids(self):
        session = self._session(operations=[self.match])
        snapshot = build_quiz_snapshot(session, rng=random.Random(11))
        item = snapshot['questions'][0]

        right_text = {row['id']: row['text'] for row in item['right']}
        left_text = {row['id']: row['text'] for row in item['left']}
        recovered = {left_text[lid]: right_text[rid] for lid, rid in item['answer'].items()}
        # 作者态：温度->传感器B（下标 1），湿度->传感器A（下标 0）
        self.assertEqual(recovered, {'温度': '传感器B', '湿度': '传感器A'})

    def test_choice_match_answer_points_at_shuffled_option_ids(self):
        session = self._session(operations=[self.choice_match])
        snapshot = build_quiz_snapshot(session, rng=random.Random(13))
        item = snapshot['questions'][0]

        recovered = {}
        for group in item['groups']:
            text = {option['id']: option['text'] for option in group['options']}
            recovered[group['id']] = text[item['answer'][group['id']]]
        self.assertEqual(recovered['G1'], '温度计')
        self.assertEqual(recovered['G2'], '湿度计')

    def test_order_answer_recovers_correct_sequence(self):
        session = self._session(operations=[self.order])
        snapshot = build_quiz_snapshot(session, rng=random.Random(17))
        item = snapshot['questions'][0]

        steps = {row['id']: row['text'] for row in item['steps']}
        self.assertEqual([steps[step_id] for step_id in item['answer']], ['采集', '传输', '处理'])
        self.assertEqual(len(item['steps']), 3)

    def test_two_students_get_different_arrangements(self):
        session = self._session(operations=[self.match, self.order])
        first = build_quiz_snapshot(session, rng=random.Random(2))
        second = build_quiz_snapshot(session, rng=random.Random(99))

        def signature(snapshot):
            return [
                (item['kind'], [row['text'] for row in item.get('right', item.get('steps', []))])
                for item in snapshot['questions']
            ]

        self.assertNotEqual(signature(first), signature(second))


class StudentSnapshotAllowListTest(SnapshotV2TestCase):
    def test_answers_and_explanations_never_reach_students(self):
        session = self._session(num_questions=1, operations=[self.match, self.choice_match, self.order])
        snapshot = build_quiz_snapshot(session, rng=random.Random(23))
        payload = student_snapshot_questions(snapshot)

        forbidden = {'answer', 'correct_option', 'explanation', 'source_question_id'}
        for item in payload:
            self.assertFalse(forbidden & set(item), item)
            if item['kind'] == 'choice':
                self.assertEqual(set(item['options']), {'A', 'B', 'C', 'D'})
            if item['kind'] == 'match':
                self.assertTrue(item['left'] and item['right'])

    def test_v1_snapshot_items_are_treated_as_choice(self):
        legacy = {
            'schema_version': 1,
            'question_count': 1,
            'questions': [{
                'item_id': 'abc', 'position': 1, 'text': '旧题',
                'options': {'A': '甲', 'B': '乙', 'C': '丙', 'D': '丁'},
                'correct_option': 'A', 'explanation': '解析',
            }],
        }
        payload = student_snapshot_questions(legacy)
        self.assertEqual(payload[0]['kind'], 'choice')
        self.assertEqual(payload[0]['score'], 2)
        self.assertNotIn('correct_option', payload[0])


@override_settings(MEDIA_ROOT='/tmp/info-v2-test-media')
class SessionComposeApiTest(SnapshotV2TestCase):
    def _create(self, **overrides):
        payload = {
            'title': '混合小测',
            'units': [self.choice_unit.pk],
            'num_questions': 2,
            'operation_questions': [self.match.pk, self.order.pk],
            'difficulty_ratio': {'easy': 1, 'medium': 1},
            'time_limit': 20,
            'visible_grades': ['八年级'],
        }
        payload.update(overrides)
        self.client.force_authenticate(user=self.teacher)
        return self.client.post(reverse('info-sessions-create'), payload, format='json')

    def test_create_with_operations_forces_hex_off(self):
        response = self._create(hex_enabled=True)
        self.assertEqual(response.status_code, 201, response.data)
        self.assertFalse(response.data['hex_enabled'])
        self.assertEqual(response.data['operation_question_count'], 2)
        self.assertEqual(response.data['total_question_count'], 4)

    def test_pure_operation_quiz_needs_no_units(self):
        response = self._create(num_questions=0, units=[], difficulty_ratio={})
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['num_questions'], 0)
        self.assertEqual(response.data['operation_questions'], sorted([self.match.pk, self.order.pk]))

    def test_zero_choice_and_zero_operation_is_rejected(self):
        response = self._create(num_questions=0, units=[], operation_questions=[])
        self.assertEqual(response.status_code, 400)
        self.assertIn('至少要选 1 道', str(response.data))

    def test_choice_only_quiz_keeps_hex_switch(self):
        response = self._create(operation_questions=[])
        self.assertEqual(response.status_code, 201, response.data)
        self.assertTrue(response.data['hex_enabled'])

    def test_hex_repeat_draw_defaults_to_off(self):
        response = self._create(operation_questions=[])
        self.assertEqual(response.status_code, 201, response.data)
        self.assertFalse(response.data['hex_repeat_draw'])

    def test_hex_repeat_draw_saved_and_survives_title_only_put(self):
        created = self._create(operation_questions=[], hex_repeat_draw=True)
        self.assertEqual(created.status_code, 201, created.data)
        self.assertTrue(created.data['hex_repeat_draw'])

        self.client.force_authenticate(user=self.teacher)
        response = self.client.put(
            reverse('info-sessions-update', args=[created.data['id']]),
            {
                'title': '只改标题',
                'units': [self.choice_unit.pk],
                'num_questions': 2,
                'difficulty_ratio': {'easy': 2},
                'visible_grades': ['八年级'],
            },
            format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)
        # 没在请求里提到这个开关，就该保留原值
        self.assertTrue(response.data['hex_repeat_draw'])

    def test_put_without_operation_questions_keeps_them(self):
        created = self._create()
        self.client.force_authenticate(user=self.teacher)
        response = self.client.put(
            reverse('info-sessions-update', args=[created.data['id']]),
            {
                'title': '只改标题',
                'units': [self.choice_unit.pk],
                'num_questions': 2,
                'difficulty_ratio': {'easy': 2},
                'visible_grades': ['八年级'],
            },
            format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['operation_question_count'], 2)
        # 场次里还有操作题，海克斯必须仍然是关的
        self.assertFalse(response.data['hex_enabled'])

    def test_operation_quiz_can_open_after_m3(self):
        """M3 起学生端能答操作题，含操作题的场次可以正常开放。"""
        created = self._create()
        self.client.force_authenticate(user=self.teacher)
        response = self.client.patch(
            reverse('info-sessions-status', args=[created.data['id']]),
            {'status': 'open'}, format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['status'], 'open')


class ScenarioSnapshotTest(SnapshotV2TestCase):
    """场景包在快照里必须成组出现，单选小题可直接判分。"""

    def setUp(self):
        super().setUp()
        self.scenario = OperationScenario.objects.create(
            unit=self.section, name='智慧校园', intro='某校要建设智慧校园，请围绕下列任务作答。', order=1,
        )
        self.single = OperationQuestion.objects.create(
            unit=self.section, scenario=self.scenario, kind='single_choice',
            text='采集教室温湿度最适合用哪种设备？', score=2,
            payload_json={'options': ['摄像头', '温湿度传感器', '路由器', '投影仪']},
            answer_json={'correct': 1},
        )
        OperationQuestion.objects.filter(pk__in=[
            self.match.pk, self.choice_match.pk, self.order.pk,
        ]).update(scenario=self.scenario)

    def test_scenario_group_stays_together(self):
        session = self._session(
            operations=[self.single, self.match, self.choice_match, self.order],
        )
        snapshot = build_quiz_snapshot(session, rng=random.Random(11))
        items = snapshot['questions']

        self.assertEqual([item['position'] for item in items], [1, 2, 3, 4])
        self.assertTrue(all(item.get('scenario') for item in items))
        self.assertEqual(items[0]['scenario']['intro'], '某校要建设智慧校园，请围绕下列任务作答。')
        self.assertTrue(all(item['scenario']['intro'] == '' for item in items[1:]))
        self.assertEqual([item['scenario']['index'] for item in items], [1, 2, 3, 4])
        self.assertTrue(all(item['scenario']['question_count'] == 4 for item in items))

    def test_single_choice_answer_maps_back_to_text(self):
        session = self._session(operations=[self.single])
        snapshot = build_quiz_snapshot(session, rng=random.Random(5))
        item = snapshot['questions'][0]
        self.assertEqual(item['kind'], 'single_choice')
        self.assertEqual(item['options'][item['correct_option']], '温湿度传感器')

        student_item = student_snapshot_questions(snapshot)[0]
        self.assertNotIn('correct_option', student_item)
        self.assertIn('温湿度传感器', student_item['options'].values())

    def test_partial_scenario_selection_renumbers_group(self):
        session = self._session(operations=[self.single, self.order])
        snapshot = build_quiz_snapshot(session, rng=random.Random(3))
        items = snapshot['questions']
        self.assertTrue(all(item['scenario']['question_count'] == 2 for item in items))
        self.assertEqual([item['scenario']['index'] for item in items], [1, 2])

    def test_two_scenarios_do_not_interleave(self):
        second = OperationScenario.objects.create(
            unit=self.section, name='智慧农业', intro='温室大棚场景。', order=2,
        )
        extra_match = OperationQuestion.objects.create(
            unit=self.section, scenario=second, kind='match', text='再连线', score=4,
            payload_json={'left': ['土壤', '空气'], 'right': ['湿度', '温度']},
            answer_json={'right_for_left': [0, 1]},
        )
        extra_order = OperationQuestion.objects.create(
            unit=self.section, scenario=second, kind='order', text='再排序', score=2,
            payload_json={'steps': ['采集', '上传', '分析']},
            answer_json={'order': [0, 1, 2]},
        )
        session = self._session(operations=[
            self.single, self.match, self.order, extra_match, extra_order,
        ])
        snapshot = build_quiz_snapshot(session, rng=random.Random(9))

        grouped = {}
        for item in snapshot['questions']:
            grouped.setdefault(item['scenario']['id'], []).append(item['position'])
        for positions in grouped.values():
            self.assertEqual(positions, list(range(positions[0], positions[0] + len(positions))))
