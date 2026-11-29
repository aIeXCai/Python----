"""M5 验收：PRD 第 7 节的可执行版本。

对应 `docs/prd/quiz-snapshot-v2.md` 第 7 节：
1. v1 老场次重新打开成绩页，`score` 与改动前一致（不因新增卷面分逻辑被重算）。
2. 学生端交卷前拿不到 `explanation`，交卷后才给（且只给答错的题）。
3. 混合卷按分块给分，部分正确按小项折算，`score` 与 `points / max_points` 互相自洽。

第 4、5 条（接口字段白名单、同场景小题同屏）已由
`tests_quiz_snapshot_v2.StudentSnapshotAllowListTest`、`tests_result_review`
和前端 `operation/answers.test.js` 覆盖，这里不重复。
"""

from decimal import Decimal

from rest_framework.test import APITestCase

from .models import QuizSession, QuizSubmission
from .tests_operation_answers import OperationAnswerFixture, auth


class LegacyResultPageTest(OperationAnswerFixture, APITestCase):
    """验收 1：老作答没有快照，成绩页只能靠 `score`，不能被卷面分逻辑带偏。"""

    def test_legacy_attempt_keeps_score_and_marks_analysis_unavailable(self):
        attempt = QuizSubmission.objects.create(
            user=self.student, session=self.session,
            grade='八年级', class_num_snapshot='1', student_number_snapshot='01',
            status=QuizSubmission.STATUS_SUBMITTED, attempt_no=1,
            snapshot_version=0, snapshot_json=None,
            score=85.0, correct_count=8, total_count=10,
            answers_json='{}', current_marker=True,
        )
        response = self.client.get(
            f'/api/info/quizzes/{self.session.pk}/result/', **auth(self.student),
        )
        self.assertEqual(response.status_code, 200, response.data)
        data = response.data
        self.assertEqual(data['score'], 85.0)
        self.assertTrue(data['legacy_record'])
        # 老作答没有快照，逐题解析无从谈起；分数必须原样返回
        self.assertEqual(data['question_results'], [])
        self.assertNotIn('question_reviews', data)
        attempt.refresh_from_db()
        self.assertEqual(attempt.score, 85.0)


class ExplanationGatingTest(OperationAnswerFixture, APITestCase):
    """验收 2：解析不能提前下发。"""

    def setUp(self):
        super().setUp()
        # 给题库补上解析，验证它不会跟着试卷一起发给学生
        for index, question in enumerate(self.questions, start=1):
            question.explanation = f'讲解 {index}'
            question.save(update_fields=['explanation'])
        self._open()

    def test_attempt_payload_has_no_explanation_and_no_answer(self):
        response = self._start()
        self.assertEqual(response.status_code, 201, response.data)
        for item in response.data['questions']:
            self.assertNotIn('explanation', item)
            self.assertNotIn('answer', item)
            self.assertNotIn('correct_option', item)

    def test_result_payload_explains_only_wrong_items(self):
        start = self._start()
        attempt_id = start.json()['attempt_id']
        # 答案只在服务端快照里，学生端那份是打乱后的可作答结构
        snapshot = self._attempt().snapshot_json
        answers = self._correct_answers(snapshot)
        # 故意把连线题的前两个左项对调，合法但必错
        match_item = next(item for item in snapshot['questions'] if item['kind'] == 'match')
        left_ids = [row['id'] for row in match_item['left']]
        correct = dict(match_item['answer'])
        swapped = dict(correct)
        first, second = left_ids[0], left_ids[1]
        swapped[first], swapped[second] = correct[second], correct[first]
        answers[match_item['item_id']] = swapped

        submit = self.client.post(
            f'/api/info/quizzes/{self.session.pk}/attempt/submit/',
            {'attempt_id': attempt_id, 'revision': 0, 'answers': answers},
            format='json', **auth(self.student),
        )
        self.assertEqual(submit.status_code, 200, submit.data)
        # 逐题解析挂在成绩接口上，提交接口只回分数
        result = self.client.get(
            f'/api/info/quizzes/{self.session.pk}/result/', **auth(self.student),
        )
        self.assertEqual(result.status_code, 200, result.data)
        reviews = result.data['question_reviews']
        wrong = [row for row in reviews if not row['is_correct']]
        right = [row for row in reviews if row['is_correct']]
        self.assertEqual(len(wrong), 1)
        self.assertEqual(wrong[0]['kind'], 'match')
        self.assertTrue(wrong[0]['explanation'])
        # 全对的题不给解析，学生复习只看错题
        self.assertTrue(all(not row['explanation'] for row in right))
        self.assertTrue(all(row['explanation_hidden'] for row in right))


class MixedPaperScoreTest(OperationAnswerFixture, APITestCase):
    """验收 3：混合卷部分得分，百分制与卷面分自洽。"""

    def setUp(self):
        super().setUp()
        self._open()

    def _submit(self, answers):
        start = self._start()
        payload = start.json()
        # 学生端快照不含答案，正确答案只有服务端快照里才有
        server_snapshot = self._attempt().snapshot_json
        submit = self.client.post(
            f'/api/info/quizzes/{self.session.pk}/attempt/submit/',
            {'attempt_id': payload['attempt_id'], 'revision': 0, 'answers': answers(server_snapshot)},
            format='json', **auth(self.student),
        )
        self.assertEqual(submit.status_code, 200, submit.data)
        result = self.client.get(
            f'/api/info/quizzes/{self.session.pk}/result/', **auth(self.student),
        )
        self.assertEqual(result.status_code, 200, result.data)
        return result.data

    def test_all_correct_is_full_volume_points(self):
        data = self._submit(lambda payload: self._correct_answers(payload))
        self.assertEqual(round(data['points'], 2), 20.0)
        self.assertEqual(round(data['max_points'], 2), 20.0)
        self.assertEqual(round(data['score'], 1), 100.0)

    def test_wrong_single_choice_costs_its_own_points(self):
        def answers(payload):
            result = self._correct_answers(payload)
            item = next(i for i in payload['questions'] if i['kind'] == 'single_choice')
            wrong = next(oid for oid in item['options'] if oid != item['correct_option'])
            result[item['item_id']] = wrong
            return result

        data = self._submit(answers)
        # 错掉的那道单选扣掉它自己的卷面分，其余不受影响
        single = next(row for row in data['question_reviews'] if row['kind'] == 'single_choice')
        self.assertFalse(single['is_correct'])
        self.assertEqual(round(data['points'], 2), round(20.0 - single['points'], 2))
        self.assertEqual(round(data['points'] / data['max_points'] * 100, 1), round(data['score'], 1))
