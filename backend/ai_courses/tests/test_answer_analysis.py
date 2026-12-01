"""Teacher answer-analysis API tests for AI quizzes."""

from decimal import Decimal

from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from users.models import CustomUser

from ..models import AIQuizAttempt, AIQuizAudience, AIQuizSession, AIUnit, Problem, Submission


def choice_source(index, unit_id):
    return {
        'source_question_id': 100 + index,
        'source_version': 1,
        'unit_id': unit_id,
        'difficulty': 'easy',
        'category': '基础',
        'text': f'候选题目{index}正文',
        'options': {
            'A': f'选项A{index}', 'B': f'选项B{index}',
            'C': f'选项C{index}', 'D': f'选项D{index}',
        },
        'correct_source_option': 'A',
        'explanation': f'正确答案为A，隐藏解析{index}',
    }


def choice_source_for_id(question_id, unit_id, category='基础'):
    """选择题源，可指定个位/两位 ID 用于验证蓝图下标排序。"""
    return {
        'source_question_id': question_id,
        'source_version': 1,
        'unit_id': unit_id,
        'difficulty': 'easy',
        'category': category,
        'text': f'候选题目{question_id}正文',
        'options': {
            'A': f'选项A{question_id}', 'B': f'选项B{question_id}',
            'C': f'选项C{question_id}', 'D': f'选项D{question_id}',
        },
        'correct_source_option': 'A',
        'explanation': f'正确答案为A，隐藏解析{question_id}',
    }


def choice_item(source, *, answer=None, correct='B'):
    item = {
        'item_id': f"choice-{source['source_question_id']}",
        'type': 'choice',
        'position': 1,
        'source_question_id': source['source_question_id'],
        'source_version': source['source_version'],
        'unit_id': source['unit_id'],
        'difficulty': source['difficulty'],
        'category': source.get('category', ''),
        'text': source['text'],
        'options': {'A': '乱序甲', 'B': '乱序乙', 'C': '乱序丙', 'D': '乱序丁'},
        'source_option_by_display': {'A': 'B', 'B': 'A', 'C': 'D', 'D': 'C'},
        'correct_display_option': correct,
        'explanation': source['explanation'],
    }
    return item, ({item['item_id']: answer} if answer else {})


class AIAnswerAnalysisAPITest(APITestCase):
    def setUp(self):
        self.teacher = CustomUser.objects.create_user(
            username='analysis_teacher', password='test', role='teacher', managed_grade='七年级',
        )
        self.other_teacher = CustomUser.objects.create_user(
            username='analysis_other', password='test', role='teacher', managed_grade='八年级',
        )
        self.students = {
            name: CustomUser.objects.create_user(
                username=f'analysis_{name}', password='test', role='student',
                display_name=f'学生{name}', grade=grade, class_num=class_num,
                student_number=f'{index:03d}',
            )
            for index, (name, grade, class_num) in enumerate((
                ('s1', '七年级', '1'), ('s2', '七年级', '1'),
                ('s3', '七年级', '2'), ('s4', '八年级', '1'),
                ('s5', '七年级', '2'),
            ), 1)
        }
        self.root = AIUnit.objects.create(
            grade='七年级', name='root', display_name='第一单元',
            order=1, created_by=self.teacher,
        )
        self.section1 = AIUnit.objects.create(
            grade='七年级', parent=self.root, name='s1', display_name='1.1 变量',
            order=1, created_by=self.teacher,
        )
        self.section2 = AIUnit.objects.create(
            grade='七年级', parent=self.root, name='s2', display_name='1.2 表达式',
            order=2, created_by=self.teacher,
        )
        self.sources = [choice_source(index, self.section1.pk) for index in range(1, 10)]
        self.sources += [choice_source(index, self.section2.pk) for index in range(10, 19)]
        # Interleave in the blueprint so section-tree ordering is exercised.
        pool = []
        for offset in range(9):
            pool.extend([self.sources[9 + offset], self.sources[offset]])
        self.programming_items = [
            self.programming_item(index) for index in (1, 2)
        ]
        self.session = self.make_session(
            title='分析用混合小测',
            blueprint={
                'schema_version': 1,
                'choice_pool': pool,
                'programming_items': self.programming_items,
            },
        )
        self.problems = [
            Problem.objects.create(
                problem_id=f'analysis_problem_{index}', title=f'编程题{index}',
                description=f'编程题{index}描述', difficulty='easy', grade_tag='七年级',
                unit=self.section1, course='ai', template_code=f'print({index})',
                created_by=self.teacher,
            )
            for index in (1, 2)
        ]
        self.token = Token.objects.create(user=self.teacher)

    def programming_item(self, index):
        return {
            'item_id': f'prog-{index}',
            'source_problem_id': f'analysis_problem_{index}',
            'source_management_version': 1,
            'position': index,
            'points': '50.0',
            'title': f'编程题{index}',
            'description': f'编程题{index}描述',
            'template_code': f'print({index})',
            'test_snapshot': {'hidden': [f'secret_test_{index}']},
            'test_snapshot_hash': 'f' * 64,
        }

    def make_session(self, *, title, blueprint, status='open', archived=False):
        session = AIQuizSession.objects.create(
            title=title, content_grade='七年级', created_by=self.teacher,
            status=status, blueprint_version=1, blueprint_json=blueprint,
            blueprint_hash='a' * 64,
            archived_at=timezone.now() if archived else None,
        )
        AIQuizAudience.objects.create(
            session=session, scope_type='grade_all', grade='七年级',
            configured_by=self.teacher,
        )
        return session

    def auth(self, user=None):
        token = self.token if user is None else Token.objects.get_or_create(user=user)[0]
        return {'HTTP_AUTHORIZATION': f'Token {token.key}'}

    def detail_url(self, session=None, suffix=''):
        session = session or self.session
        return f'/api/ai/admin/answer-analysis/sessions/{session.pk}/{suffix}'

    def add_attempt(
        self, student, *, items=None, answers=None, snapshot=None, attempt_no=1,
        status='submitted', total_score=90, current=False, grade='七年级', class_num='1',
        session=None,
    ):
        return AIQuizAttempt.objects.create(
            user=student, session=session or self.session, status=status,
            attempt_no=attempt_no, current_marker=True if current else None,
            snapshot_json=snapshot if snapshot is not None else {'items': items or []},
            answers_json=answers or {}, total_score=Decimal(str(total_score)),
            choice_score=Decimal('0'), programming_score=Decimal('0'),
            correct_count=0, choice_count=0,
            grade=grade, class_num=class_num, student_number='001',
        )

    def add_submission(self, student, attempt, item_id, score, problem_index=1):
        return Submission.objects.create(
            user=student, problem=self.problems[problem_index - 1],
            code='secret student source code', score=score,
            status='accepted' if score >= 100 else 'wrong_answer',
            quiz_attempt=attempt, quiz_item_id=item_id,
        )

    def get_detail(self, query='', session=None, user=None):
        return self.client.get(
            self.detail_url(session, query), **self.auth(user),
        )

    def item_by_key(self, response, key):
        return next(item for item in response.data['items'] if item['key'] == key)

    def test_sessions_returns_only_published_unarchived_quizzes(self):
        self.make_session(title='草稿', blueprint={}, status='draft')
        self.make_session(title='已归档', blueprint={}, archived=True)
        response = self.client.get(
            '/api/ai/admin/answer-analysis/sessions/', **self.auth(),
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(len(response.data['sessions']), 1)
        # 级联筛选需要的元数据：内容年级 + 大单元 + 年级→班级映射。
        row = response.data['sessions'][0]
        self.assertEqual(row['id'], self.session.pk)
        self.assertEqual(row['title'], '分析用混合小测')
        self.assertEqual(row['status'], 'open')
        self.assertEqual(row['grades'], ['七年级'])
        self.assertEqual(row['units'], [])
        self.assertEqual(response.data['grade_classes']['七年级'], ['1', '2'])

    def test_filters_come_from_audience_and_students(self):
        response = self.client.get(self.detail_url(suffix='filters/'), **self.auth())
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['grades'], [{
            'value': '七年级', 'label': '七年级',
            'classes': [
                {'value': '1', 'label': '1班'},
                {'value': '2', 'label': '2班'},
            ],
        }])

    def test_choice_pool_lists_all_candidates_in_section_tree_order(self):
        items, answers = [], {}
        for source in self.sources[:10]:
            item, answer = choice_item(source, answer='B')
            items.append(item)
            answers.update(answer)
        items.append({
            'item_id': 'prog-1', 'type': 'programming', 'position': 1,
            'source_problem_id': 'analysis_problem_1',
            'source_management_version': 1, 'title': '编程题1',
        })
        self.add_attempt(self.students['s1'], items=items, answers=answers)

        response = self.get_detail()
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(len(response.data['items']), 20)
        choice_rows = [row for row in response.data['items'] if row['kind'] == 'choice']
        self.assertEqual(len(choice_rows), 18)
        expected_keys = [
            f"choice:{source['source_question_id']}:1" for source in self.sources
        ]
        self.assertEqual([row['key'] for row in choice_rows], expected_keys)
        self.assertEqual(choice_rows[0]['section_label'], '第一单元 / 1.1 变量')
        self.assertEqual(choice_rows[9]['section_label'], '第一单元 / 1.2 表达式')
        self.assertEqual([row['ordinal'] for row in response.data['items']], list(range(1, 21)))
        drawn = {row['key']: row['drawn_count'] for row in choice_rows}
        self.assertEqual(sum(1 for value in drawn.values() if value == 1), 10)
        self.assertEqual(sum(1 for value in drawn.values() if value == 0), 8)

    def test_zero_draw_question_is_always_listed(self):
        item, _ = choice_item(self.sources[17], answer='B')
        self.add_attempt(self.students['s1'], items=[item], answers={item['item_id']: 'B'})
        response = self.get_detail()
        self.assertEqual(response.status_code, 200, response.data)
        undrawn = self.item_by_key(response, 'choice:117:1')
        self.assertEqual(undrawn['drawn_count'], 0)
        self.assertEqual(undrawn['correct_count'], 0)
        self.assertEqual(undrawn['difficulty'], 'easy')
        self.assertEqual(response.data['question_scope'], {
            'mode': 'blueprint', 'label': '发布蓝图题库', 'rebuilt': False,
        })

    def test_programming_counts_no_partial_and_full_submissions(self):
        programming = {'item_id': 'prog-1', 'type': 'programming', 'position': 1,
                       'source_problem_id': 'analysis_problem_1',
                       'source_management_version': 1, 'title': '编程题1'}
        no_submit = self.add_attempt(self.students['s1'], items=[programming])
        partial = self.add_attempt(self.students['s2'], items=[programming], class_num='1')
        full = self.add_attempt(self.students['s3'], items=[programming], class_num='2')
        self.add_submission(self.students['s2'], partial, 'prog-1', 80)
        self.add_submission(self.students['s3'], full, 'prog-1', 100)

        response = self.get_detail()
        self.assertEqual(response.status_code, 200, response.data)
        row = self.item_by_key(response, 'programming:analysis_problem_1:1')
        self.assertEqual(row['drawn_count'], 3)
        self.assertEqual(row['correct_count'], 1)
        other = self.item_by_key(response, 'programming:analysis_problem_2:1')
        self.assertEqual((other['drawn_count'], other['correct_count']), (0, 0))
        self.assertEqual(row['difficulty'], '')
        self.assertNotIn('secret student source code', str(response.data))

    def test_shuffled_options_use_snapshot_correct_display_option(self):
        item, _ = choice_item(self.sources[0], answer='B')
        wrong_item, _ = choice_item(self.sources[0], answer='A')
        self.add_attempt(self.students['s1'], items=[item], answers={item['item_id']: 'B'})
        self.add_attempt(self.students['s2'], items=[wrong_item], answers={item['item_id']: 'A'})
        response = self.get_detail('?class_num=1')
        self.assertEqual(response.status_code, 200, response.data)
        row = self.item_by_key(response, 'choice:101:1')
        self.assertEqual((row['drawn_count'], row['correct_count']), (2, 1))
        text = str(response.data)
        for leak in (
            'correct_display_option', 'source_option_by_display', 'options',
            '隐藏解析', '乱序甲', 'secret_test', 'secret student', '学生s1',
        ):
            self.assertNotIn(leak, text)

    def test_first_and_best_selection_with_tied_scores(self):
        first_item, _ = choice_item(self.sources[0], answer='B')
        second_item, _ = choice_item(self.sources[3], answer='B')
        third_item, _ = choice_item(self.sources[5], answer='B')
        self.add_attempt(self.students['s1'], items=[first_item], attempt_no=1, total_score=70)
        self.add_attempt(self.students['s1'], items=[second_item], attempt_no=2, total_score=95)
        self.add_attempt(self.students['s1'], items=[third_item], attempt_no=3, total_score=95)

        first = self.get_detail('?attempt=first')
        self.assertEqual(first.status_code, 200, first.data)
        self.assertEqual(first.data['filters']['attempt'], 'first')
        self.assertEqual(self.item_by_key(first, 'choice:101:1')['drawn_count'], 1)
        self.assertEqual(self.item_by_key(first, 'choice:104:1')['drawn_count'], 0)
        self.assertEqual(self.item_by_key(first, 'choice:106:1')['drawn_count'], 0)

        best = self.get_detail('?attempt=best')
        self.assertEqual(best.status_code, 200, best.data)
        self.assertEqual(best.data['filters']['attempt'], 'best')
        self.assertEqual(self.item_by_key(best, 'choice:101:1')['drawn_count'], 0)
        self.assertEqual(self.item_by_key(best, 'choice:104:1')['drawn_count'], 0)
        self.assertEqual(self.item_by_key(best, 'choice:106:1')['drawn_count'], 1)

    def test_multiple_classes_and_unauthorized_class(self):
        for student, source in (
            (self.students['s1'], self.sources[0]),
            (self.students['s2'], self.sources[1]),
            (self.students['s3'], self.sources[2]),
        ):
            item, answer = choice_item(source, answer='B')
            self.add_attempt(student, items=[item], answers=answer,
                             class_num=student.class_num)
        item, _ = choice_item(self.sources[3], answer='B')
        self.add_attempt(self.students['s4'], items=[item], grade='八年级', class_num='1')

        all_classes = self.get_detail()
        self.assertEqual(all_classes.data['selected_count'], 3)
        one_class = self.get_detail('?class_num=1')
        self.assertEqual(one_class.data['selected_count'], 2)
        self.assertEqual(one_class.data['filters']['class_nums'], ['1'])
        self.assertEqual(one_class.data['filters']['class_labels'], ['1班'])
        two_classes = self.get_detail('?class_num=1&class_num=2&class_num=1')
        self.assertEqual(two_classes.data['selected_count'], 3)
        self.assertEqual(two_classes.data['filters']['class_nums'], ['1', '2'])
        invalid = self.get_detail('?class_num=9')
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(invalid.data['code'], 'invalid_class')

    def test_missing_snapshot_is_counted_after_selection(self):
        for student, source in (
            (self.students['s1'], self.sources[0]),
            (self.students['s2'], self.sources[1]),
            (self.students['s3'], self.sources[2]),
        ):
            item, answer = choice_item(source, answer='B')
            self.add_attempt(student, items=[item], answers=answer,
                             class_num=student.class_num)
        self.add_attempt(self.students['s5'], snapshot={}, class_num='2')
        response = self.get_detail()
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['selected_count'], 4)
        self.assertEqual(response.data['sample_count'], 3)
        self.assertEqual(response.data['missing_snapshot_count'], 1)

    def test_cross_grade_and_invalid_parameters(self):
        self.assertEqual(self.get_detail(user=self.other_teacher).status_code, 404)
        self.assertEqual(
            self.client.get(self.detail_url(suffix='filters/'), **self.auth(self.other_teacher)).status_code,
            404,
        )
        self.assertEqual(self.get_detail('?grade=八年级').status_code, 403)
        invalid = self.get_detail('?attempt=worst')
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(invalid.data['code'], 'invalid_attempt')

    def test_blueprint_missing_rebuilds_from_snapshots(self):
        old = self.make_session(title='老场次', blueprint={'schema_version': 1})
        item, answer = choice_item(self.sources[0], answer='B')
        self.add_attempt(
            self.students['s1'], items=[item], answers=answer, session=old,
        )
        response = self.get_detail(session=old)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['question_scope'], {
            'mode': 'rebuilt', 'label': '按现存快照重建（蓝图不完整）', 'rebuilt': True,
        })
        self.assertEqual(len(response.data['items']), 1)
        row = response.data['items'][0]
        self.assertEqual(row['key'], 'choice:101:1')
        self.assertEqual(row['section_label'], '第一单元 / 1.1 变量')
        self.assertEqual((row['drawn_count'], row['correct_count']), (1, 1))

    def test_extra_snapshot_question_joins_its_section_after_blueprint(self):
        included, _ = choice_item(self.sources[0], answer='B')
        extra_source = choice_source(99, self.section1.pk)
        extra, _ = choice_item(extra_source, answer='B')
        self.add_attempt(
            self.students['s1'], items=[included, extra],
            answers={included['item_id']: 'B', extra['item_id']: 'B'},
        )
        response = self.get_detail()
        self.assertEqual(response.status_code, 200, response.data)
        historical = self.item_by_key(response, 'choice:199:1')
        self.assertEqual(historical['section_label'], '第一单元 / 1.1 变量')
        self.assertEqual(historical['kind'], 'choice')
        self.assertEqual((historical['drawn_count'], historical['correct_count']), (1, 1))
        # 同小节内排在蓝图题之后，下一个小节之前。
        section1_keys = [
            f"choice:{source['source_question_id']}:1" for source in self.sources[:9]
        ]
        section2_keys = [
            f"choice:{source['source_question_id']}:1" for source in self.sources[9:]
        ]
        keys = [row['key'] for row in response.data['items'] if row['kind'] == 'choice']
        self.assertEqual(
            keys, section1_keys + ['choice:199:1'] + section2_keys,
        )
        self.assertEqual(
            [row['ordinal'] for row in response.data['items']],
            list(range(1, len(response.data['items']) + 1)),
        )

    def test_sectionless_historical_question_is_last_history_group(self):
        extra_source = choice_source_for_id(199, None)
        extra, _ = choice_item(extra_source, answer='B')
        self.add_attempt(
            self.students['s1'], items=[extra],
            answers={extra['item_id']: 'B'},
        )
        response = self.get_detail()
        self.assertEqual(response.status_code, 200, response.data)
        row = self.item_by_key(response, 'choice:199:1')
        self.assertEqual(row['section_label'], '历史题目')
        self.assertEqual(row['ordinal'], len(response.data['items']))

    def test_blueprint_index_breaks_string_key_tie_with_mixed_ids(self):
        nine = choice_source_for_id(9, self.section1.pk, '个位知识点')
        ten = choice_source_for_id(10, self.section1.pk, '两位知识点')
        # 蓝图中 9 在 10 之前；字符串排序会把 choice:10:1 放到 choice:9:1 前。
        session = self.make_session(title='个位与两位 ID', blueprint={
            'schema_version': 1,
            'choice_pool': [nine, ten],
            'programming_items': [],
        })
        nine_item, nine_answer = choice_item(nine, answer='B')
        ten_item, ten_answer = choice_item(ten, answer='B')
        answers = {}
        answers.update(nine_answer)
        answers.update(ten_answer)
        self.add_attempt(
            self.students['s1'], items=[nine_item, ten_item],
            answers=answers, session=session,
        )
        response = self.get_detail(session=session)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(
            [row['key'] for row in response.data['items']],
            ['choice:9:1', 'choice:10:1'],
        )
        self.assertEqual(
            [row['knowledge_point'] for row in response.data['items']],
            ['个位知识点', '两位知识点'],
        )

    def test_filter_switch_keeps_catalog_keys_and_ordinals_stable(self):
        extra_source = choice_source(99, self.section2.pk)
        extra_item, _ = choice_item(extra_source, answer='B')
        first_item, _ = choice_item(self.sources[0], answer='B')
        best_item, _ = choice_item(self.sources[3], answer='B')
        class2_item, _ = choice_item(self.sources[5], answer='B')
        self.add_attempt(
            self.students['s1'], items=[first_item],
            attempt_no=1, total_score=70, class_num='1',
        )
        self.add_attempt(
            self.students['s1'], items=[best_item],
            attempt_no=2, total_score=95, class_num='1',
        )
        self.add_attempt(
            self.students['s3'], items=[class2_item, extra_item],
            attempt_no=1, total_score=80, class_num='2',
        )

        responses = [
            self.get_detail(),
            self.get_detail('?class_num=1'),
            self.get_detail('?class_num=2'),
            self.get_detail('?attempt=best'),
            self.get_detail('?class_num=2&attempt=best'),
        ]
        baseline = [
            (row['key'], row['ordinal']) for row in responses[0].data['items']
        ]
        self.assertIn('choice:199:1', [row['key'] for row in responses[0].data['items']])
        for response in responses:
            self.assertEqual(response.status_code, 200, response.data)
            self.assertEqual(
                [(row['key'], row['ordinal']) for row in response.data['items']],
                baseline,
            )
        # 只变计数：切换班级与首答/最高分口径改变分母，题目清单不变。
        self.assertEqual(self.item_by_key(responses[0], 'choice:101:1')['drawn_count'], 1)
        self.assertEqual(self.item_by_key(responses[1], 'choice:101:1')['drawn_count'], 1)
        self.assertEqual(self.item_by_key(responses[2], 'choice:101:1')['drawn_count'], 0)
        self.assertEqual(self.item_by_key(responses[3], 'choice:104:1')['drawn_count'], 1)
        self.assertEqual(self.item_by_key(responses[4], 'choice:199:1')['drawn_count'], 1)

    def test_blueprint_missing_catalog_stable_and_empty_class_lists_all(self):
        old = self.make_session(title='无蓝图老场次', blueprint={'schema_version': 1})
        nine = choice_source_for_id(9, self.section1.pk)
        ten = choice_source_for_id(10, self.section1.pk)
        section2 = choice_source_for_id(20, self.section2.pk)
        nine_item, nine_answer = choice_item(nine, answer='B')
        ten_item, ten_answer = choice_item(ten, answer='B')
        section2_item, section2_answer = choice_item(section2, answer='B')
        answers = {}
        answers.update(nine_answer)
        answers.update(ten_answer)
        answers.update(section2_answer)
        self.add_attempt(
            self.students['s1'], items=[nine_item, ten_item, section2_item],
            answers=answers, session=old, class_num='1',
        )

        all_classes = self.get_detail(session=old)
        self.assertEqual(all_classes.status_code, 200, all_classes.data)
        self.assertEqual(all_classes.data['question_scope']['rebuilt'], True)
        # 小节树顺序优先；同小节按首次出现顺序，不用 key 字符串排成 10→9。
        self.assertEqual(
            [row['key'] for row in all_classes.data['items']],
            ['choice:9:1', 'choice:10:1', 'choice:20:1'],
        )
        self.assertEqual(
            [row['section_label'] for row in all_classes.data['items']],
            [
                '第一单元 / 1.1 变量', '第一单元 / 1.1 变量',
                '第一单元 / 1.2 表达式',
            ],
        )
        baseline = [
            (row['key'], row['ordinal']) for row in all_classes.data['items']
        ]
        for response in (
            self.get_detail('?class_num=1', session=old),
            self.get_detail('?class_num=2', session=old),
            self.get_detail('?attempt=best', session=old),
        ):
            self.assertEqual(response.status_code, 200, response.data)
            self.assertEqual(
                [(row['key'], row['ordinal']) for row in response.data['items']],
                baseline,
            )

        empty_class = self.get_detail('?class_num=2', session=old)
        self.assertEqual(empty_class.data['selected_count'], 0)
        self.assertEqual(len(empty_class.data['items']), 3)
        self.assertTrue(all(
            row['drawn_count'] == 0 and row['correct_count'] == 0
            for row in empty_class.data['items']
        ))

    def test_knowledge_point_follows_category_and_never_leaks_answers(self):
        item, answer = choice_item(self.sources[0], answer='B')
        # 快照分类不应覆盖蓝图里已有的知识点。
        item['category'] = '快照分类不应覆盖'
        extra_source = choice_source_for_id(199, self.section2.pk, '历史知识点')
        extra, extra_answer = choice_item(extra_source, answer='B')
        answers = {}
        answers.update(answer)
        answers.update(extra_answer)
        self.add_attempt(
            self.students['s1'], items=[item, extra], answers=answers,
        )
        response = self.get_detail()
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(self.item_by_key(response, 'choice:101:1')['knowledge_point'], '基础')
        self.assertEqual(self.item_by_key(response, 'choice:199:1')['knowledge_point'], '历史知识点')
        self.assertEqual(set(response.data['items'][0]), {
            'key', 'ordinal', 'section_label', 'scenario_label', 'kind',
            'summary', 'difficulty', 'knowledge_point', 'drawn_count', 'correct_count',
        })
        for row in response.data['items']:
            self.assertIsInstance(row['knowledge_point'], str)
            if row['kind'] == 'programming':
                self.assertEqual(row['knowledge_point'], '')
        text = str(response.data)
        for leak in ('正确答案', '隐藏解析', 'secret_test', 'secret student', '学生s1'):
            self.assertNotIn(leak, text)
