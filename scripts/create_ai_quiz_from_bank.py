"""从题库 JSON 建 AI 单元、导入选择题、创建并发布 AI 小测（以 2.3 为例）。

用法（在 backend 目录下执行）：
    python ../scripts/create_ai_quiz_from_bank.py            # 只打印计划（dry-run）
    WB_ARGS=--yes python ../scripts/create_ai_quiz_from_bank.py   # 真正落库

改版时只改下面这几个常量：JSON_PATH / PARENT_NAME / UNIT_NAME / QUIZ_TITLE /
TIME_LIMIT，难度配比会自动按 JSON 里的 difficulty 统计。

幂等：单元/小节按名称复用；小节下已有题目时不再重复导入；已存在同名小测时跳过创建。
"""

import json
import os
import sys
from pathlib import Path
from decimal import Decimal

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / 'backend'))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'school_platform.settings')

import django  # noqa: E402

django.setup()

from django.contrib.auth import get_user_model  # noqa: E402
from django.db import transaction  # noqa: E402

from ai_courses.models import (  # noqa: E402
    AIChoiceQuestion, AIQuizSession, AUDIENCE_GRADE_ALL,
)
from ai_courses.question_bank.services import create_unit, import_choice_questions  # noqa: E402
from ai_courses.quizzes.services import create_quiz, publish_quiz  # noqa: E402

JSON_PATH = (
    PROJECT_ROOT / 'problems/ai/choice/'
    '七年级_第二单元_2.3读懂流程图中的顺序分支和循环_20题.json'
)
GRADE = '七年级'
PARENT_NAME = '2. 顺序、分支与循环'
UNIT_NAME = '2.3 读懂流程图中的顺序分支和循环'
QUIZ_TITLE = '2.3 读懂流程图中的顺序分支和循环'
TIME_LIMIT = 25
POINTS = Decimal('100.0')

apply = '--yes' in os.environ.get('WB_ARGS', '')

# 建单元/建小测都要记「谁操作的」。优先用约定的 alex，换机器或换库时退回
# 第一个管理员 / 教师账号，避免脚本在别人的库上直接崩掉。
User = get_user_model()
actor = (
    User.objects.filter(username='alex').first()
    or User.objects.filter(is_superuser=True).order_by('id').first()
    or User.objects.filter(role='teacher').order_by('id').first()
)
if actor is None:
    raise SystemExit('库里没有任何账号可以当操作人，先创建教师账号再跑。')
with open(JSON_PATH, encoding='utf-8') as fh:
    questions = json.load(fh)
from collections import Counter
ratio_counts = Counter(q['difficulty'] for q in questions)
ratio = {'easy': ratio_counts['easy'], 'medium': ratio_counts['medium'], 'hard': ratio_counts['hard']}
print(f'题库文件 {len(questions)} 题，难度分布 {dict(ratio_counts)}')

from ai_courses.models import AIUnit
parent = AIUnit.objects.filter(grade=GRADE, parent__isnull=True, name=PARENT_NAME).first()
unit = AIUnit.objects.filter(grade=GRADE, parent=parent, name=UNIT_NAME).first() if parent else \
    AIUnit.objects.filter(grade=GRADE, name=UNIT_NAME).first()
existing = AIChoiceQuestion.objects.filter(unit=unit).count() if unit else 0
quiz = AIQuizSession.objects.filter(title=QUIZ_TITLE, archived_at__isnull=True).first()

print('计划：')
print(f'  大单元 {PARENT_NAME}: {"已存在 id=%s" % parent.id if parent else "新建"}')
print(f'  小节 {UNIT_NAME}: {"已存在 id=%s（%s 题）" % (unit.id, existing) if unit else "新建"}')
print(f'  导入题目: {"跳过（已有题目）" if existing else "%d 题" % len(questions)}')
print(f'  小测 {QUIZ_TITLE}: {"已存在 id=%s（%s）跳过" % (quiz.id, quiz.status) if quiz else "新建并发布"}')

if not apply:
    print('\n[DRY-RUN] 加 --yes 才会写入数据库')
    raise SystemExit(0)

with transaction.atomic():
    if parent is None:
        parent = create_unit(actor=actor, values={'grade': GRADE, 'name': PARENT_NAME, 'order': 2})
        print('创建大单元', parent.id)
    if unit is None:
        unit = create_unit(actor=actor, values={
            'grade': GRADE, 'parent': parent.id, 'name': UNIT_NAME, 'order': 3,
        })
        print('创建小节', unit.id)
    if not existing:
        import_choice_questions(actor=actor, unit_id=unit.id, questions=questions)
        print('导入题目完成，当前小节题目数', AIChoiceQuestion.objects.filter(unit=unit).count())
    if quiz is None:
        quiz = create_quiz(actor=actor, values={
            'title': QUIZ_TITLE,
            'content_grade': GRADE,
            'choice_unit_ids': [unit.id],
            'choice_question_count': len(questions),
            'choice_difficulty_ratio': ratio,
            'choice_points': POINTS,
            'time_limit': TIME_LIMIT,
            'programming_items': [],
            'audience': [{'scope_type': AUDIENCE_GRADE_ALL, 'grade': GRADE}],
        })
        print('创建小测', quiz.id, '版本', quiz.management_version)
        publish_quiz(actor=actor, session_id=quiz.id, expected_version=quiz.management_version)
        quiz.refresh_from_db()
        print('发布完成 status=', quiz.status, 'blueprint_version=', quiz.blueprint_version)
        print('抽题数', len(quiz.blueprint_json.get('choice_pool', [])))
