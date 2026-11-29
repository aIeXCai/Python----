"""M3：学生端操作题作答（作答 / 保存 / 判分）接口测试。

覆盖三件事：
1. 含操作题的小测能正常开放（旧闸门 operation_quiz_not_ready 已移除）。
2. 学生端拿到的是「可作答结构」，不含 answer / correct_option / explanation。
3. 答案结构不合法时报出题号；合法答案能落库并按卷面分结算。
"""

from decimal import Decimal

from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from users.models import CustomUser

from .models import OperationQuestion, OperationScenario, QuizSession, QuizSubmission, Unit


def auth(user):
    return {'HTTP_AUTHORIZATION': f'Token {Token.objects.get_or_create(user=user)[0].key}'}


class OperationAnswerFixture(APITestCase):
    def setUp(self):
        self.teacher = CustomUser.objects.create_user(
            username='m3-teacher', password='test', role='teacher', managed_grade='八年级',
        )
        self.student = CustomUser.objects.create_user(
            username='m3-student', password='test', role='student',
            grade='八年级', class_num='1', student_number='01', display_name='学生',
        )
        self.big = Unit.objects.create(
            grade='八年级', name='operation_review', display_name='操作题专项（结业复习）', order=90,
        )
        self.section = Unit.objects.create(
            grade='八年级', name='operation_cross', display_name='四、跨学科综合',
            parent=self.big, order=4,
        )
        self.scenario = OperationScenario.objects.create(
            unit=self.section, name='智慧校园', intro='学校要做一次智慧校园改造。', order=1,
        )
        self.questions = [
            OperationQuestion.objects.create(
                unit=self.section, scenario=self.scenario, kind='single_choice',
                text='采集教室温湿度用哪种设备？', score=2,
                payload_json={'options': ['摄像头', '温湿度传感器', '路由器']},
                answer_json={'correct': 1},
            ),
            OperationQuestion.objects.create(
                unit=self.section, scenario=self.scenario, kind='match',
                text='把子系统与功能连线。', score=4,
                payload_json={'left': ['门禁', '照明'], 'right': ['身份识别', '智能调光']},
                answer_json={'right_for_left': [0, 1]},
            ),
            OperationQuestion.objects.create(
                unit=self.section, scenario=self.scenario, kind='choice_match',
                text='为数据选择存储位置。', score=3,
                payload_json={'groups': [
                    {'stem': '人脸特征', 'options': ['本地', '云端']},
                    {'stem': '实时温湿度', 'options': ['本地', '云端']},
                ]},
                answer_json={'correct': [0, 1]},
            ),
            OperationQuestion.objects.create(
                unit=self.section, scenario=self.scenario, kind='order',
                text='按刷卡进校流程排序。', score=2,
                payload_json={'steps': ['刷卡', '上传', '校验', '放行']},
                answer_json={'order': [0, 1, 2, 3]},
            ),
        ]
        self.session = QuizSession.objects.create(
            title='M3 操作题场次', created_by=self.teacher, num_questions=0,
            operation_points=Decimal('20'),
            visible_grades=['八年级'], status=QuizSession.STATUS_DRAFT,
        )
        self.session.operation_questions.set([q.pk for q in self.questions])

    def _open(self):
        return self.client.patch(
            f'/api/admin/info/sessions/{self.session.pk}/status/',
            {'status': 'open'}, format='json', **auth(self.teacher),
        )

    def _start(self):
        return self.client.post(
            f'/api/info/quizzes/{self.session.pk}/attempt/', {}, format='json',
            **auth(self.student),
        )

    def _attempt(self):
        return QuizSubmission.objects.get(user=self.student, session=self.session, current_marker=True)

    @staticmethod
    def _correct_answers(snapshot):
        answers = {}
        for item in snapshot['questions']:
            kind = item['kind']
            if kind in ('choice', 'single_choice'):
                answers[item['item_id']] = item['correct_option']
            elif kind in ('match', 'choice_match'):
                answers[item['item_id']] = dict(item['answer'])
            elif kind == 'order':
                answers[item['item_id']] = list(item['answer'])
        return answers


class OpenOperationSessionTest(OperationAnswerFixture):
    def test_session_with_operation_questions_can_open(self):
        response = self._open()
        self.assertEqual(response.status_code, 200, response.data)
        self.session.refresh_from_db()
        self.assertEqual(self.session.status, QuizSession.STATUS_OPEN)


class StudentOperationPayloadTest(OperationAnswerFixture):
    def setUp(self):
        super().setUp()
        self._open()
        self.started = self._start()

    def test_list_shows_operation_question_count(self):
        listed = self.client.get('/api/info/quizzes/', **auth(self.student))
        self.assertEqual(listed.status_code, 200)
        row = next(item for item in listed.data if item['id'] == self.session.pk)
        # 纯操作题小测的 num_questions 是 0，列表要显示 4 题
        self.assertEqual(row['num_questions'], 4)

    def test_payload_has_answerable_structure(self):
        self.assertEqual(self.started.status_code, 201, self.started.data)
        items = self.started.data['questions']
        self.assertEqual(len(items), 4)
        by_kind = {item['kind']: item for item in items}
        self.assertEqual(set(by_kind), {'single_choice', 'match', 'choice_match', 'order'})
        self.assertIn('B', by_kind['single_choice']['options'])
        self.assertEqual(len(by_kind['match']['left']), 2)
        self.assertEqual(len(by_kind['match']['right']), 2)
        self.assertEqual(len(by_kind['choice_match']['groups']), 2)
        self.assertEqual(len(by_kind['order']['steps']), 4)

    def test_no_answer_leak(self):
        for item in self.started.data['questions']:
            self.assertNotIn('answer', item)
            self.assertNotIn('correct_option', item)
            self.assertNotIn('explanation', item)

    def test_scenario_intro_only_on_first_item(self):
        items = self.started.data['questions']
        intros = [item.get('scenario', {}).get('intro') for item in items]
        self.assertEqual(intros[0], '学校要做一次智慧校园改造。')
        self.assertEqual(intros[1:], ['', '', ''])
        self.assertEqual([item['scenario']['index'] for item in items], [1, 2, 3, 4])


class SaveOperationAnswersTest(OperationAnswerFixture):
    def setUp(self):
        super().setUp()
        self._open()
        self.started = self._start()
        self.attempt = self._attempt()

    def _save(self, answers):
        return self.client.put(
            f'/api/info/quizzes/{self.session.pk}/attempt/answers/',
            {'attempt_id': self.attempt.pk, 'revision': 0, 'answers': answers},
            format='json', **auth(self.student),
        )

    def test_valid_answers_are_saved(self):
        answers = self._correct_answers(self.attempt.snapshot_json)
        response = self._save(answers)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['saved_answers'], answers)

    def test_match_with_unknown_right_id_is_rejected(self):
        items = {item['kind']: item for item in self.attempt.snapshot_json['questions']}
        match = items['match']
        response = self._save({match['item_id']: {match['left'][0]['id']: 'R99'}})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data['code'], 'invalid_answers')
        self.assertEqual(response.data['position'], match['position'])

    def test_match_with_duplicate_right_is_rejected(self):
        match = next(i for i in self.attempt.snapshot_json['questions'] if i['kind'] == 'match')
        left = [row['id'] for row in match['left']]
        right = match['right'][0]['id']
        response = self._save({match['item_id']: {left[0]: right, left[1]: right}})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data['code'], 'invalid_answers')

    def test_order_with_unknown_step_is_rejected(self):
        order = next(i for i in self.attempt.snapshot_json['questions'] if i['kind'] == 'order')
        response = self._save({order['item_id']: ['S1', 'S2', 'S3', 'S99']})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data['position'], order['position'])

    def test_empty_answer_counts_as_unanswered(self):
        order = next(i for i in self.attempt.snapshot_json['questions'] if i['kind'] == 'order')
        response = self._save({order['item_id']: []})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(order['item_id'], response.data['saved_answers'])


class SubmitOperationPaperTest(OperationAnswerFixture):
    def setUp(self):
        super().setUp()
        self._open()
        self._start()
        self.attempt = self._attempt()

    def _submit(self, answers):
        return self.client.post(
            f'/api/info/quizzes/{self.session.pk}/attempt/submit/',
            {'attempt_id': self.attempt.pk, 'revision': 0, 'answers': answers},
            format='json', **auth(self.student),
        )

    def test_full_correct_answer_scores_full_points(self):
        response = self._submit(self._correct_answers(self.attempt.snapshot_json))
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['points'], 20.0)
        self.assertEqual(response.data['max_points'], 20.0)
        self.assertEqual(response.data['score'], 100.0)
        self.assertEqual(response.data['correct_count'], 4)

    def test_partial_credit_on_match(self):
        snapshot = self.attempt.snapshot_json
        match = next(i for i in snapshot['questions'] if i['kind'] == 'match')
        answers = self._correct_answers(snapshot)
        # 连线卷面分 = 20 × 4/11 = 7.3 分，连对一半 → 扣 3.65 分
        left = [row['id'] for row in match['left']]
        answers[match['item_id']] = {left[0]: match['answer'][left[0]]}
        response = self._submit(answers)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['points'], 16.35)
        self.assertEqual(response.data['max_points'], 20.0)
        self.assertEqual(response.data['correct_count'], 3)
