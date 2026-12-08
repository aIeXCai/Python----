"""验收：用临时学生把「5 选择 + 1 HTML 编程」小测走一遍。

- 建临时学生并领 Token（不污染正式学生账号）
- 开始作答 → 检查快照里 6 道题、HTML 题 5 个空
- 取模板、上传「参考答案.html」→ 检查判分 5/5
- 交卷 → 取结果解析，打印逐空结果
- 无论成败都删掉临时学生和作答记录

用法：python scripts/verify_html_test_quiz.py [quiz_id]
"""

import os
import sys
import uuid
from pathlib import Path

import requests

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / 'backend'))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'school_platform.settings')

import django  # noqa: E402

django.setup()

from django.contrib.auth import get_user_model  # noqa: E402
from rest_framework.authtoken.models import Token  # noqa: E402

from info_tech.models import QuizSession  # noqa: E402

BASE = os.environ.get('WB_BASE', 'http://127.0.0.1:8080')
QUIZ_ID = int(sys.argv[1]) if len(sys.argv) > 1 else 49

REFERENCE = Path(
    '/Users/caijinbin/Desktop/白实/信息/教学/信息科技/信息科技题库/'
    '七年级/第三单元/操作题/01_走近中国非遗/参考答案.html'
)


def main():
    User = get_user_model()
    run_id = uuid.uuid4().hex[:6]
    student = User.objects.create_user(
        username=f'__verify_{run_id}', password='verify123',
        role='student', grade='七年级', class_num='99', student_number=run_id,
        display_name='验收临时学生',
    )
    token = Token.objects.create(user=student)
    h = {'Authorization': f'Token {token.key}'}

    session = QuizSession.objects.get(pk=QUIZ_ID)
    print(f'小测 {session.id} · {session.title} · {session.status} · 可见 {session.visible_grades}')
    try:
        r = requests.get(f'{BASE}/api/info/quizzes/', headers=h, timeout=10)
        r.raise_for_status()
        listed = r.json()
        rows = listed if isinstance(listed, list) else listed.get('results', listed)
        ids = [row.get('id') for row in rows]
        print(f'学生列表看到 {len(ids)} 场，包含本场：{QUIZ_ID in ids}')

        r = requests.post(f'{BASE}/api/info/quizzes/{QUIZ_ID}/attempt/', headers=h, timeout=15)
        r.raise_for_status()
        payload = r.json()
        attempt_id = payload.get('attempt_id')
        revision = payload.get('revision', 0)
        items = payload.get('questions') or payload.get('items') or []
        print(f'开始作答 attempt={attempt_id} revision={revision} 题目 {len(items)} 道')

        html_item = None
        for item in items:
            kind = item.get('kind', 'choice')
            blanks = item.get('blanks') or []
            print(f'  #{item.get("position")} {kind} item_id={item.get("item_id")} 空位={len(blanks)}')
            if kind == 'html_programming':
                html_item = item
        assert html_item, '快照里没有 HTML 编程题'
        assert len(html_item['blanks']) == 5, f'空位数不对：{len(html_item["blanks"])}'

        item_id = html_item['item_id']
        r = requests.get(
            f'{BASE}/api/info/quizzes/{QUIZ_ID}/attempt/html-files/{item_id}/'
            f'materials/template/?attempt_id={attempt_id}',
            headers=h, timeout=15,
        )
        print(f'取模板：{r.status_code} {r.headers.get("Content-Disposition")} {len(r.content)} 字节')

        answers = {
            item['item_id']: 'A' for item in items if item.get('kind', 'choice') == 'choice'
        }
        r = requests.put(
            f'{BASE}/api/info/quizzes/{QUIZ_ID}/attempt/answers/',
            headers=h, json={'attempt_id': attempt_id, 'revision': revision, 'answers': answers},
            timeout=15,
        )
        r.raise_for_status()
        revision = r.json().get('revision', revision)

        r = requests.post(
            f'{BASE}/api/info/quizzes/{QUIZ_ID}/attempt/html-files/{item_id}/',
            headers=h,
            data={'attempt_id': attempt_id, 'expected_file_version': 0},
            files={'file': ('index.html', REFERENCE.read_bytes(), 'text/html')},
            timeout=20,
        )
        if r.status_code != 200:
            raise SystemExit(f'上传失败 {r.status_code}: {r.text}')
        upload = r.json()
        print(f'上传参考答案：版本 {upload.get("file", {}).get("version")} '
              f'（{upload.get("file", {}).get("filename")}）')

        r = requests.post(
            f'{BASE}/api/info/quizzes/{QUIZ_ID}/attempt/submit/',
            headers=h, json={'attempt_id': attempt_id, 'revision': revision, 'answers': answers},
            timeout=15,
        )
        r.raise_for_status()
        sub = r.json()
        print(f'交卷：{sub.get("score")} 分 · 对 {sub.get("correct_count")}/{sub.get("total_count")}')

        r = requests.get(f'{BASE}/api/info/quizzes/{QUIZ_ID}/result/', headers=h, timeout=15)
        print(f'结果接口：{r.status_code}')
        if r.status_code == 200:
            result = r.json()
            Path('/tmp/quiz_result.json').write_text(__import__('json').dumps(result, ensure_ascii=False, indent=1))
            for group in result.get('question_results') or []:
                if group.get('kind') != 'html_programming':
                    continue
                print(f'  HTML 题：{group.get("earned")} / {group.get("points")} 分')
                for row in group.get('rows') or []:
                    print('   ', row.get('label'),
                          '对' if row.get('ok') else '错',
                          '| 你填', row.get('your'),
                          '| 应填', row.get('correct'),
                          '|', row.get('reason') or '')
    finally:
        student.delete()   # 级联删掉 attempt / upload
        print('已清理临时学生')


if __name__ == '__main__':
    main()
