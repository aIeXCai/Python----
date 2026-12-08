"""本地联调：建一份「5 道选择题 + 1 道 HTML 编程题」的测试小测，并建一个测试学生。

用法（项目根目录，先确保 backend 已在 8080 跑起来）：
    python scripts/create_html_test_quiz.py             # 只打印计划
    WB_ARGS=--yes python scripts/create_html_test_quiz.py   # 真正落库

幂等：HTML 题按题干首行查重、小测按标题查重、学生按用户名查重。
"""

import json
import os
import sys
from decimal import Decimal
from pathlib import Path

import requests

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / 'backend'))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'school_platform.settings')

import django  # noqa: E402

django.setup()

from django.contrib.auth import get_user_model  # noqa: E402

from info_tech.models import OperationQuestion, QuizSession, Unit  # noqa: E402

BASE = os.environ.get('WB_BASE', 'http://127.0.0.1:8080')
TEACHER = ('alex', 'teacher123')

QUESTIONS_DIR = Path(
    '/Users/caijinbin/Desktop/白实/信息/教学/信息科技/信息科技题库/'
    '七年级/第三单元/操作题'
)
HTML_CASE = QUESTIONS_DIR / '01_走近中国非遗'

QUIZ_TITLE = '[测试] HTML 网页制作 · 5 选择 + 1 编程'
CHOICE_UNIT_ID = 9          # 七年级 1.1，库里唯一有成套选择题的小节
CHOICE_COUNT = 5
CHOICE_RATIO = {'easy': 3, 'medium': 2}
CHOICE_POINTS = Decimal('10')
OPERATION_POINTS = Decimal('10')
TIME_LIMIT = 30

STUDENT_USERNAME = 'test_html_01'
STUDENT_PASSWORD = 'test123456'
STUDENT_NAME = '测试学生'
# 库里有 (grade, class_num, student_number) 非空约束，测试号固定放 7 年级 1 班 99 号
STUDENT_CLASS = '1'
STUDENT_NUMBER = '99'

apply = '--yes' in os.environ.get('WB_ARGS', '')


def load_case():
    meta = json.loads((HTML_CASE / '题目.json').read_text(encoding='utf-8'))
    template = HTML_CASE / meta['template']
    first_line = meta['text'].splitlines()[0].strip()
    return meta, template, first_line


def login():
    resp = requests.post(
        f'{BASE}/api/auth/login/',
        json={'username': TEACHER[0], 'password': TEACHER[1]}, timeout=10,
    )
    resp.raise_for_status()
    return resp.json()['token']


def ensure_html_question(token):
    meta, template, first_line = load_case()
    exist = OperationQuestion.objects.filter(
        kind=OperationQuestion.KIND_HTML_PROGRAMMING, text__startswith=first_line,
    ).first()
    print(f'  HTML 题：{"已存在 id=%s，跳过" % exist.id if exist else "新建（%s）" % template.name}')
    if exist or not apply:
        return exist

    unit = Unit.objects.get(pk=22)   # 七年级 3.3 网站的制作与美化
    payload = {
        'unit': unit.name,
        'grade': unit.grade,
        'text': meta['text'],
        'answers': meta['answers'],
        'assets': meta['assets'],
        'desktop_folder': meta['desktop_folder'],
        'open_hint': meta['open_hint'],
        'difficulty': meta['difficulty'],
        'category': meta['category'],
        'score': meta['score'],
        'explanation': '',
    }
    files = {
        'template': (template.name, template.read_bytes(), 'text/html'),
    }
    data = {'metadata': json.dumps(payload, ensure_ascii=False)}
    resp = requests.post(
        f'{BASE}/api/admin/info/operation-questions/create/',
        headers={'Authorization': f'Token {token}'},
        data=data, files=files, timeout=20,
    )
    if resp.status_code != 201:
        raise SystemExit(f'建 HTML 题失败 {resp.status_code}: {resp.text}')
    body = resp.json()
    print(f'    建好 id={body["id"]}，空位 {len(body.get("blanks") or [])} 个')
    return OperationQuestion.objects.get(pk=body['id'])


def ensure_quiz(token, html_question):
    exist = QuizSession.objects.filter(title=QUIZ_TITLE, archived_at__isnull=True).first()
    print(f'  小测：{"已存在 id=%s（%s）" % (exist.id, exist.status) if exist else "新建并发布"}')
    if exist or not apply:
        return exist

    resp = requests.post(
        f'{BASE}/api/admin/info/sessions/create/',
        headers={'Authorization': f'Token {token}'},
        json={
            'title': QUIZ_TITLE,
            'units': [CHOICE_UNIT_ID],
            'num_questions': CHOICE_COUNT,
            'operation_questions': [html_question.id],
            'difficulty_ratio': CHOICE_RATIO,
            'choice_points': str(CHOICE_POINTS),
            'operation_points': str(OPERATION_POINTS),
            'time_limit': TIME_LIMIT,
            'visible_grades': ['七年级'],
            'visible_classes': [],
            'is_visible': True,
            'hex_enabled': False,
        },
        timeout=20,
    )
    if resp.status_code != 201:
        raise SystemExit(f'建小测失败 {resp.status_code}: {resp.text}')
    body = resp.json()
    print(f'    建好 id={body["id"]}，状态 {body["status"]}，卷面 {body.get("paper_points")} 分')
    return QuizSession.objects.get(pk=body['id'])


def ensure_student():
    User = get_user_model()
    user = User.objects.filter(username=STUDENT_USERNAME).first()
    print(f'  学生：{"已存在 %s" % user.username if user else "新建 %s" % STUDENT_USERNAME}')
    if user or not apply:
        return user
    user = User(
        username=STUDENT_USERNAME, role='student', grade='七年级',
        display_name=STUDENT_NAME,
        class_num=STUDENT_CLASS, student_number=STUDENT_NUMBER,
    )
    user.set_password(STUDENT_PASSWORD)
    user.save()
    return user


def main():
    meta, template, _ = load_case()
    print(f'题库：{HTML_CASE.name}（{meta["title"]}）')
    print(f'模板：{template.relative_to(QUESTIONS_DIR)}')
    print('计划：')
    if apply:
        token = login()
    else:
        token = None
    html_question = ensure_html_question(token)
    if apply:
        quiz = ensure_quiz(token, html_question)
    else:
        ensure_quiz(token, html_question)
    ensure_student()

    if not apply:
        print('\n[DRY-RUN] 加 --yes 才会写入数据库')
        return

    print('\n完成：')
    print(f'  小测 id {quiz.id} · {quiz.title} · {quiz.status}')
    print(f'  学生登录：{BASE.replace("8080", "5173")}/login')
    print(f'  账号 {STUDENT_USERNAME} / {STUDENT_PASSWORD}（七年级）')


if __name__ == '__main__':
    main()
