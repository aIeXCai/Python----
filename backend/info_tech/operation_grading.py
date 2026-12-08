"""操作题逐小项判分。

口径见 docs/prd/quiz-snapshot-v2.md：
- 单题得分 = 本题卷面分 × 答对小项数 / 小项总数
- 连线：每一对是一个小项
- 匹配：每一个空是一个小项
- 排序：每一个位置是一个小项
- 场景包里的单选小题：整题算 1 个小项

学生答案结构（与快照 answer 同构）：
- 连线   {"L1": "R2", "L2": "R1"}
- 匹配   {"G1": "B", "G2": "A"}
- 排序   ["S2", "S1", "S3"]（按学生排列顺序）
- 单选   "B"
"""

KIND_CHOICE = 'choice'
KIND_SINGLE_CHOICE = 'single_choice'
KIND_MATCH = 'match'
KIND_CHOICE_MATCH = 'choice_match'
KIND_ORDER = 'order'
KIND_HTML_PROGRAMMING = 'html_programming'


def subitem_count(item):
    """本题共有多少个小项。"""
    kind = item.get('kind', KIND_CHOICE)
    if kind == KIND_SINGLE_CHOICE:
        return 1
    if kind == KIND_MATCH:
        return len(item.get('answer') or {})
    if kind == KIND_CHOICE_MATCH:
        return len(item.get('answer') or {})
    if kind == KIND_ORDER:
        return len(item.get('answer') or [])
    if kind == KIND_HTML_PROGRAMMING:
        return len(item.get('blanks') or [])
    return 0


def grade_operation_item(item, answer):
    """返回 (答对小项数, 小项总数)。"""
    kind = item.get('kind', KIND_CHOICE)
    if kind == KIND_SINGLE_CHOICE:
        return (1 if answer == item.get('correct_option') else 0), 1

    if kind in (KIND_MATCH, KIND_CHOICE_MATCH):
        correct = item.get('answer') or {}
        picked = answer if isinstance(answer, dict) else {}
        hit = sum(1 for key, value in correct.items() if picked.get(key) == value)
        return hit, len(correct)

    if kind == KIND_ORDER:
        correct = item.get('answer') or []
        picked = answer if isinstance(answer, list) else []
        if len(picked) != len(correct):
            return 0, len(correct)
        # 位置对才算；学生交的是 S 编号序列
        hit = sum(1 for index, value in enumerate(correct) if picked[index] == value)
        return hit, len(correct)

    if kind == KIND_HTML_PROGRAMMING:
        # 逐空结果在上传时由服务端算好，这里只认快照里存在的 blank_id，
        # 客户端自己塞进来的条目一律不计分。
        rules = item.get('blanks') or []
        total = len(rules)
        if not total:
            return 0, 0
        valid = {rule.get('blank_id') for rule in rules}
        rows = answer.get('blanks') if isinstance(answer, dict) else None
        if not isinstance(rows, list):
            return 0, total
        hit = sum(
            1 for row in rows
            if isinstance(row, dict) and row.get('ok') and row.get('blank_id') in valid
        )
        return min(hit, total), total

    return 0, 0


def answer_ratio(item, answer):
    """单题得分率 0.0~1.0。选择题走 correct_option，操作题按小项。"""
    if item.get('kind', KIND_CHOICE) == KIND_CHOICE:
        return 1.0 if answer == item.get('correct_option') else 0.0
    hit, total = grade_operation_item(item, answer)
    return (hit / total) if total else 0.0


def earned_points(item, answer):
    """单题卷面得分，保留 2 位小数。"""
    points = float(item.get('points', item.get('score', 0)) or 0)
    return round(points * answer_ratio(item, answer), 2)
