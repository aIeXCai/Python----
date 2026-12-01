"""教师端答题分析（信息科技）接口测试。

重点锁定：目录列全量候选题、筛选只影响样本、首答/最高分选卷、缺快照计数、
操作题部分得分不算全对、旧场次重建、同编号不同题型不合并和权限收紧。
"""

import json
import random
from urllib.parse import urlencode

from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

from .answer_analysis import resolve_catalog, sync_analysis_catalog
from .models import (
    OperationQuestion, OperationScenario, Question, QuizSession, QuizSubmission, Unit,
)
from .operation_grading import answer_ratio
from .quiz_snapshot import build_quiz_snapshot
from .tests_operation_answers import OperationAnswerFixture, auth

AUTO = object()
SESSIONS_URL = '/api/admin/info/answer-analysis/sessions/'


class AnswerAnalysisFixture(APITestCase):
    def setUp(self):
        User = get_user_model()
        self.teacher = User.objects.create_user(
            username='aa-teacher', password='test', role='teacher', managed_grade='八年级',
        )
        self.admin = User.objects.create_user(
            username='aa-admin', password='test', role='teacher',
            is_superuser=True, is_staff=True,
        )
        self.student1 = User.objects.create_user(
            username='aa-s1', password='test', role='student', grade='八年级',
            class_num='1', student_number='01', display_name='甲学生',
        )
        self.student2 = User.objects.create_user(
            username='aa-s2', password='test', role='student', grade='八年级',
            class_num='2', student_number='02', display_name='乙学生',
        )
        self.student3 = User.objects.create_user(
            username='aa-s3', password='test', role='student', grade='八年级',
            class_num='1', student_number='03', display_name='丙学生',
        )
        self.big = Unit.objects.create(
            grade='八年级', name='aa-unit-1', display_name='第一单元', order=1,
        )
        self.section1 = Unit.objects.create(
            grade='八年级', parent=self.big, name='aa-1-1', display_name='1.1 变量', order=1,
        )
        self.section2 = Unit.objects.create(
            grade='八年级', parent=self.big, name='aa-1-2', display_name='1.2 网络', order=2,
        )
        self.questions = [
            Question.objects.create(
                unit=self.section1 if index <= 10 else self.section2,
                difficulty=('easy', 'medium', 'hard')[index % 3],
                text=f'这是第 {index} 题的题干，用于答题分析摘要。',
                score=2, answer='A', explanation='解析', category=f'知识点{index}',
                option_a='甲', option_b='乙', option_c='丙', option_d='丁',
            )
            for index in range(1, 19)
        ]
        self.session = QuizSession.objects.create(
            title='18 题小测', created_by=self.teacher, num_questions=10,
            difficulty_ratio={'easy': 10}, visible_grades=['八年级'],
            status=QuizSession.STATUS_DRAFT,
        )
        self.session.units.set([self.section1, self.section2])

    # ── helpers ──────────────────────────────────────────────────────────────

    def _open(self):
        response = self.client.patch(
            f'/api/admin/info/sessions/{self.session.pk}/status/',
            {'status': 'open'}, format='json', **auth(self.teacher),
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.session.refresh_from_db()

    def _snapshot(self, seed=1):
        return build_quiz_snapshot(self.session, rng=random.Random(seed))

    @staticmethod
    def _answers(snapshot, correct=True):
        answers = {}
        for item in (snapshot or {}).get('questions', []):
            if item.get('kind') == 'choice':
                correct_answer = item['correct_option']
                answers[item['item_id']] = (
                    correct_answer if correct
                    else ('B' if correct_answer != 'B' else 'A')
                )
            elif item.get('kind') in ('match', 'choice_match'):
                answers[item['item_id']] = (
                    dict(item['answer']) if correct else {}
                )
            elif item.get('kind') == 'order':
                answers[item['item_id']] = (
                    list(item['answer']) if correct else []
                )
        return answers

    def _attempt(self, user, *, snapshot=AUTO, attempt_no=1, score=100,
                 correct=True, grade='八年级', class_num='1',
                 status=QuizSubmission.STATUS_SUBMITTED, session=None):
        if snapshot is AUTO:
            snapshot = self._snapshot(attempt_no)
        return QuizSubmission.objects.create(
            user=user, session=session or self.session,
            grade=grade, class_num_snapshot=class_num,
            status=status, attempt_no=attempt_no, current_marker=None,
            snapshot_version=2, snapshot_json=snapshot,
            score=score, answers_json=json.dumps(self._answers(snapshot, correct)),
        )

    def _analysis(self, *, grade='八年级', classes=(), attempt='first', user=None,
                  session_id=None, params=None):
        query = list(params) if params is not None else [('grade', grade), ('attempt', attempt)]
        for value in classes:
            query.append(('class_num', value))
        url = f"{SESSIONS_URL}{session_id or self.session.pk}/?{urlencode(query)}"
        return self.client.get(url, **auth(user or self.teacher))

    def _filters(self, user=None):
        return self.client.get(
            f'{SESSIONS_URL}{self.session.pk}/filters/', **auth(user or self.teacher),
        )


class CatalogAndStatsTest(AnswerAnalysisFixture):
    def test_full_catalog_is_listed_even_when_only_ten_drawn(self):
        self._open()
        self._attempt(self.student1, snapshot=self._snapshot(1))

        response = self._analysis()
        self.assertEqual(response.status_code, 200, response.data)
        data = response.data
        self.assertEqual(len(data['items']), 18)
        self.assertEqual(sum(row['drawn_count'] for row in data['items']), 10)
        self.assertEqual(sum(row['correct_count'] for row in data['items']), 10)
        self.assertTrue(any(row['drawn_count'] == 0 for row in data['items']))
        self.assertEqual(data['question_scope'], {
            'mode': 'catalog', 'label': '场次题库目录', 'rebuilt': False,
        })
        self.assertEqual([row['ordinal'] for row in data['items']], list(range(1, 19)))
        for row in data['items']:
            self.assertEqual(
                set(row), {
                    'key', 'ordinal', 'section_label', 'scenario_label', 'kind',
                    'summary', 'difficulty', 'knowledge_point',
                    'drawn_count', 'correct_count',
                },
            )
            self.assertIn(row['key'].split(':')[0], ('choice', 'operation'))
        self.assertEqual(data['selected_count'], 1)
        self.assertEqual(data['sample_count'], 1)
        self.assertEqual(data['missing_snapshot_count'], 0)

    def test_section_labels_and_summaries(self):
        self._open()
        data = self._analysis().data
        labels = {row['section_label'] for row in data['items']}
        self.assertEqual(labels, {'第一单元 / 1.1 变量', '第一单元 / 1.2 网络'})
        self.assertTrue(all(len(row['summary']) <= 80 for row in data['items']))
        self.assertTrue(all(row['scenario_label'] is None for row in data['items']))

    def test_class_multiselect(self):
        self._open()
        self._attempt(self.student1, snapshot=self._snapshot(1), class_num='1', correct=False)
        self._attempt(self.student2, snapshot=self._snapshot(2), class_num='2', correct=False)
        self._attempt(self.student3, snapshot=self._snapshot(3), class_num='1', correct=False)

        one = self._analysis(classes=['1']).data
        self.assertEqual(one['selected_count'], 2)
        self.assertEqual(one['filters']['class_nums'], ['1'])
        self.assertEqual(one['filters']['class_labels'], ['1班'])
        both = self._analysis(classes=['1', '2']).data
        self.assertEqual(both['selected_count'], 3)
        self.assertEqual(both['filters']['class_nums'], ['1', '2'])
        # 不改筛选时题目集合和序号稳定
        self.assertEqual(
            [row['key'] for row in one['items']], [row['key'] for row in both['items']],
        )
        whole = self._analysis().data
        self.assertEqual(whole['filters']['class_nums'], [])
        self.assertEqual(whole['selected_count'], 3)

    def test_first_and_best_pick_different_attempts(self):
        self._open()
        self._attempt(self.student1, attempt_no=1, score=40, snapshot=self._snapshot(1), correct=False)
        self._attempt(self.student1, attempt_no=2, score=90, snapshot=self._snapshot(2), correct=True)

        first = self._analysis(attempt='first').data
        best = self._analysis(attempt='best').data
        self.assertEqual(first['selected_count'], 1)
        self.assertEqual(best['selected_count'], 1)
        self.assertEqual(sum(row['correct_count'] for row in first['items']), 0)
        self.assertEqual(sum(row['correct_count'] for row in best['items']), 10)
        self.assertEqual(first['filters']['attempt'], 'first')
        self.assertEqual(best['filters']['attempt'], 'best')

    def test_best_score_tie_picks_latest_attempt(self):
        self._open()
        snapshot = self._snapshot(7)
        self._attempt(self.student1, attempt_no=1, score=30, snapshot=self._snapshot(1), correct=False)
        self._attempt(self.student1, attempt_no=2, score=90, snapshot=snapshot, correct=False)
        self._attempt(self.student1, attempt_no=3, score=90, snapshot=snapshot, correct=True)

        best = self._analysis(attempt='best').data
        self.assertEqual(best['selected_count'], 1)
        self.assertEqual(sum(row['correct_count'] for row in best['items']), 10)

    def test_missing_snapshot_counted_after_selection(self):
        self._open()
        self._attempt(self.student1, snapshot=self._snapshot(1))
        self._attempt(self.student2, snapshot=None)
        self._attempt(self.student3, snapshot={'schema_version': 2, 'questions': []})

        data = self._analysis().data
        self.assertEqual(data['selected_count'], 3)
        self.assertEqual(data['sample_count'], 1)
        self.assertEqual(data['missing_snapshot_count'], 2)
        self.assertEqual(sum(row['drawn_count'] for row in data['items']), 10)

    def test_unanswered_drawn_question_stays_in_denominator(self):
        self._open()
        snapshot = self._snapshot(1)
        answers = self._answers(snapshot, correct=True)
        first_item = snapshot['questions'][0]
        answers.pop(first_item['item_id'])
        QuizSubmission.objects.create(
            user=self.student1, session=self.session, grade='八年级', class_num_snapshot='1',
            status=QuizSubmission.STATUS_SUBMITTED, attempt_no=1, current_marker=None,
            snapshot_version=2, snapshot_json=snapshot, score=90,
            answers_json=json.dumps(answers),
        )
        data = self._analysis().data
        row = next(row for row in data['items'] if row['key'] == f"choice:{first_item['source_question_id']}")
        self.assertEqual(row['drawn_count'], 1)
        self.assertEqual(row['correct_count'], 0)

    def test_response_has_no_answers_or_student_identity(self):
        self._open()
        self._attempt(self.student1, snapshot=self._snapshot(1))
        response = self._analysis()
        forbidden_keys = {
            'answer', 'answers', 'correct_option', 'correct_answer', 'explanation',
            'student', 'user', 'user_id', 'display_name', 'student_number', 'answers_json',
        }

        def walk(node):
            if isinstance(node, dict):
                for key, value in node.items():
                    self.assertNotIn(key, forbidden_keys)
                    walk(value)
            elif isinstance(node, list):
                for value in node:
                    walk(value)

        walk(response.data)
        text = json.dumps(response.data, ensure_ascii=False)
        for secret in ('甲学生', 'aa-s1', '解析', '正确答案'):
            self.assertNotIn(secret, text)

    def test_knowledge_point_comes_from_question_category(self):
        self._open()
        by_key = {row['key']: row for row in self._analysis().data['items']}
        for index, question in enumerate(self.questions, start=1):
            self.assertEqual(by_key[f'choice:{question.pk}']['knowledge_point'], f'知识点{index}')

    def test_historical_supplement_keeps_knowledge_point(self):
        self._open()
        external = Question.objects.create(
            unit=self.section1, difficulty='easy', text='外部历史题', category='历史知识点',
            score=2, answer='A', option_a='甲', option_b='乙', option_c='丙', option_d='丁',
        )
        snapshot = self._snapshot(1)
        snapshot['questions'][0] = dict(
            snapshot['questions'][0],
            source_question_id=external.pk, text=external.text,
            category=external.category,
        )
        self._attempt(self.student1, snapshot=snapshot)
        data = self._analysis().data
        row = next(row for row in data['items'] if row['key'] == f'choice:{external.pk}')
        self.assertEqual(row['knowledge_point'], '历史知识点')
        self.assertEqual(row['section_label'], '历史题目')
        self.assertEqual(row['drawn_count'], 1)

    def test_whole_grade_lists_class_without_any_answers(self):
        get_user_model().objects.create_user(
            username='aa-s4', password='test', role='student', grade='八年级',
            class_num='3', student_number='04', display_name='丁学生',
        )
        self._open()

        filters = self._filters().data
        grade_entry = next(row for row in filters['grades'] if row['value'] == '八年级')
        class_values = [item['value'] for item in grade_entry['classes']]
        self.assertIn('3', class_values)

        data = self._analysis(classes=['3']).data
        self.assertEqual(data['selected_count'], 0)
        self.assertEqual(data['sample_count'], 0)
        self.assertEqual(len(data['items']), 18)
        self.assertEqual([row['ordinal'] for row in data['items']], list(range(1, 19)))
        self.assertTrue(all(
            row['drawn_count'] == 0 and row['correct_count'] == 0
            for row in data['items']
        ))


    def test_class_restricted_session_only_lists_and_accepts_published_classes(self):
        # 只发布给 1 班：2 班即使有学生作答，也不能出现在筛选里或被查询。
        self.session.visible_classes = ['1']
        self.session.save(update_fields=['visible_classes', 'updated_at'])
        self._open()
        self._attempt(self.student1, snapshot=self._snapshot(1), class_num='1')
        self._attempt(self.student2, snapshot=self._snapshot(2), class_num='2')
        self._attempt(self.student3, snapshot=self._snapshot(3), class_num='1')

        grade_entry = next(
            row for row in self._filters().data['grades'] if row['value'] == '八年级'
        )
        self.assertEqual([item['value'] for item in grade_entry['classes']], ['1'])

        one = self._analysis(classes=['1'])
        self.assertEqual(one.status_code, 200, one.data)
        self.assertEqual(one.data['selected_count'], 2)
        self.assertEqual(one.data['filters']['class_nums'], ['1'])

        # 不选班级（全年级）时也只统计发布范围内的 1 班，不含 2 班答卷。
        whole = self._analysis()
        self.assertEqual(whole.status_code, 200, whole.data)
        self.assertEqual(whole.data['selected_count'], 2)

        denied = self._analysis(classes=['2'])
        self.assertEqual(denied.status_code, 400)
        self.assertEqual(denied.data['code'], 'invalid_class')

        denied_mixed = self._analysis(classes=['1', '2'])
        self.assertEqual(denied_mixed.status_code, 400)
        self.assertEqual(denied_mixed.data['code'], 'invalid_class')


class CatalogLifecycleTest(AnswerAnalysisFixture):
    def test_publish_builds_catalog_and_update_appends_new_questions(self):
        response = self.client.get(f'{SESSIONS_URL}{self.session.pk}/', **auth(self.teacher))
        self.assertEqual(response.status_code, 404)

        self._open()
        self.assertEqual(len(self.session.analysis_catalog), 18)
        before = [(row['key'], row['ordinal']) for row in self.session.analysis_catalog]

        added = Question.objects.create(
            unit=self.section1, difficulty='easy', text='发布后新增的题目', score=2,
            answer='A', option_a='甲', option_b='乙', option_c='丙', option_d='丁',
        )
        update = self.client.put(
            f'/api/admin/info/sessions/{self.session.pk}/',
            {'title': '改标题的 18 题小测'}, format='json', **auth(self.teacher),
        )
        self.assertEqual(update.status_code, 200, update.data)
        self.session.refresh_from_db()
        self.assertEqual(len(self.session.analysis_catalog), 19)
        after = [(row['key'], row['ordinal']) for row in self.session.analysis_catalog]
        self.assertEqual(after[:18], before)
        self.assertEqual(after[18][0], f'choice:{added.pk}')
        self.assertEqual(after[18][1], 19)

        # 重复保存不产生重复题
        self.client.put(
            f'/api/admin/info/sessions/{self.session.pk}/',
            {'title': '再次保存'}, format='json', **auth(self.teacher),
        )
        self.session.refresh_from_db()
        self.assertEqual(len(self.session.analysis_catalog), 19)
        self.assertEqual(len({row['key'] for row in self.session.analysis_catalog}), 19)

    def test_legacy_session_rebuilds_from_bank_and_history(self):
        self._open()
        snapshot = self._snapshot(1)
        old_question = self.questions[17]
        snapshot['questions'][0] = dict(
            snapshot['questions'][0],
            source_question_id=old_question.pk, text=old_question.text,
        )
        self._attempt(self.student1, snapshot=snapshot)

        # 模拟旧场次：没有目录，且小节配置已变化
        self.session.units.set([self.section1])
        self.session.analysis_catalog = None
        self.session.save(update_fields=['analysis_catalog', 'updated_at'])

        data = self._analysis().data
        self.assertEqual(data['question_scope'], {
            'mode': 'rebuilt', 'label': '按现存题库及历史答卷重建', 'rebuilt': True,
        })
        historical = [
            row for row in data['items'] if row['section_label'] == '历史题目'
        ]
        self.assertTrue(historical)
        self.assertEqual(
            historical[0]['key'], f"choice:{old_question.pk}",
        )
        self.assertEqual(historical[0]['drawn_count'], 1)
        self.assertEqual(len(data['items']), len({row['key'] for row in data['items']}))

    def test_catalog_kept_when_title_or_visibility_changes(self):
        self._open()
        before = list(self.session.analysis_catalog)
        self.client.put(
            f'/api/admin/info/sessions/{self.session.pk}/',
            {'title': '只改标题', 'time_limit': 25, 'visible_classes': ['1']},
            format='json', **auth(self.teacher),
        )
        self.session.refresh_from_db()
        self.assertEqual(self.session.analysis_catalog, before)

    def test_same_number_different_kinds_stay_separate(self):
        shared_pk = 99001
        Question.objects.create(
            pk=shared_pk, unit=self.section1, difficulty='easy', text='同号选择题', score=2,
            answer='A', option_a='甲', option_b='乙', option_c='丙', option_d='丁',
        )
        operation = OperationQuestion.objects.create(
            pk=shared_pk, unit=self.section1, kind='single_choice', text='同号操作题', score=2,
            payload_json={'options': ['甲', '乙']}, answer_json={'correct': 0},
        )
        self.session.operation_questions.set([operation])
        self._open()

        keys = [row['key'] for row in self._analysis().data['items']]
        self.assertIn(f'choice:{shared_pk}', keys)
        self.assertIn(f'operation:{shared_pk}', keys)
        rows = {row['key']: row for row in self._analysis().data['items']}
        self.assertEqual(rows[f'choice:{shared_pk}']['kind'], 'choice')
        self.assertEqual(rows[f'operation:{shared_pk}']['kind'], 'single_choice')


class OperationOnlyCatalogTest(AnswerAnalysisFixture):
    """纯操作题小测：目录只含在卷操作题，同步清理历史选择题并保留知识点。"""

    def _make_operation_session(self):
        scenario = OperationScenario.objects.create(
            unit=self.section1, name='操作场景', order=1,
        )
        operations = [
            OperationQuestion.objects.create(
                unit=self.section1, scenario=scenario, kind='single_choice',
                text=f'操作题 {index}', score=2, category=f'操作知识点{index}',
                payload_json={'options': ['甲', '乙']}, answer_json={'correct': 0},
            )
            for index in range(1, 4)
        ]
        session = QuizSession.objects.create(
            title='纯操作题小测', created_by=self.teacher, num_questions=0,
            visible_grades=['八年级'], status=QuizSession.STATUS_DRAFT,
        )
        session.operation_questions.set(operations[:2])
        # 残留小节配置：即使 units 非空也不得列出小节选择题
        session.units.set([self.section1, self.section2])
        return session, operations

    def _open_session(self, session):
        response = self.client.patch(
            f'/api/admin/info/sessions/{session.pk}/status/',
            {'status': 'open'}, format='json', **auth(self.teacher),
        )
        self.assertEqual(response.status_code, 200, response.data)
        session.refresh_from_db()

    def test_pure_operation_catalog_only_lists_selected_operations(self):
        session, operations = self._make_operation_session()
        self._open_session(session)
        rows = session.analysis_catalog
        self.assertEqual(
            [row['key'] for row in rows],
            [f'operation:{operations[0].pk}', f'operation:{operations[1].pk}'],
        )
        self.assertEqual([row['ordinal'] for row in rows], [1, 2])
        self.assertTrue(all(not row['key'].startswith('choice:') for row in rows))
        self.assertEqual(
            [row['knowledge_point'] for row in rows], ['操作知识点1', '操作知识点2'],
        )

    def test_sync_cleans_stale_choices_and_reorders_ordinals(self):
        session, operations = self._make_operation_session()
        session.analysis_catalog = [
            {
                'key': f'choice:{self.questions[0].pk}', 'ordinal': 1,
                'section_label': '旧选择题', 'kind': 'choice', 'summary': '旧题目',
                'difficulty': '', 'knowledge_point': '',
            },
            {
                'key': f'operation:{operations[1].pk}', 'ordinal': 7,
                'section_label': '操作场景', 'kind': 'single_choice',
                'summary': '操作题 2', 'difficulty': '', 'knowledge_point': '旧知识点',
            },
            {
                'key': f'operation:{operations[2].pk}', 'ordinal': 8,
                'section_label': '操作场景', 'kind': 'single_choice',
                'summary': '操作题 3', 'difficulty': '', 'knowledge_point': '',
            },
        ]
        session.save(update_fields=['analysis_catalog', 'updated_at'])
        sync_analysis_catalog(session)
        session.refresh_from_db()

        rows = session.analysis_catalog
        self.assertEqual(
            [row['key'] for row in rows],
            [f'operation:{operations[0].pk}', f'operation:{operations[1].pk}'],
        )
        self.assertEqual([row['ordinal'] for row in rows], [1, 2])
        self.assertEqual(rows[0]['knowledge_point'], '操作知识点1')
        self.assertEqual(rows[1]['knowledge_point'], '旧知识点')

    def test_resolve_does_not_add_historical_choices(self):
        session, operations = self._make_operation_session()
        self._open_session(session)
        snapshot = {
            'schema_version': 2,
            'questions': [
                {
                    'item_id': 'legacy-choice', 'source_question_id': self.questions[0].pk,
                    'position': 1, 'kind': 'choice', 'text': '历史选择题',
                    'category': '历史选择知识点', 'difficulty': 'easy',
                    'correct_option': 'A', 'explanation': '',
                },
                {
                    'item_id': 'legacy-operation', 'source_question_id': operations[2].pk,
                    'position': 2, 'kind': 'single_choice', 'text': '历史操作题',
                    'category': '历史操作知识点', 'difficulty': 'medium',
                },
            ],
        }
        self._attempt(self.student1, snapshot=snapshot, session=session)

        entries, rebuilt = resolve_catalog(session, self.teacher)
        self.assertFalse(rebuilt)
        self.assertFalse(any(row['key'].startswith('choice:') for row in entries))
        historical = next(
            row for row in entries if row['key'] == f'operation:{operations[2].pk}'
        )
        self.assertEqual(historical['knowledge_point'], '历史操作知识点')


class OperationAnalysisTest(OperationAnswerFixture):
    def setUp(self):
        super().setUp()
        self._open()
        self.session.refresh_from_db()

    def _analysis_response(self):
        return self.client.get(
            f'{SESSIONS_URL}{self.session.pk}/?grade=八年级', **auth(self.teacher),
        )

    def test_partial_operation_answer_is_not_counted_as_correct(self):
        snapshot = build_quiz_snapshot(self.session, rng=random.Random(11))
        answers = self._correct_answers(snapshot)
        match = next(item for item in snapshot['questions'] if item['kind'] == 'match')
        left = [row['id'] for row in match['left']]
        answers[match['item_id']] = {left[0]: match['answer'][left[0]]}
        self.assertLess(answer_ratio(match, answers[match['item_id']]), 1.0)
        QuizSubmission.objects.create(
            user=self.student, session=self.session, grade='八年级', class_num_snapshot='1',
            status=QuizSubmission.STATUS_SUBMITTED, attempt_no=1, current_marker=None,
            snapshot_version=2, snapshot_json=snapshot, score=80,
            answers_json=json.dumps(answers),
        )

        response = self._analysis_response()
        self.assertEqual(response.status_code, 200, response.data)
        row = next(
            row for row in response.data['items']
            if row['key'] == f"operation:{match['source_question_id']}"
        )
        self.assertEqual(row['drawn_count'], 1)
        self.assertEqual(row['correct_count'], 0)
        self.assertEqual(row['kind'], 'match')
        self.assertEqual(row['scenario_label'], '智慧校园')

    def test_full_operation_answer_is_counted_as_correct(self):
        snapshot = build_quiz_snapshot(self.session, rng=random.Random(12))
        QuizSubmission.objects.create(
            user=self.student, session=self.session, grade='八年级', class_num_snapshot='1',
            status=QuizSubmission.STATUS_SUBMITTED, attempt_no=1, current_marker=None,
            snapshot_version=2, snapshot_json=snapshot, score=100,
            answers_json=json.dumps(self._correct_answers(snapshot)),
        )
        data = self._analysis_response().data
        self.assertEqual(len(data['items']), 4)
        self.assertEqual(sum(row['drawn_count'] for row in data['items']), 4)
        self.assertEqual(sum(row['correct_count'] for row in data['items']), 4)


class PermissionTest(AnswerAnalysisFixture):
    def setUp(self):
        super().setUp()
        self._open()
        self._attempt(self.student1, snapshot=self._snapshot(1), class_num='1')
        self._attempt(self.student2, snapshot=self._snapshot(2), class_num='2')
        self.other = get_user_model().objects.create_user(
            username='aa-other-teacher', password='test', role='teacher', managed_grade='七年级',
        )

    def test_sessions_and_filters(self):
        listed = self.client.get(SESSIONS_URL, **auth(self.teacher))
        self.assertEqual(listed.status_code, 200)
        # 列表要为级联筛选带上内容年级与大单元，前端才能排成
        # 课程 → 年级 → 班级 → 大单元 → 小测。
        row = listed.data['sessions'][0]
        self.assertEqual(row['id'], self.session.pk)
        self.assertEqual(row['title'], self.session.title)
        self.assertEqual(row['status'], 'open')
        self.assertEqual(row['grades'], ['八年级'])
        self.assertEqual(
            [unit['label'] for unit in row['units']],
            [self.session.units.first().parent.display_name],
        )
        self.assertIn('1', listed.data['grade_classes']['八年级'])
        self.assertIn('2', listed.data['grade_classes']['八年级'])
        filters = self._filters()
        self.assertEqual(filters.status_code, 200, filters.data)
        self.assertEqual(filters.data['grades'][0]['value'], '八年级')
        self.assertEqual(filters.data['grades'][0]['label'], '八年级')
        class_values = [item['value'] for item in filters.data['grades'][0]['classes']]
        self.assertIn('1', class_values)
        self.assertIn('2', class_values)

    def test_cross_grade_teacher_is_denied(self):
        denied = self._analysis(grade='八年级', user=self.other)
        self.assertIn(denied.status_code, (403, 404))
        self.assertIn(denied.data['code'], ('teacher_grade_forbidden', 'session_not_found'))
        missing = self._analysis(grade='七年级', user=self.other)
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(missing.data['code'], 'session_not_found')
        self.assertEqual(
            self.client.get(SESSIONS_URL, **auth(self.other)).data['sessions'], [],
        )
        self.assertEqual(self._filters(user=self.other).status_code, 404)

    def test_invalid_parameters(self):
        bad_attempt = self._analysis(params=[('grade', '八年级'), ('attempt', 'last')])
        self.assertEqual(bad_attempt.status_code, 400)
        self.assertEqual(bad_attempt.data['code'], 'invalid_attempt')
        bad_class = self._analysis(classes=['99'])
        self.assertEqual(bad_class.status_code, 400)
        self.assertEqual(bad_class.data['code'], 'invalid_class')
        bad_grade = self._analysis(params=[('grade', '八年级'), ('attempt', 'first')], user=self.admin)
        self.assertEqual(bad_grade.status_code, 200)
        unknown_grade = self.client.get(
            f'{SESSIONS_URL}{self.session.pk}/?grade=八年级八班',
            **auth(self.admin),
        )
        self.assertEqual(unknown_grade.status_code, 400)

    def test_student_cannot_use_teacher_endpoint(self):
        response = self._analysis(user=self.student1)
        self.assertEqual(response.status_code, 403)
