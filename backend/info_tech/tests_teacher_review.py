"""M4 教师端：某次作答的逐题解析 + 场次统计里的操作题正确率。

学生端能看解析，老师也要能对着同一份快照看到同样的对照；场次统计过去只认
`correct_option`，操作题会一律算成 0% 正确率，这里一并锁住。
"""

from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from users.models import CustomUser

from .models import QuizSubmission
from .tests_operation_answers import OperationAnswerFixture, auth


class TeacherReviewFixture(OperationAnswerFixture):
    def setUp(self):
        super().setUp()
        self._open()
        self._start()
        self.attempt = self._attempt()

    def _submit(self, answers):
        response = self.client.post(
            f'/api/info/quizzes/{self.session.pk}/attempt/submit/',
            {'attempt_id': self.attempt.pk, 'revision': 0, 'answers': answers},
            format='json', **auth(self.student),
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.attempt.refresh_from_db()
        return response.data

    def _review(self, attempt_id=None, user=None):
        return self.client.get(
            f'/api/admin/info/submissions/{attempt_id or self.attempt.pk}/review/',
            **auth(user or self.teacher),
        )

    def _stats(self):
        return self.client.get(
            f'/api/admin/info/stats/sessions/{self.session.pk}/', **auth(self.teacher),
        )


class SubmissionReviewApiTest(TeacherReviewFixture, APITestCase):
    def test_teacher_sees_same_reviews_as_student(self):
        # fixture 的题不带解析，这里补上，用来验证教师端没有把全对题的解析省掉
        snapshot = dict(self.attempt.snapshot_json)
        snapshot['questions'] = [
            dict(item, explanation=f"讲解：{item['position']}")
            for item in snapshot['questions']
        ]
        self.attempt.snapshot_json = snapshot
        self.attempt.save(update_fields=['snapshot_json'])

        self._submit(self._correct_answers(snapshot))
        response = self._review()
        self.assertEqual(response.status_code, 200, response.data)
        data = response.data
        self.assertEqual(data['student']['display_name'], '学生')
        self.assertEqual(data['session_title'], self.session.title)
        self.assertEqual(round(data['points'], 2), 20.0)
        self.assertEqual(len(data['question_reviews']), 4)
        self.assertTrue(all(row['rows'] for row in data['question_reviews']))
        self.assertEqual(
            [row['position'] for row in data['question_reviews']], [1, 2, 3, 4],
        )
        # 学生端全对题不给解析，教师端要留全，讲评时能直接投影
        self.assertTrue(all(row['is_correct'] for row in data['question_reviews']))
        self.assertTrue(all(
            not row['explanation_hidden'] for row in data['question_reviews']
        ))
        for row in data['question_reviews']:
            self.assertEqual(row['explanation'], f"讲解：{row['position']}")

    def test_partial_operation_question_shows_item_level_detail(self):
        snapshot = self.attempt.snapshot_json
        match = next(i for i in snapshot['questions'] if i['kind'] == 'match')
        answers = self._correct_answers(snapshot)
        left = [row['id'] for row in match['left']]
        answers[match['item_id']] = {left[0]: match['answer'][left[0]]}
        self._submit(answers)

        data = self._review().data
        review = next(row for row in data['question_reviews'] if row['kind'] == 'match')
        self.assertEqual(review['ratio'], 0.5)
        self.assertEqual([row['ok'] for row in review['rows']], [True, False])

    def test_other_grade_teacher_cannot_read(self):
        """跨年级的老师既看不到场次，也打不开答卷。"""
        other = CustomUser.objects.create_user(
            username='m4-other-teacher', password='test', role='teacher', managed_grade='七年级',
        )
        self._submit(self._correct_answers(self.attempt.snapshot_json))
        response = self._review(user=other)
        self.assertEqual(response.status_code, 404)

    def test_student_cannot_use_teacher_endpoint(self):
        response = self._review(user=self.student)
        self.assertEqual(response.status_code, 403)

    def test_legacy_attempt_returns_409(self):
        self._submit(self._correct_answers(self.attempt.snapshot_json))
        QuizSubmission.objects.filter(pk=self.attempt.pk).update(snapshot_version=0)
        response = self._review()
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data['code'], 'legacy_attempt')


class SessionStatsOperationTest(TeacherReviewFixture, APITestCase):
    def test_operation_questions_report_real_correct_rate(self):
        self._submit(self._correct_answers(self.attempt.snapshot_json))
        data = self._stats().data
        self.assertEqual(data['total_submissions'], 1)
        self.assertEqual(round(data['avg_points'], 2), 20.0)
        self.assertEqual(data['max_points'], 20.0)

        by_kind = {row['kind']: row for row in data['question_stats']}
        self.assertEqual(set(by_kind), {'single_choice', 'match', 'choice_match', 'order'})
        for row in by_kind.values():
            self.assertEqual(row['correct_rate'], 100.0, row)
            self.assertEqual(row['avg_ratio'], 1.0, row)
            self.assertEqual(row['avg_earned'], row['points'], row)
        # 题号顺序与快照一致
        self.assertEqual(
            [row['position'] for row in data['question_stats']], [1, 2, 3, 4],
        )

    def test_partial_credit_lowers_rate_but_keeps_earned_points(self):
        snapshot = self.attempt.snapshot_json
        order = next(i for i in snapshot['questions'] if i['kind'] == 'order')
        answers = self._correct_answers(snapshot)
        points = float(order['points'])
        # 只对调中间两位 → 4 位里对 2 位
        swapped = list(order['answer'])
        swapped[1], swapped[2] = swapped[2], swapped[1]
        answers[order['item_id']] = swapped
        self._submit(answers)

        data = self._stats().data
        row = next(r for r in data['question_stats'] if r['kind'] == 'order')
        self.assertEqual(row['correct_rate'], 0.0)   # 没有全对
        self.assertEqual(row['avg_ratio'], 0.5)      # 但拿了一半分
        self.assertEqual(row['avg_earned'], round(points * 0.5, 2))

    def test_submissions_matrix_exposes_attempt_ids(self):
        self._submit(self._correct_answers(self.attempt.snapshot_json))
        response = self.client.get('/api/admin/info/stats/submissions/', **auth(self.teacher))
        self.assertEqual(response.status_code, 200, response.data)
        student = response.data['students'][0]
        self.assertEqual(len(student['attempt_ids']), len(response.data['sessions']))
        self.assertEqual(student['attempt_ids'][0], self.attempt.pk)
        # 卷面分与满分也要带上，教师端成绩表才能同时显示「百分制 + 卷面」
        self.assertEqual(student['points'][0], 20.0)
        self.assertEqual(student['max_points'][0], 20.0)
