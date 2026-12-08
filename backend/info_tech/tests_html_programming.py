"""HTML 编程题（PRD 2026-12-08）的编译、判分与接口测试。

覆盖 PRD 第 8 节验收用例里能在单测层验证的部分：
A01 编题回显、A02 混卷开卷、A04–A06 逐空给分与等效写法、
A07 上传替换与版本冲突、A08 越权与结算、A09 快照隔离、A12 两区作答。
"""

import json
from datetime import timedelta

from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from users.models import CustomUser

from .html_grading import (
    HtmlCompileError,
    build_rules,
    collect_candidates,
    judge_submission,
    validate_assets,
)
from .models import (
    HtmlProgrammingRevision, HtmlQuizUpload, OperationQuestion, QuizSession, QuizSubmission, Unit,
)

TEMPLATE = """<!DOCTYPE html>
<html>
<head><meta charset="utf-8"><title>期末网页练习</title></head>
<body>
  <h1>①</h1>
  <img src="②" alt="校园">
  <p>这里不是空位</p>
</body>
</html>
"""

ANSWERS = [
    {'marker': '①', 'label': '主标题', 'kind': 'text', 'attribute': '', 'expected': '白省好少年'},
    {
        'marker': '②', 'label': '图片路径', 'kind': 'relative_path',
        'attribute': 'src', 'expected': 'images/student.jpg',
    },
]
ASSETS = ['images/student.jpg']


def filled_template(title='白省好少年', src='images/student.jpg'):
    return TEMPLATE.replace('①', title).replace('②', src)


def make_teacher(grade='七年级', username='html_teacher'):
    return CustomUser.objects.create_user(
        username=username, password='test123', role='teacher',
        display_name='老师', managed_grade=grade,
    )


def make_student(grade='七年级', username='html_student'):
    student_number = '02' if username != 'html_student' else '01'
    return CustomUser.objects.create_user(
        username=username, password='test123', role='student',
        grade=grade, class_num='1', student_number=student_number, display_name='学生',
    )


def auth(user):
    return {'HTTP_AUTHORIZATION': f'Token {Token.objects.get_or_create(user=user)[0].key}'}


class TemplateCompileTest(APITestCase):
    """模板编译：认编号、拒绝配置错误。"""

    def test_collects_text_and_attribute_slots(self):
        rows = collect_candidates(TEMPLATE.encode())
        markers = [row['marker'] for row in rows]
        self.assertEqual(markers, ['①', '②'])
        self.assertEqual(rows[0]['kind_hint'], 'text')
        self.assertEqual(rows[0]['tag'], 'h1')
        self.assertEqual(rows[1]['kind_hint'], 'relative_path')
        self.assertEqual(rows[1]['attribute'], 'src')

    def test_ignores_script_and_inline_numbers(self):
        source = (
            '<html><body><h1>第①空填标题</h1>'
            '<p>③</p><script>var x = "④";</script></body></html>'
        )
        markers = [row['marker'] for row in collect_candidates(source.encode())]
        # 「第①空」里编号没独占元素文字，script 里的也不算
        self.assertEqual(markers, ['③'])

    def test_duplicate_marker_rejected(self):
        with self.assertRaises(HtmlCompileError):
            collect_and_build('<html><body><h1>①</h1><p>①</p></body></html>', [
                {'marker': '①', 'kind': 'text', 'expected': 'x'},
            ])

    def test_missing_answer_rejected(self):
        with self.assertRaises(HtmlCompileError):
            collect_and_build(TEMPLATE, [ANSWERS[0]])

    def test_unregistered_asset_rejected(self):
        candidates = collect_candidates(TEMPLATE.encode())
        rules = build_rules(candidates, ANSWERS)
        with self.assertRaises(HtmlCompileError):
            validate_assets(['images/other.jpg'], rules)

    def test_absolute_expected_path_rejected(self):
        candidates = collect_candidates(TEMPLATE.encode())
        with self.assertRaises(HtmlCompileError):
            build_rules(candidates, [
                ANSWERS[0],
                {**ANSWERS[1], 'expected': '/images/student.jpg'},
            ])


def collect_and_build(source, answers, assets=ASSETS):
    candidates = collect_candidates(source.encode() if isinstance(source, str) else source)
    rules = build_rules(candidates, answers)
    validate_assets(assets, rules)
    return rules


class GradingTest(APITestCase):
    """逐空判定：三类检查 + 等效写法 + 部分分。"""

    def setUp(self):
        self.rules = collect_and_build(TEMPLATE, ANSWERS)

    def test_all_correct(self):
        rows = judge_submission(filled_template().encode(), self.rules, ASSETS)
        self.assertTrue(all(row['ok'] for row in rows))
        self.assertEqual(len(rows), 2)

    def test_partial_credit(self):
        rows = judge_submission(
            filled_template(src='images/student.jpg').replace('白省好少年', '白省').encode(),
            self.rules, ASSETS,
        )
        self.assertEqual([row['ok'] for row in rows], [False, True])
        self.assertIn('不一致', rows[0]['reason'])

    def test_equivalent_relative_path(self):
        for src in ('./images/student.jpg', 'images/./student.jpg', 'images\\student.jpg'):
            rows = judge_submission(
                filled_template(src=src).encode(), self.rules, ASSETS,
            )
            self.assertTrue(rows[1]['ok'], src)

    def test_absolute_path_scores_zero(self):
        for src in ('/images/student.jpg', 'https://x.com/a.jpg', 'C:/a.jpg', '../images/student.jpg'):
            rows = judge_submission(filled_template(src=src).encode(), self.rules, ASSETS)
            self.assertFalse(rows[1]['ok'], src)

    def test_wrong_tag_detected(self):
        source = filled_template().replace('<h1>白省好少年</h1>', '<h2>白省好少年</h2>')
        rows = judge_submission(source.encode(), self.rules, ASSETS)
        self.assertFalse(rows[0]['ok'])
        self.assertIn('<h2>', rows[0]['reason'])

    def test_indent_and_case_insensitive(self):
        source = (
            '<HTML><BODY>\n  <h1>   白省好少年   </h1>\n'
            '  <IMG SRC="images/student.jpg" ALT="校园">\n</BODY></HTML>'
        )
        rows = judge_submission(source.encode(), self.rules, ASSETS)
        self.assertTrue(rows[0]['ok'])
        self.assertTrue(rows[1]['ok'])

    def test_base_tag_rejected(self):
        source = filled_template().replace(
            '<head>', '<head><base href="http://example.com/">',
        )
        rows = judge_submission(source.encode(), self.rules, ASSETS)
        self.assertFalse(rows[1]['ok'])
        self.assertIn('base', rows[1]['reason'])

    def test_answer_in_comment_not_counted(self):
        source = (
            '<html><body><!-- <h1>白省好少年</h1> -->'
            '<h1></h1><img src="images/student.jpg"></body></html>'
        )
        rows = judge_submission(source.encode(), self.rules, ASSETS)
        self.assertFalse(rows[0]['ok'])

    def test_non_utf8_rejected(self):
        from .html_grading import HtmlFormatError

        with self.assertRaises(HtmlFormatError):
            judge_submission('<h1>标题</h1>'.encode('gbk'), self.rules, ASSETS)


CSS_TEMPLATE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <title>样式</title>
  <style>
    body { background-color: ①; padding: 16px; }
    h1 { color: #17243b; }
    img { opacity: ②; }
  </style>
</head>
<body>
  <h1>非遗</h1>
  <img src="images/a.svg" alt="非遗">
</body>
</html>"""

CSS_ANSWERS = [
    {'marker': '①', 'label': '页面背景', 'kind': 'css',
     'attribute': 'background-color', 'expected': '#f5f7fb'},
    {'marker': '②', 'label': '图片透明度', 'kind': 'css',
     'attribute': 'opacity', 'expected': '0.6'},
]


class CssValueGradingTest(APITestCase):
    """样式表里的空位：color / background-color / opacity。"""

    def setUp(self):
        self.rules = build_rules(collect_candidates(CSS_TEMPLATE.encode()), CSS_ANSWERS)

    def judge(self, source):
        return judge_submission(source.encode(), self.rules)

    def test_collects_css_slots(self):
        candidates = collect_candidates(CSS_TEMPLATE.encode())
        self.assertEqual([c['marker'] for c in candidates], ['①', '②'])
        self.assertEqual([c['kind_hint'] for c in candidates], ['css', 'css'])
        self.assertEqual(candidates[0]['selector'], 'body')
        self.assertEqual(candidates[0]['attribute'], 'background-color')

    def test_correct(self):
        rows = self.judge(CSS_TEMPLATE.replace('①', '#f5f7fb').replace('②', '0.6'))
        self.assertTrue(all(row['ok'] for row in rows), rows)

    def test_case_and_number_equivalent(self):
        # 颜色大小写、0.6 与 .60 都算对
        rows = self.judge(CSS_TEMPLATE.replace('①', '#F5F7FB').replace('②', '.60'))
        self.assertTrue(all(row['ok'] for row in rows), rows)

    def test_wrong_value_reports_property(self):
        rows = self.judge(CSS_TEMPLATE.replace('①', '#ffffff').replace('②', '0.6'))
        self.assertFalse(rows[0]['ok'])
        self.assertIn('background-color', rows[0]['reason'])

    def test_missing_rule_reports_selector(self):
        source = CSS_TEMPLATE.replace('    img { opacity: ②; }\n', '').replace('①', '#f5f7fb')
        rows = self.judge(source)
        self.assertFalse(rows[1]['ok'])
        self.assertIn('img', rows[1]['reason'])

    def test_css_slot_falls_back_to_template_property(self):
        # 表单没填属性名时沿用模板里的属性，定位器也跟着走
        rules = build_rules(collect_candidates(CSS_TEMPLATE.encode()), [
            {'marker': '①', 'kind': 'css', 'attribute': '', 'expected': '#f5f7fb'},
            CSS_ANSWERS[1],
        ])
        self.assertEqual(rules[0]['attribute'], 'background-color')
        self.assertEqual(rules[0]['locator']['property'], 'background-color')

    def test_property_override_flows_into_locator(self):
        rules = build_rules(collect_candidates(CSS_TEMPLATE.encode()), [
            {'marker': '①', 'kind': 'css', 'attribute': 'background',
             'expected': '#f5f7fb'},
            CSS_ANSWERS[1],
        ])
        self.assertEqual(rules[0]['locator']['property'], 'background')

    def test_script_number_still_ignored(self):
        source = CSS_TEMPLATE.replace(
            '<title>样式</title>', '<title>样式</title><script>var a = "③";</script>',
        )
        self.assertEqual(
            [c['marker'] for c in collect_candidates(source.encode())], ['①', '②'],
        )


class HtmlProgrammingApiTest(APITestCase):
    """教师编题、学生上传、结算与复核的端到端接口。"""

    def setUp(self):
        self.teacher = make_teacher()
        self.student = make_student()
        self.other = make_student(username='html_other')
        self.unit = Unit.objects.create(
            grade='七年级', name='html_unit', display_name='HTML 单元', order=1,
        )
        self.inspect_url = '/api/admin/info/operation-questions/html/inspect/'
        self.create_url = '/api/admin/info/operation-questions/create/'

    # ── 教师编题 ──
    def _metadata(self, **overrides):
        data = {
            'unit': self.unit.name,
            'grade': '七年级',
            'text': '请把标题改成「白省好少年」，并填上图片的相对路径。',
            'score': 6,
            'difficulty': 'medium',
            'assets': ASSETS,
            'answers': ANSWERS,
        }
        data.update(overrides)
        return data

    def _create(self, **overrides):
        payload = {
            'metadata': json.dumps(self._metadata(**overrides)),
            'template': SimpleUploadedFile('index.html', TEMPLATE.encode(), content_type='text/html'),
        }
        return self.client.post(self.create_url, payload, format='multipart', **auth(self.teacher))

    def test_inspect_returns_candidates(self):
        res = self.client.post(
            self.inspect_url,
            {'template': SimpleUploadedFile('t.html', TEMPLATE.encode())},
            format='multipart', **auth(self.teacher),
        )
        self.assertEqual(res.status_code, 200)
        markers = [row['marker'] for row in res.json()['candidates']]
        self.assertEqual(markers, ['①', '②'])

    def test_create_question_with_template(self):
        res = self._create()
        self.assertEqual(res.status_code, 201, res.content)
        body = res.json()
        self.assertEqual(body['kind'], 'html_programming')
        self.assertEqual(body['subitem_count'], 2)
        self.assertEqual(body['html_detail']['template_name'], 'index.html')
        self.assertEqual(len(body['html_detail']['rules']), 2)
        # 题干、模板、素材说明与两条规则都能回显（A01）
        self.client.force_authenticate(user=self.teacher)
        listed = self.client.get(
            '/api/admin/info/operation-questions/?kind=html_programming', **auth(self.teacher),
        ).json()
        self.assertEqual(len(listed), 1)
        self.assertEqual(listed[0]['html_detail']['desktop_folder'], '')

    def test_create_rejects_missing_answer(self):
        res = self._create(answers=[ANSWERS[0]])
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json()['code'], 'rules_invalid')

    def test_editing_answers_creates_new_revision(self):
        question_id = self._create().json()['id']
        question = OperationQuestion.objects.get(pk=question_id)
        first = question.html_revision_id
        payload = {
            'metadata': json.dumps(self._metadata(answers=[
                ANSWERS[0], {**ANSWERS[1], 'expected': 'images/student.jpg', 'label': '改过的说明'},
            ])),
        }
        res = self.client.put(
            f'/api/admin/info/operation-questions/{question_id}/', payload,
            format='multipart', **auth(self.teacher),
        )
        self.assertEqual(res.status_code, 200, res.content)
        question.refresh_from_db()
        self.assertNotEqual(question.html_revision_id, first)
        # 旧版本必须留着：历史快照还要按它取模板
        self.assertTrue(HtmlProgrammingRevision.objects.filter(pk=first).exists())

    def test_editing_description_only_keeps_revision(self):
        question_id = self._create().json()['id']
        question = OperationQuestion.objects.get(pk=question_id)
        first = question.html_revision_id
        payload = {
            'metadata': json.dumps(self._metadata(desktop_folder='期末网页练习')),
        }
        res = self.client.put(
            f'/api/admin/info/operation-questions/{question_id}/', payload,
            format='multipart', **auth(self.teacher),
        )
        self.assertEqual(res.status_code, 200, res.content)
        question.refresh_from_db()
        self.assertEqual(question.html_revision_id, first)
        self.assertEqual(question.html_revision.desktop_folder, '期末网页练习')

    def test_plain_json_create_rejected_for_html(self):
        """HTML 题带模板，JSON 提交会丢配置，必须明确拒绝。"""
        res = self.client.post(
            self.create_url,
            {
                'unit': self.unit.name, 'kind': 'html_programming',
                'text': '题干', 'payload': {}, 'answer': {},
            },
            format='json', **auth(self.teacher),
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn('模板', json.dumps(res.json(), ensure_ascii=False))

    def test_plain_json_update_rejected_for_html(self):
        question_id = self._create().json()['id']
        res = self.client.put(
            f'/api/admin/info/operation-questions/{question_id}/',
            {'kind': 'html_programming', 'text': 'x'}, format='json', **auth(self.teacher),
        )
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json()['code'], 'html_requires_multipart')

    # ── 组卷与作答 ──
    def _open_session(self):
        question = OperationQuestion.objects.get(pk=self._create().json()['id'])
        session = QuizSession.objects.create(
            title='HTML 练习', created_by=self.teacher, num_questions=0,
            difficulty_ratio={}, time_limit=30, status=QuizSession.STATUS_OPEN,
            opened_at=timezone.now(), visible_grades=['七年级'],
        )
        session.operation_questions.set([question])
        return session, question

    def _start(self, session):
        res = self.client.post(
            f'/api/info/quizzes/{session.pk}/attempt/', {}, format='json', **auth(self.student),
        )
        self.assertEqual(res.status_code, 201, res.content)
        return res.json()

    def _upload(self, session, item_id, attempt_id, content, *, version=0, name='index.html'):
        return self.client.post(
            f'/api/info/quizzes/{session.pk}/attempt/html-files/{item_id}/',
            {
                'attempt_id': attempt_id,
                'expected_file_version': version,
                'file': SimpleUploadedFile(name, content),
            },
            format='multipart', **auth(self.student),
        )

    def test_snapshot_hides_expected_answers(self):
        session, _ = self._open_session()
        data = self._start(session)
        item = data['questions'][0]
        self.assertEqual(item['kind'], 'html_programming')
        self.assertEqual(item['blank_count'], 2)
        self.assertNotIn('expected', json.dumps(item))
        self.assertNotIn('locator', json.dumps(item))
        # 学生可以只交一道 HTML 题（A02 的独立练习）
        self.assertEqual(len(data['questions']), 1)

    def test_upload_saves_and_scores(self):
        session, _ = self._open_session()
        data = self._start(session)
        item_id = data['questions'][0]['item_id']
        res = self._upload(session, item_id, data['attempt_id'], filled_template().encode())
        self.assertEqual(res.status_code, 200, res.content)
        body = res.json()
        self.assertEqual(body['file']['filename'], 'index.html')
        self.assertEqual(body['file']['version'], 1)

        attempt = QuizSubmission.objects.get(pk=data['attempt_id'])
        saved = attempt.answers[item_id]
        self.assertEqual(saved['hit'], 2)
        self.assertEqual(len(saved['blanks']), 2)

        # 作答期间学生只能看到文件摘要，看不到逐空判定和参考答案
        from .quiz_services import student_answers

        projected = student_answers(attempt)[item_id]
        self.assertEqual(set(projected), {'filename', 'file_version', 'saved_at'})

    def test_plain_autosave_keeps_html_summary(self):
        session, _ = self._open_session()
        data = self._start(session)
        item_id = data['questions'][0]['item_id']
        self._upload(session, item_id, data['attempt_id'], filled_template().encode())

        # 模拟前端自动保存：只传普通答案，不带 HTML 键
        res = self.client.put(
            f'/api/info/quizzes/{session.pk}/attempt/answers/',
            {'attempt_id': data['attempt_id'], 'revision': 0, 'answers': {}},
            format='json', **auth(self.student),
        )
        self.assertEqual(res.status_code, 200, res.content)
        attempt = QuizSubmission.objects.get(pk=data['attempt_id'])
        self.assertIn(item_id, attempt.answers)

    def test_version_conflict(self):
        session, _ = self._open_session()
        data = self._start(session)
        item_id = data['questions'][0]['item_id']
        self._upload(session, item_id, data['attempt_id'], filled_template().encode())
        res = self._upload(
            session, item_id, data['attempt_id'],
            filled_template(title='另一个标题').encode(), version=0,
        )
        self.assertEqual(res.status_code, 409)
        self.assertEqual(res.json()['code'], 'file_version_conflict')

    def test_same_file_retry_is_idempotent(self):
        session, _ = self._open_session()
        data = self._start(session)
        item_id = data['questions'][0]['item_id']
        body = filled_template().encode()
        first = self._upload(session, item_id, data['attempt_id'], body)
        again = self._upload(session, item_id, data['attempt_id'], body, version=0)
        self.assertEqual(again.status_code, 200)
        self.assertEqual(again.json()['file']['version'], first.json()['file']['version'])

    def test_rejects_wrong_extension_and_oversize(self):
        session, _ = self._open_session()
        data = self._start(session)
        item_id = data['questions'][0]['item_id']
        bad_ext = self._upload(
            session, item_id, data['attempt_id'], b'hello', name='note.txt',
        )
        self.assertEqual(bad_ext.status_code, 400)
        self.assertEqual(bad_ext.json()['code'], 'file_type_invalid')

        big = self._upload(session, item_id, data['attempt_id'], b'a' * (1024 * 1024 + 1))
        self.assertEqual(big.status_code, 413)

    def test_rejects_after_deadline(self):
        session, _ = self._open_session()
        data = self._start(session)
        item_id = data['questions'][0]['item_id']
        QuizSubmission.objects.filter(pk=data['attempt_id']).update(
            deadline_at=timezone.now() - timedelta(minutes=1),
        )
        res = self._upload(session, item_id, data['attempt_id'], filled_template().encode())
        self.assertEqual(res.status_code, 410)

    def test_submit_scores_by_blanks(self):
        session, _ = self._open_session()
        data = self._start(session)
        item_id = data['questions'][0]['item_id']
        # 只对了标题，图片路径写成本机绝对路径
        self._upload(
            session, item_id, data['attempt_id'],
            filled_template(src='/Users/x/images/student.jpg').encode(),
        )
        res = self.client.post(
            f'/api/info/quizzes/{session.pk}/attempt/submit/',
            {'attempt_id': data['attempt_id'], 'revision': 0, 'answers': {}},
            format='json', **auth(self.student),
        )
        self.assertEqual(res.status_code, 200, res.content)
        body = res.json()
        # 6 分题两空，对一空 → 卷面 3 分，满分 6 分 → 50
        self.assertEqual(body['points'], 3.0)
        self.assertEqual(body['max_points'], 6.0)
        self.assertEqual(body['score'], 50.0)

    def test_teacher_downloads_original(self):
        session, _ = self._open_session()
        data = self._start(session)
        item_id = data['questions'][0]['item_id']
        self._upload(session, item_id, data['attempt_id'], filled_template().encode())
        self.client.post(
            f'/api/info/quizzes/{session.pk}/attempt/submit/',
            {'attempt_id': data['attempt_id'], 'revision': 0, 'answers': {}},
            format='json', **auth(self.student),
        )
        res = self.client.get(
            f'/api/admin/info/submissions/{data["attempt_id"]}/html-files/{item_id}/',
            **auth(self.teacher),
        )
        self.assertEqual(res.status_code, 200)
        self.assertIn('attachment', res['Content-Disposition'])
        self.assertEqual(res['X-Content-Type-Options'], 'nosniff')
        self.assertIn('白省好少年', res.content.decode('utf-8'))

    def test_review_rows_show_blank_reasons(self):
        session, _ = self._open_session()
        data = self._start(session)
        item_id = data['questions'][0]['item_id']
        self._upload(session, item_id, data['attempt_id'], filled_template(src='https://x/a.jpg').encode())
        self.client.post(
            f'/api/info/quizzes/{session.pk}/attempt/submit/',
            {'attempt_id': data['attempt_id'], 'revision': 0, 'answers': {}},
            format='json', **auth(self.student),
        )
        res = self.client.get(
            f'/api/admin/info/submissions/{data["attempt_id"]}/review/', **auth(self.teacher),
        )
        self.assertEqual(res.status_code, 200, res.content)
        review = res.json()['question_reviews'][0]
        self.assertEqual(review['kind'], 'html_programming')
        self.assertEqual(len(review['rows']), 2)
        self.assertTrue(review['rows'][0]['ok'])
        self.assertFalse(review['rows'][1]['ok'])
        self.assertIn('相对路径', review['rows'][1]['reason'])

    def test_other_student_cannot_read_material(self):
        session, _ = self._open_session()
        data = self._start(session)
        item_id = data['questions'][0]['item_id']
        res = self.client.get(
            f'/api/info/quizzes/{session.pk}/attempt/html-files/{item_id}/materials/template/',
            **auth(self.other),
        )
        self.assertEqual(res.status_code, 404)

    def test_student_can_download_template(self):
        session, _ = self._open_session()
        data = self._start(session)
        item_id = data['questions'][0]['item_id']
        res = self.client.get(
            f'/api/info/quizzes/{session.pk}/attempt/html-files/{item_id}/materials/template/',
            **auth(self.student),
        )
        self.assertEqual(res.status_code, 200)
        self.assertIn('①', res.content.decode('utf-8'))

    def test_old_snapshot_keeps_original_template(self):
        """A09：开考后改题库模板，原答卷仍按快照里的规则判分。"""
        question_id = self._create().json()['id']
        question = OperationQuestion.objects.get(pk=question_id)
        session = QuizSession.objects.create(
            title='HTML 练习', created_by=self.teacher, num_questions=0,
            difficulty_ratio={}, time_limit=30, status=QuizSession.STATUS_OPEN,
            opened_at=timezone.now(), visible_grades=['七年级'],
        )
        session.operation_questions.set([question])
        data = self._start(session)
        item_id = data['questions'][0]['item_id']

        # 老师把参考答案改成别的
        self.client.put(
            f'/api/admin/info/operation-questions/{question_id}/',
            {'metadata': json.dumps(self._metadata(answers=[
                {**ANSWERS[0], 'expected': '改后的标题'}, ANSWERS[1],
            ]))},
            format='multipart', **auth(self.teacher),
        )
        self._upload(session, item_id, data['attempt_id'], filled_template().encode())
        attempt = QuizSubmission.objects.get(pk=data['attempt_id'])
        # 快照里仍是开考时的答案，所以「白省好少年」照样算对
        self.assertEqual(attempt.answers[item_id]['hit'], 2)

    def test_upload_record_survives_question_delete(self):
        """删题不销毁原件：历史作答仍能下载当时交的文件。"""
        session, question = self._open_session()
        data = self._start(session)
        item_id = data['questions'][0]['item_id']
        self._upload(session, item_id, data['attempt_id'], filled_template().encode())
        revision_id = HtmlProgrammingRevision.objects.get(
            pk=OperationQuestion.objects.get(pk=question.pk).html_revision_id,
        ).pk
        question.delete()
        self.assertTrue(HtmlProgrammingRevision.objects.filter(pk=revision_id).exists())
        self.assertTrue(
            HtmlQuizUpload.objects.filter(attempt_id=data['attempt_id'], item_id=item_id).exists()
        )
