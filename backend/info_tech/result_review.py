"""交卷后的逐题解析。

成绩页要回答三个问题：这题对没对、每个小项错在哪、为什么。快照里已经存了
正确答案（`answer` / `correct_option`）和 `explanation`，这里把它们整理成
「一行一个对照」的结构，前端不需要再理解题型细节。

行结构（rows）：
    {'label': '第 1 空 / 左项 / 选项', 'your': '你的答案', 'correct': '正确答案', 'ok': bool}

口径与 operation_grading 保持一致：连线一对、匹配一空、排序一位各算一个小项。
"""

from .operation_grading import (
    KIND_CHOICE,
    KIND_CHOICE_MATCH,
    KIND_HTML_PROGRAMMING,
    KIND_MATCH,
    KIND_ORDER,
    KIND_SINGLE_CHOICE,
    answer_ratio,
)

EMPTY = '未作答'


def _points_of(item):
    return float(item.get('points', item.get('score', 0)) or 0)


def _choice_rows(item, answer):
    rows = []
    options = item.get('options') or {}
    correct = item.get('correct_option')
    picked = answer if isinstance(answer, str) else ''
    for letter, text in options.items():
        rows.append({
            'label': f'{letter}. {text}',
            'your': letter if picked == letter else '',
            'correct': letter if correct == letter else '',
            # 选择题只有「选对」算对；没选中的干扰项不该打叉
            'ok': letter == correct,
            'picked': letter == picked,
        })
    return rows


def _match_rows(item, answer):
    picked = answer if isinstance(answer, dict) else {}
    right_text = {row['id']: row['text'] for row in item.get('right', [])}
    correct = item.get('answer') or {}
    rows = []
    for left in item.get('left', []):
        target = correct.get(left['id'])
        yours = picked.get(left['id'])
        rows.append({
            'label': left.get('text', ''),
            'your': right_text.get(yours, EMPTY) if yours else EMPTY,
            'correct': right_text.get(target, EMPTY),
            'ok': bool(yours) and yours == target,
            # 连线每一对都是必答项，空了就是错，不区分"没选"
            'picked': True,
        })
    return rows


def _choice_match_rows(item, answer):
    picked = answer if isinstance(answer, dict) else {}
    correct = item.get('answer') or {}
    rows = []
    for index, group in enumerate(item.get('groups', []), start=1):
        texts = {option['id']: option['text'] for option in group.get('options', [])}
        target = correct.get(group['id'])
        yours = picked.get(group['id'])
        rows.append({
            'label': group.get('stem') or f'第 {index} 空',
            'your': texts.get(yours, EMPTY) if yours else EMPTY,
            'correct': texts.get(target, EMPTY),
            'ok': bool(yours) and yours == target,
            'picked': True,
        })
    return rows


def _order_rows(item, answer):
    picked = answer if isinstance(answer, list) else []
    steps = {row['id']: row['text'] for row in item.get('steps', [])}
    correct = item.get('answer') or []
    rows = []
    for index, step_id in enumerate(correct, start=1):
        yours = picked[index - 1] if len(picked) >= index else None
        rows.append({
            'label': f'第 {index} 步',
            'your': steps.get(yours, EMPTY) if yours else EMPTY,
            'correct': steps.get(step_id, EMPTY),
            'ok': bool(yours) and yours == step_id,
            'picked': True,
        })
    return rows


def _html_rows(item, answer):
    """HTML 编程题的逐空对照：一空一行，附未命中原因。

    实际值和判定都在上传时算好并写进了摘要，这里只做展示整理，
    不回读学生文件，所以教师翻历史答卷也不会去解压二进制。
    """
    rows = answer.get('blanks') if isinstance(answer, dict) else None
    by_blank = {
        row.get('blank_id'): row for row in (rows or []) if isinstance(row, dict)
    }
    result = []
    for rule in item.get('blanks') or []:
        hit = by_blank.get(rule.get('blank_id')) or {}
        ok = bool(hit.get('ok'))
        result.append({
            'label': f"{rule.get('marker', '')} {rule.get('label') or ''}".strip(),
            'your': (hit.get('actual') or '').strip() or EMPTY,
            'correct': (rule.get('expected') or '').strip() or EMPTY,
            'ok': ok,
            'picked': True,
            # 只有没命中的空才需要给原因，命中的空不必解释
            'reason': '' if ok else (hit.get('reason') or ''),
        })
    return result


ROW_BUILDERS = {
    KIND_CHOICE: _choice_rows,
    KIND_SINGLE_CHOICE: _choice_rows,
    KIND_MATCH: _match_rows,
    KIND_CHOICE_MATCH: _choice_match_rows,
    KIND_ORDER: _order_rows,
    KIND_HTML_PROGRAMMING: _html_rows,
}


def review_item(item, answer):
    """单题的解析结构。"""
    kind = item.get('kind', KIND_CHOICE)
    points = _points_of(item)
    ratio = answer_ratio(item, answer)
    builder = ROW_BUILDERS.get(kind)
    return {
        'item_id': item['item_id'],
        'position': item['position'],
        'kind': kind,
        'text': item.get('text', ''),
        'scenario': item.get('scenario'),
        'points': round(points, 1),
        'earned': round(points * ratio, 2),
        'ratio': round(ratio, 3),
        'is_correct': ratio >= 1,
        'explanation': item.get('explanation', ''),
        'user_answer': answer if answer not in (None, '') else None,
        'correct_answer': item.get('answer', item.get('correct_option')),
        'rows': builder(item, answer) if builder else [],
    }


def _fallback_explanation(item):
    """快照里的解析是空的时候，回落到题库当前解析。

    快照不可变是为了判分，解析不参与判分：题库事后补了讲解，老记录也应该看得到。
    """
    question_id = item.get('source_question_id')
    if not question_id:
        return ''
    from .models import OperationQuestion, Question

    model = Question if item.get('kind', KIND_CHOICE) == KIND_CHOICE else OperationQuestion
    return (
        model.objects.filter(pk=question_id)
        .values_list('explanation', flat=True)
        .first()
        or ''
    )


def build_question_reviews(snapshot, answers, *, explanation_for_correct=False):
    """按 position 顺序给出整卷逐题解析（含做对的题）。

    做对的题默认不带解析：学生端复习只看错题就够了，全对的题再挂一段讲解只是噪音。
    教师端「看答卷」要备课/讲评，传 `explanation_for_correct=True` 保留全部解析。
    隐藏时给 `explanation_hidden=True`，前端据此不显示「题库还没写解析」的兜底文案。
    """
    answers = answers or {}
    reviews = []
    for item in (snapshot or {}).get('questions', []):
        review = review_item(item, answers.get(item['item_id']))
        if review['is_correct'] and not explanation_for_correct:
            review['explanation'] = ''
            review['explanation_hidden'] = True
        else:
            if not review['explanation']:
                review['explanation'] = _fallback_explanation(item)
            review['explanation_hidden'] = False
        reviews.append(review)
    reviews.sort(key=lambda row: row.get('position') or 0)
    return reviews
