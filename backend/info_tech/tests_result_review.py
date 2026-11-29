"""M4：交卷后的逐题解析（成绩页 question_reviews）。"""

from rest_framework.test import APITestCase

from .tests_operation_answers import OperationAnswerFixture, auth


class QuestionReviewsTest(OperationAnswerFixture, APITestCase):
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
        result = self.client.get(
            f'/api/info/quizzes/{self.session.pk}/result/', **auth(self.student),
        )
        self.assertEqual(result.status_code, 200, result.data)
        return result.data

    def test_every_question_has_review_even_when_correct(self):
        data = self._submit(self._correct_answers(self.attempt.snapshot_json))
        reviews = data['question_reviews']
        self.assertEqual(len(reviews), 4)
        self.assertEqual([row['position'] for row in reviews], [1, 2, 3, 4])
        self.assertTrue(all(row['is_correct'] for row in reviews))
        self.assertEqual(round(sum(row['earned'] for row in reviews), 2), 20.0)
        # 做对的题也要能看到小项对照
        self.assertTrue(all(row['rows'] for row in reviews))
        # 全对的题不再重复给解析（前端据此不显示解析块）
        self.assertTrue(all(row['explanation_hidden'] for row in reviews))
        self.assertTrue(all(row['explanation'] == '' for row in reviews))

    def test_choice_rows_mark_picked_and_correct(self):
        snapshot = self.attempt.snapshot_json
        single = next(i for i in snapshot['questions'] if i['kind'] == 'single_choice')
        answers = self._correct_answers(snapshot)
        answers[single['item_id']] = 'A' if single['correct_option'] != 'A' else 'B'
        reviews = {row['kind']: row for row in self._submit(answers)['question_reviews']}
        review = reviews['single_choice']
        self.assertFalse(review['is_correct'])
        self.assertEqual(review['earned'], 0.0)
        picked = [row for row in review['rows'] if row['your']]
        correct = [row for row in review['rows'] if row['correct']]
        self.assertEqual(len(picked), 1)
        self.assertEqual(len(correct), 1)
        self.assertNotEqual(picked[0]['your'], correct[0]['correct'])
        # 没选中的干扰项既不该标对，也不该算"选错"
        neutral = [row for row in review['rows'] if not row['ok'] and not row['picked']]
        self.assertEqual(len(neutral), 1)
        self.assertEqual(neutral[0]['your'], '')

    def test_match_partial_shows_which_pair_is_wrong(self):
        snapshot = self.attempt.snapshot_json
        match = next(i for i in snapshot['questions'] if i['kind'] == 'match')
        answers = self._correct_answers(snapshot)
        left = [row['id'] for row in match['left']]
        # 只连对第一对
        answers[match['item_id']] = {left[0]: match['answer'][left[0]]}
        reviews = {row['kind']: row for row in self._submit(answers)['question_reviews']}
        review = reviews['match']
        self.assertEqual(review['ratio'], 0.5)
        oks = [row['ok'] for row in review['rows']]
        self.assertEqual(oks, [True, False])
        self.assertEqual(review['rows'][1]['your'], '未作答')
        self.assertTrue(review['rows'][1]['correct'])

    def test_order_rows_compare_position_by_position(self):
        snapshot = self.attempt.snapshot_json
        order = next(i for i in snapshot['questions'] if i['kind'] == 'order')
        answers = self._correct_answers(snapshot)
        # 只把中间两步对调，前后两步仍应判对
        swapped = list(order['answer'])
        swapped[1], swapped[2] = swapped[2], swapped[1]
        answers[order['item_id']] = swapped
        reviews = {row['kind']: row for row in self._submit(answers)['question_reviews']}
        review = reviews['order']
        self.assertFalse(review['is_correct'])
        self.assertEqual([row['ok'] for row in review['rows']],
                         [True, False, False, True])
        self.assertEqual(review['rows'][0]['correct'], '刷卡')

    def test_explanation_falls_back_to_live_question(self):
        # 快照里解析为空时，题库补写的解析应该能在老记录上看到（答错的题才展示解析）
        snapshot = self.attempt.snapshot_json
        for item in snapshot['questions']:
            item['explanation'] = ''
        self.attempt.snapshot_json = snapshot
        self.attempt.save(update_fields=['snapshot_json'])
        question = self.questions[1]
        question.explanation = '门禁管身份、照明管亮度。'
        question.save(update_fields=['explanation'])

        match = next(i for i in snapshot['questions'] if i['kind'] == 'match')
        answers = self._correct_answers(snapshot)
        # 故意只连一对，让这道连线题变成"部分正确"
        answers[match['item_id']] = {match['left'][0]['id']: match['answer'][match['left'][0]['id']]}

        data = self._submit(answers)
        review = next(row for row in data['question_reviews'] if row['kind'] == 'match')
        self.assertFalse(review['explanation_hidden'])
        self.assertEqual(review['explanation'], '门禁管身份、照明管亮度。')
