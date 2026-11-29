"""操作题导入与校验。

原始题库（如结业复习的 questions.js）里同一类题有多种答案写法：
  - 连线：answer 可能是右侧文本数组、右侧下标数组，或 {right_for_left: [...]}
  - 排序：answer 可能是 "C → A → B → D" 字符串、字母数组、下标数组、步骤文本数组
  - 匹配：matchGroups[].correctIdx

这里统一压成契约文档里的"作者态"下标结构，写库前再校验一次，
避免出现"学生连对了却判错"。契约见 docs/prd/quiz-snapshot-v2.md。
"""

from .models import OperationQuestion

LETTERS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'

KIND_ALIASES = {
    'single_choice': OperationQuestion.KIND_SINGLE_CHOICE,
    'singlechoice': OperationQuestion.KIND_SINGLE_CHOICE,
    'single': OperationQuestion.KIND_SINGLE_CHOICE,
    'choice': OperationQuestion.KIND_SINGLE_CHOICE,
    '单选': OperationQuestion.KIND_SINGLE_CHOICE,
    'match': OperationQuestion.KIND_MATCH,
    'matching': OperationQuestion.KIND_MATCH,
    '连线': OperationQuestion.KIND_MATCH,
    'choice_match': OperationQuestion.KIND_CHOICE_MATCH,
    'choicematch': OperationQuestion.KIND_CHOICE_MATCH,
    'choiceMatch': OperationQuestion.KIND_CHOICE_MATCH,
    '匹配': OperationQuestion.KIND_CHOICE_MATCH,
    'order': OperationQuestion.KIND_ORDER,
    'ordering': OperationQuestion.KIND_ORDER,
    '排序': OperationQuestion.KIND_ORDER,
}


class OperationImportError(ValueError):
    pass


def _as_text_list(values, field):
    if not isinstance(values, (list, tuple)) or not values:
        raise OperationImportError(f'{field} 不能为空')
    texts = [str(value).strip() for value in values]
    if any(not text for text in texts):
        raise OperationImportError(f'{field} 存在空内容')
    if len(set(texts)) != len(texts):
        raise OperationImportError(f'{field} 存在重复内容，学生无法区分')
    return texts


def _right_index(value, right, position):
    """把右侧文本 / 字母 / 下标统一成下标。"""
    if isinstance(value, bool):
        raise OperationImportError(f'第 {position} 个答案格式不正确')
    if isinstance(value, int):
        if not 0 <= value < len(right):
            raise OperationImportError(f'第 {position} 个答案下标越界')
        return value
    text = str(value).strip()
    if text in right:
        return right.index(text)
    letter = text[:1].upper()
    if letter in LETTERS and LETTERS.index(letter) < len(right):
        return LETTERS.index(letter)
    raise OperationImportError(f'第 {position} 个答案「{text[:20]}」不在右侧选项中')


def normalize_match(raw):
    left = _as_text_list(raw.get('leftItems') or (raw.get('payload') or {}).get('left'), '左项')
    right = _as_text_list(raw.get('rightItems') or (raw.get('payload') or {}).get('right'), '右项')
    if len(left) != len(right):
        raise OperationImportError(f'左右项数量不一致（{len(left)} vs {len(right)}）')
    answer = raw.get('answer')
    if isinstance(answer, dict):
        indexes = [int(value) for value in (answer.get('right_for_left') or [])]
    elif isinstance(answer, (list, tuple)):
        indexes = [_right_index(value, right, position) for position, value in enumerate(answer, start=1)]
    else:
        raise OperationImportError('连线题缺少答案')
    if len(indexes) != len(left):
        raise OperationImportError(f'答案数量 {len(indexes)} 与左项 {len(left)} 不一致')
    if len(set(indexes)) != len(indexes):
        raise OperationImportError('同一个右项被连了两次')
    return {'left': left, 'right': right}, {'right_for_left': indexes}


def normalize_choice_match(raw):
    groups_raw = raw.get('matchGroups') or (raw.get('payload') or {}).get('groups') or []
    if not groups_raw:
        raise OperationImportError('匹配题缺少分组')
    groups, correct = [], []
    for position, group in enumerate(groups_raw, start=1):
        stem = str(group.get('stem') or '').strip()
        options = _as_text_list(group.get('opts') or group.get('options'), f'第 {position} 组选项')
        if len(options) < 2:
            raise OperationImportError(f'第 {position} 组至少需要两个选项')
        index = group.get('correctIdx', group.get('correct'))
        if not isinstance(index, int) or not 0 <= index < len(options):
            raise OperationImportError(f'第 {position} 组正确答案越界')
        groups.append({'stem': stem, 'options': options})
        correct.append(index)
    return {'groups': groups}, {'correct': correct}


def _order_index(value, steps, position):
    if isinstance(value, bool):
        raise OperationImportError(f'第 {position} 个步骤格式不正确')
    if isinstance(value, int):
        if not 0 <= value < len(steps):
            raise OperationImportError(f'第 {position} 个步骤下标越界')
        return value
    text = str(value).strip()
    if text in steps:
        return steps.index(text)
    token = text.replace('.', '').replace('．', '').strip()
    if token and token[0].upper() in LETTERS:
        index = LETTERS.index(token[0].upper())
        if index < len(steps):
            return index
    raise OperationImportError(f'第 {position} 个步骤「{text[:20]}」无法识别')


def normalize_order(raw):
    steps = _as_text_list(raw.get('items') or (raw.get('payload') or {}).get('steps'), '步骤')
    answer = raw.get('answer')
    if isinstance(answer, str):
        tokens = [token.strip() for token in answer.replace('->', '→').split('→') if token.strip()]
    elif isinstance(answer, (list, tuple)):
        tokens = list(answer)
    else:
        raise OperationImportError('排序题缺少答案')
    order = [_order_index(token, steps, position) for position, token in enumerate(tokens, start=1)]
    if len(order) != len(steps):
        raise OperationImportError(f'答案有 {len(order)} 步，题目有 {len(steps)} 步')
    if sorted(order) != list(range(len(steps))):
        raise OperationImportError('答案不是完整排列（有重复或遗漏）')
    return {'steps': steps}, {'order': order}


def _choice_index(value, options, position):
    """把选项文本 / 字母 / 下标统一成下标。"""
    if isinstance(value, bool):
        raise OperationImportError(f'第 {position} 个答案格式不正确')
    if isinstance(value, int):
        if not 0 <= value < len(options):
            raise OperationImportError(f'第 {position} 个答案下标越界')
        return value
    text = str(value).strip()
    if text in options:
        return options.index(text)
    token = text.replace('.', '').replace('．', '').replace('、', '').strip()
    if token and token[0].upper() in LETTERS and LETTERS.index(token[0].upper()) < len(options):
        return LETTERS.index(token[0].upper())
    raise OperationImportError(f'第 {position} 个答案「{text[:20]}」不在选项中')


def normalize_single_choice(raw):
    payload = raw.get('payload') or {}
    raw_options = raw.get('options') or payload.get('options')
    options = _as_text_list(raw_options, '选项')
    if len(options) < 2:
        raise OperationImportError('单选题至少需要两个选项')
    answer = raw.get('answer')
    if isinstance(answer, dict):
        answer = answer.get('correct', answer.get('correct_option'))
    if answer is None:
        raise OperationImportError('单选题缺少答案')
    return {'options': options}, {'correct': _choice_index(answer, options, 1)}


def validate_operation(kind, payload, answer):
    """写库前的最后一道校验，返回 (payload, answer) 规范化结果。"""
    if kind == OperationQuestion.KIND_SINGLE_CHOICE:
        options = _as_text_list((payload or {}).get('options'), '选项')
        if len(options) < 2:
            raise OperationImportError('单选题至少需要两个选项')
        correct = (answer or {}).get('correct')
        if not isinstance(correct, int) or not 0 <= correct < len(options):
            raise OperationImportError('单选题正确答案越界')
        return {'options': options}, {'correct': correct}

    if kind == OperationQuestion.KIND_MATCH:
        left = _as_text_list((payload or {}).get('left'), '左项')
        right = _as_text_list((payload or {}).get('right'), '右项')
        indexes = list((answer or {}).get('right_for_left') or [])
        if len(left) != len(right):
            raise OperationImportError(f'左右项数量不一致（{len(left)} vs {len(right)}）')
        if len(indexes) != len(left) or sorted(indexes) != list(range(len(left))):
            raise OperationImportError('连线答案必须是每个右项恰好用一次的完整配对')
        return {'left': left, 'right': right}, {'right_for_left': [int(i) for i in indexes]}

    if kind == OperationQuestion.KIND_CHOICE_MATCH:
        groups = (payload or {}).get('groups') or []
        correct = list((answer or {}).get('correct') or [])
        if not groups:
            raise OperationImportError('匹配题缺少分组')
        if len(correct) != len(groups):
            raise OperationImportError(f'答案 {len(correct)} 项与分组 {len(groups)} 不一致')
        cleaned = []
        for position, (group, index) in enumerate(zip(groups, correct), start=1):
            options = _as_text_list(group.get('options'), f'第 {position} 组选项')
            if not isinstance(index, int) or not 0 <= index < len(options):
                raise OperationImportError(f'第 {position} 组正确答案越界')
            cleaned.append({'stem': str(group.get('stem') or '').strip(), 'options': options})
        return {'groups': cleaned}, {'correct': [int(i) for i in correct]}

    if kind == OperationQuestion.KIND_ORDER:
        steps = _as_text_list((payload or {}).get('steps'), '步骤')
        order = list((answer or {}).get('order') or [])
        if len(order) != len(steps) or sorted(int(i) for i in order) != list(range(len(steps))):
            raise OperationImportError('排序答案必须是步骤的完整排列')
        return {'steps': steps}, {'order': [int(i) for i in order]}

    raise OperationImportError(f'未知题型：{kind}')


def normalize_question(raw):
    """把一题原始数据转成可直接写 OperationQuestion 的字段。"""
    raw_kind = str(raw.get('type') or raw.get('kind') or '').strip()
    kind = KIND_ALIASES.get(raw_kind) or KIND_ALIASES.get(raw_kind.lower())
    if not kind:
        raise OperationImportError(f'不支持的题型：{raw_kind}')

    if kind == OperationQuestion.KIND_SINGLE_CHOICE:
        payload, answer = normalize_single_choice(raw)
    elif kind == OperationQuestion.KIND_MATCH:
        payload, answer = normalize_match(raw)
    elif kind == OperationQuestion.KIND_CHOICE_MATCH:
        payload, answer = normalize_choice_match(raw)
    else:
        payload, answer = normalize_order(raw)

    payload, answer = validate_operation(kind, payload, answer)
    text = str(raw.get('question') or raw.get('text') or '').strip()
    if not text:
        raise OperationImportError('题干不能为空')

    score = raw.get('score')
    try:
        score = int(score) if score is not None else OperationQuestion.DEFAULT_SCORE[kind]
    except (TypeError, ValueError):
        score = OperationQuestion.DEFAULT_SCORE[kind]

    return {
        'kind': kind,
        'text': text,
        'payload_json': payload,
        'answer_json': answer,
        'score': max(1, score),
        'difficulty': raw.get('difficulty') or 'medium',
        'category': str(raw.get('category') or '').strip()[:100],
        'explanation': str(raw.get('explanation') or '').strip(),
    }
