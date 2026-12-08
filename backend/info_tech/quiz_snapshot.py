import random
import uuid

from .models import HexRedrawCoupon, Question

DISPLAY_LETTERS = ('A', 'B', 'C', 'D')
# 匹配题的选项数不固定，字母按需截取
OPTION_LETTERS = tuple('ABCDEFGHIJKLMNOPQRSTUVWXYZ')
CHOICE_SCORE_DEFAULT = 2
POINT_DECIMALS = 1

KIND_CHOICE = 'choice'


class SnapshotBuildError(ValueError):
    pass


def allocate_points(weights, total, decimals=POINT_DECIMALS):
    """把 total 按 weights 等比分配，保证各项之和恰好等于 total。

    考试分数必须自洽：20 分按 2:4:3:2 分到 4 道题，四舍五入后可能出现
    3.6+7.3+5.5+3.6=20.0 这种情况，也可能差 0.1，这里把差额补给权重最大的一项。
    """
    weights = [max(0.0, float(weight or 0)) for weight in weights]
    if not weights:
        return []
    total = round(float(total), decimals)
    weight_sum = sum(weights)
    if weight_sum <= 0:
        weights = [1.0] * len(weights)
        weight_sum = float(len(weights))
    allocated = [round(total * weight / weight_sum, decimals) for weight in weights]
    drift = round(total - sum(allocated), decimals)
    if drift:
        # 权重相同就补给最后一题，权重不同补给权重最大的一题
        target = max(range(len(weights)), key=lambda index: (weights[index], index))
        allocated[target] = round(allocated[target] + drift, decimals)
    return allocated


def choice_item_points(session, count):
    """选择题每题的卷面分。

    设了 choice_points 就等权平分；没设时返回 None，由调用方沿用题库分值
    （题库选择题分值一致，等价于旧的「按题数等权」口径）。
    """
    if count <= 0:
        return None
    total = float(getattr(session, 'choice_points', 0) or 0)
    if total <= 0:
        return None
    return allocate_points([1] * count, total)


def operation_item_points(session, questions):
    """操作题每题的卷面分：题库分值当权重，等比缩放到 operation_points。

    没设 operation_points 时返回题库原分值，保持旧行为。
    """
    if not questions:
        return []
    weights = [float(question.score or 0) for question in questions]
    total = float(getattr(session, 'operation_points', 0) or 0)
    if total <= 0:
        return [round(weight, POINT_DECIMALS) for weight in weights]
    return allocate_points(weights, total)


def paper_points_preview(session, *, choice_count=0, operation_questions=()):
    """组卷弹窗预览用：不抽题，只按当前配置估算卷面满分。"""
    choice_total = float(getattr(session, 'choice_points', 0) or 0)
    if choice_count <= 0:
        choice_total = 0.0
    elif choice_total <= 0:
        choice_total = round(choice_count * CHOICE_SCORE_DEFAULT, POINT_DECIMALS)

    operation_total = float(getattr(session, 'operation_points', 0) or 0)
    if not operation_questions:
        operation_total = 0.0
    elif operation_total <= 0:
        operation_total = round(
            sum(float(question.score or 0) for question in operation_questions), POINT_DECIMALS,
        )
    return round(choice_total + operation_total, POINT_DECIMALS)


def _question_options(question):
    return {
        'A': question.option_a,
        'B': question.option_b,
        'C': question.option_c,
        'D': question.option_d,
    }


def snapshot_question(question, position, rng):
    """单选题快照。

    schema v2 起每题都带 kind / score；hex 换题（hex_swaps）也复用本函数，
    所以这里必须自带这两个字段，否则换进来的题在判分时会被当成操作题。
    """
    if question.answer.upper() not in DISPLAY_LETTERS:
        raise SnapshotBuildError(f'题目 {question.pk} 的正确答案不是 A-D')
    source_order = list(DISPLAY_LETTERS)
    rng.shuffle(source_order)
    source_options = _question_options(question)
    displayed_options = {
        display_letter: source_options[source_letter]
        for display_letter, source_letter in zip(DISPLAY_LETTERS, source_order)
    }
    correct_index = source_order.index(question.answer.upper())
    return {
        'item_id': str(uuid.uuid4()),
        'source_question_id': question.pk,
        'position': position,
        'kind': KIND_CHOICE,
        'text': question.text,
        'category': question.category,
        'difficulty': question.difficulty,
        'score': question.score or CHOICE_SCORE_DEFAULT,
        'options': displayed_options,
        'correct_option': DISPLAY_LETTERS[correct_index],
        'explanation': question.explanation,
    }


def _operation_base(question, position):
    return {
        'item_id': str(uuid.uuid4()),
        'source_question_id': question.pk,
        'position': position,
        'kind': question.kind,
        'text': question.text,
        'category': question.category,
        'difficulty': question.difficulty,
        'score': question.score,
        'explanation': question.explanation,
    }


def _shuffled_display(count, rng):
    """返回「展示位置 -> 原始下标」的排列，并尽量保证不恰好等于原顺序。"""
    order = list(range(count))
    rng.shuffle(order)
    if count > 1 and order == list(range(count)):
        order = order[1:] + order[:1]
    return order


def _snapshot_single_choice(question, position, rng):
    """场景包里的单选小题。结构对齐选择题（options 字母映射 + correct_option），
    这样判分和学生端渲染都能直接复用选择题那套。"""
    payload = question.payload_json or {}
    answer_json = question.answer_json or {}
    options = list(payload.get('options') or [])
    correct = answer_json.get('correct')
    if len(options) < 2:
        raise SnapshotBuildError(f'操作题 {question.pk} 的选项少于两个')
    if not isinstance(correct, int) or not 0 <= correct < len(options):
        raise SnapshotBuildError(f'操作题 {question.pk} 的单选题答案越界')

    letters = OPTION_LETTERS[:len(options)]
    order = _shuffled_display(len(options), rng)
    displayed = {letters[slot]: options[original] for slot, original in enumerate(order)}
    return {
        **_operation_base(question, position),
        'options': displayed,
        'correct_option': letters[order.index(correct)],
    }


def _snapshot_match(question, position, rng):
    payload = question.payload_json or {}
    answer_json = question.answer_json or {}
    left = list(payload.get('left') or [])
    right = list(payload.get('right') or [])
    mapping = list(answer_json.get('right_for_left') or [])
    if not left or len(mapping) != len(left):
        raise SnapshotBuildError(f'操作题 {question.pk} 的连线对数与左项数量不一致')
    if any(not isinstance(target, int) or not 0 <= target < len(right) for target in mapping):
        raise SnapshotBuildError(f'操作题 {question.pk} 的连线答案越界')

    displayed_right = []
    slot_of_right = {}
    for slot, original in enumerate(_shuffled_display(len(right), rng), start=1):
        displayed_right.append({'id': f'R{slot}', 'text': right[original]})
        slot_of_right[original] = f'R{slot}'
    displayed_left = [
        {'id': f'L{slot}', 'text': text} for slot, text in enumerate(left, start=1)
    ]
    answer = {
        f'L{slot}': slot_of_right[target] for slot, target in enumerate(mapping, start=1)
    }
    return {**_operation_base(question, position), 'left': displayed_left,
            'right': displayed_right, 'answer': answer}


def _snapshot_choice_match(question, position, rng):
    payload = question.payload_json or {}
    answer_json = question.answer_json or {}
    groups = list(payload.get('groups') or [])
    correct = list(answer_json.get('correct') or [])
    if not groups or len(correct) != len(groups):
        raise SnapshotBuildError(f'操作题 {question.pk} 的填空数量与答案数量不一致')

    displayed_groups = []
    answer = {}
    for index, group in enumerate(groups, start=1):
        options = list(group.get('options') or [])
        target = correct[index - 1]
        if not isinstance(target, int) or not 0 <= target < len(options):
            raise SnapshotBuildError(f'操作题 {question.pk} 第 {index} 空的答案越界')
        letters = OPTION_LETTERS[:len(options)]
        order = _shuffled_display(len(options), rng)
        displayed_groups.append({
            'id': f'G{index}',
            'stem': group.get('stem') or '',
            'options': [
                {'id': letters[slot], 'text': options[original]}
                for slot, original in enumerate(order)
            ],
        })
        # order 是「展示位置 -> 原下标」，反查正确选项被放到了第几个位置
        answer[f'G{index}'] = letters[order.index(target)]
    return {**_operation_base(question, position), 'groups': displayed_groups, 'answer': answer}


def _snapshot_order(question, position, rng):
    payload = question.payload_json or {}
    answer_json = question.answer_json or {}
    steps = list(payload.get('steps') or [])
    order = list(answer_json.get('order') or list(range(len(steps))))
    if len(steps) < 2 or len(order) != len(steps) or sorted(order) != list(range(len(steps))):
        raise SnapshotBuildError(f'操作题 {question.pk} 的排序答案不是完整排列')

    correct_steps = [steps[original] for original in order]
    # 打乱的是「正确步骤」的展示位置；answer 用展示后的 S 编号表达正确顺序
    display = _shuffled_display(len(correct_steps), rng)
    displayed_steps = [
        {'id': f'S{slot}', 'text': correct_steps[original]}
        for slot, original in enumerate(display, start=1)
    ]
    slot_of_correct = {original: f'S{slot}' for slot, original in enumerate(display, start=1)}
    answer = [slot_of_correct[original] for original in range(len(correct_steps))]
    return {**_operation_base(question, position), 'steps': displayed_steps, 'answer': answer}


def _snapshot_html_programming(question, position, rng):
    """HTML 编程题（PRD 2026-12-08）。

    快照只固化**版本 ID 与编译后的判定规则**，不复制模板字节：题库事后改模板
    不影响已开考的答卷，历史答卷仍按当时的规则判分。模板原件按 revision_id 取。
    """
    revision = question.html_revision
    if revision is None:
        raise SnapshotBuildError(f'操作题 {question.pk} 还没有上传 HTML 模板')
    rules = revision.rules_json or []
    if not rules:
        raise SnapshotBuildError(f'操作题 {question.pk} 的模板没有识别到任何空位')
    return {
        **_operation_base(question, position),
        'html_revision_id': revision.pk,
        'template_name': revision.template_name,
        'template_sha256': revision.template_sha256,
        'assets': list(revision.assets or []),
        'desktop_folder': revision.desktop_folder or '',
        'open_hint': revision.open_hint or '',
        'has_zip': bool(revision.asset_zip_bytes),
        # 逐空规则含 expected / locator，只在服务端使用，学生端白名单不会下发
        'blanks': [dict(rule) for rule in rules],
        'rules_version': revision.rules_version,
    }


OPERATION_SNAPSHOTTERS = {
    'single_choice': _snapshot_single_choice,
    'match': _snapshot_match,
    'choice_match': _snapshot_choice_match,
    'order': _snapshot_order,
    'html_programming': _snapshot_html_programming,
}


def snapshot_operation_question(question, position, rng):
    builder = OPERATION_SNAPSHOTTERS.get(question.kind)
    if not builder:
        raise SnapshotBuildError(f'操作题 {question.pk} 的类型 {question.kind} 不支持')
    return builder(question, position, rng)


def _select_choice_questions(session, unit_ids, rng):
    """按「小节 + 难度比例」随机抽题。num_questions 为 0 表示纯操作题小测。"""
    wanted = session.num_questions or 0
    if wanted <= 0:
        return []

    questions = list(Question.objects.filter(unit_id__in=unit_ids))
    if len(questions) < wanted:
        raise SnapshotBuildError(f'题库只有 {len(questions)} 题，无法生成 {wanted} 题的小测')

    grouped = {'easy': [], 'medium': [], 'hard': []}
    for question in questions:
        grouped.setdefault(question.difficulty, []).append(question)

    selected = []
    selected_ids = set()
    ratio = session.difficulty_ratio if isinstance(session.difficulty_ratio, dict) else {}
    for difficulty in ('easy', 'medium', 'hard'):
        raw_count = ratio.get(difficulty, 0)
        count = int(raw_count) if isinstance(raw_count, (int, float)) else 0
        pool = list(grouped.get(difficulty, ()))
        rng.shuffle(pool)
        for question in pool[:max(0, count)]:
            if question.pk not in selected_ids and len(selected) < wanted:
                selected.append(question)
                selected_ids.add(question.pk)

    if len(selected) < wanted:
        remaining = [q for q in questions if q.pk not in selected_ids]
        rng.shuffle(remaining)
        selected.extend(remaining[:wanted - len(selected)])

    if len(selected) != wanted:
        raise SnapshotBuildError('题库配置无法生成完整试卷')
    return selected


def _operation_groups(questions, rng):
    """按场景分组成"大题"，散题各自成组。

    同一场景的小题必须连在一起，所以不能对题目整体 shuffle：
    只打乱组之间，组内保持出题顺序。
    """
    buckets = {}
    solo = []
    for question in questions:
        if question.scenario_id:
            buckets.setdefault(question.scenario_id, []).append(question)
        else:
            solo.append(question)

    groups = []
    for rows in buckets.values():
        rows.sort(key=lambda item: item.pk)
        groups.append(rows)
    for question in solo:
        groups.append([question])
    rng.shuffle(groups)
    return groups


def build_quiz_snapshot(session, *, rng=None):
    """Create the immutable server-side paper for one student (schema v2).

    编号规则：选择题在前、操作题在后，position 从 1 连续。
    顺序打乱：选择题整卷乱序；操作题按场景分组乱序、组内保持出题顺序，
    且连线右列、匹配选项、排序初始顺序都对每个学生独立打乱，同一场不同学生无法互抄。
    """
    rng = rng or random.SystemRandom()
    unit_ids = list(session.units.values_list('pk', flat=True))

    choice_questions = _select_choice_questions(session, unit_ids, rng)
    operation_questions = list(
        session.operation_questions.select_related('scenario').order_by('id')
    ) if session.pk else []
    if not choice_questions and not operation_questions:
        raise SnapshotBuildError('这场小测没有题目，请检查选择题数量和操作题勾选')

    rng.shuffle(choice_questions)

    items = []
    position = 1
    choice_scores = choice_item_points(session, len(choice_questions))
    for index, question in enumerate(choice_questions):
        item = snapshot_question(question, position, rng)
        # points = 本题卷面分；score 保留题库原始分值，便于追溯
        item['points'] = (
            choice_scores[index] if choice_scores is not None
            else round(float(item['score']), POINT_DECIMALS)
        )
        items.append(item)
        position += 1

    # 操作题按题库分值等比缩放到 operation_points，先算好再按分组顺序下发
    operation_scores = operation_item_points(session, operation_questions)
    points_by_pk = {
        question.pk: operation_scores[index]
        for index, question in enumerate(operation_questions)
    }

    for group in _operation_groups(operation_questions, rng):
        scenario = group[0].scenario if group[0].scenario_id else None
        for offset, question in enumerate(group):
            item = snapshot_operation_question(question, position, rng)
            item['points'] = points_by_pk.get(question.pk, round(float(item['score']), POINT_DECIMALS))
            if scenario:
                item['scenario'] = {
                    'id': scenario.pk,
                    'name': scenario.name,
                    # 场景说明只在组首题下发，避免学生端重复展示
                    'intro': scenario.intro if offset == 0 else '',
                    'question_count': len(group),
                    'index': offset + 1,
                }
            items.append(item)
            position += 1

    return {
        'schema_version': 2,
        'unit_ids': unit_ids,
        'session_title': session.title,
        'question_count': len(items),
        'max_points': round(sum(item['points'] for item in items), POINT_DECIMALS),
        # 场景包里的 single_choice 属于操作题块，不能算进选择题总分
        'choice_points': round(
            sum(item['points'] for item in items if item['kind'] == KIND_CHOICE),
            POINT_DECIMALS,
        ),
        'operation_points': round(
            sum(item['points'] for item in items if item['kind'] != KIND_CHOICE),
            POINT_DECIMALS,
        ),
        'questions': items,
    }


def student_snapshot_questions(snapshot):
    """Explicit allow-list: never expose answers, mappings or explanations.

    v1 快照（没有 kind 字段）按 choice 处理，字段与旧行为一致。
    """
    payload = []
    for item in snapshot.get('questions', []):
        kind = item.get('kind', KIND_CHOICE)
        entry = {
            'item_id': item['item_id'],
            'position': item['position'],
            'kind': kind,
            'text': item['text'],
            'category': item.get('category', ''),
            # 学生端看到的是本题卷面分，points 缺失时退回题库分值（v1 快照）
            'score': item.get('points', item.get('score', CHOICE_SCORE_DEFAULT)),
        }
        if kind == KIND_CHOICE or kind == 'single_choice':
            entry['options'] = dict(item['options'])
        elif kind == 'match':
            entry['left'] = [dict(row) for row in item.get('left', [])]
            entry['right'] = [dict(row) for row in item.get('right', [])]
        elif kind == 'choice_match':
            entry['groups'] = [
                {
                    'id': group['id'],
                    'stem': group.get('stem', ''),
                    'options': [dict(option) for option in group.get('options', [])],
                }
                for group in item.get('groups', [])
            ]
        elif kind == 'order':
            entry['steps'] = [dict(row) for row in item.get('steps', [])]
        elif kind == 'html_programming':
            # 白名单只放题面与材料信息；expected / locator 是判分依据，绝不下发
            entry['blank_count'] = len(item.get('blanks') or [])
            entry['blanks'] = [
                {
                    'blank_id': rule.get('blank_id'),
                    'marker': rule.get('marker'),
                    'label': rule.get('label', ''),
                    'kind': rule.get('kind'),
                    'attribute': rule.get('attribute', ''),
                }
                for rule in item.get('blanks') or []
            ]
            entry['template_name'] = item.get('template_name', '')
            entry['assets'] = list(item.get('assets') or [])
            entry['desktop_folder'] = item.get('desktop_folder', '')
            entry['open_hint'] = item.get('open_hint', '')
            entry['has_zip'] = bool(item.get('has_zip'))
        if item.get('scenario'):
            entry['scenario'] = dict(item['scenario'])
        payload.append(entry)
    return payload


def result_payload(attempt):
    from .hex_cards import HEX_CARDS_BY_ID, card_payload
    from .hex_rewards import (
        CLASSMATE_REWARD, GOLD_REWARD, PERSONAL_REWARD, PURPLE_REWARD, result_rewards,
    )
    from .result_review import build_question_reviews

    snapshot = attempt.snapshot_json or {}
    answers = attempt.answers
    effects = attempt.hex_effects or {}
    protected_position = effects.get('protected_position')
    partial_credit_ids = set(effects.get('partial_credit_item_ids') or [])
    backup_hit_ids = set(effects.get('backup_hit_item_ids') or [])
    wrong_questions = []
    for item in snapshot.get('questions', []):
        # 操作题（连线/匹配/排序）的结果结构走 v2 判分（M4），这里只处理单选类，
        # 避免把连线的 answer 字典当成选项字母比较。
        if item.get('kind', KIND_CHOICE) not in (KIND_CHOICE, 'single_choice'):
            continue
        user_answer = answers.get(item['item_id'])
        correct_answer = item['correct_option']
        if user_answer == correct_answer:
            continue
        options = {
            letter: {
                'text': text,
                'is_user_answer': user_answer == letter,
                'is_correct_answer': correct_answer == letter,
            }
            for letter, text in item['options'].items()
        }
        wrong_questions.append({
            'item_id': item['item_id'],
            'question_id': item['item_id'],
            'text': item['text'],
            'user_answer': user_answer,
            'correct_answer': correct_answer,
            'is_correct': False,
            'explanation': item.get('explanation', ''),
            'options': options,
            'protected': protected_position is not None and item.get('position') == protected_position,
            'partial_credit': item['item_id'] in partial_credit_ids,
            'backup_hit': item['item_id'] in backup_hit_ids,
        })

    # 免死金牌救题号最前的一道错题：把它标出来，而不是从错题列表删掉——
    # 学生仍需要知道自己错在哪。旧记录（只豁免「仅错 1 题」）保留原判定。
    exempt_ids = set(effects.get('exempt_item_ids') or [])
    if not exempt_ids and attempt.hex_card == 'death_immunity' and len(wrong_questions) == 1:
        exempt_ids = {wrong_questions[0]['item_id']}
    rescued_ids = set(effects.get('rescued_item_ids') or [])
    for item in wrong_questions:
        item['exempted'] = item['item_id'] in exempt_ids
        if item['item_id'] in rescued_ids:
            item['rescued'] = True

    # 旧版已结算的跳题记录仍按原分母回看。
    legacy_skip = (attempt.total_count or 0) < len(snapshot.get('questions', []))
    skip_positions = set(effects.get('skip_positions') or []) if legacy_skip else set()
    if skip_positions:
        skipped_ids = {
            item['item_id'] for item in snapshot.get('questions', [])
            if item.get('position') in skip_positions
        }
        wrong_questions = [q for q in wrong_questions if q['item_id'] not in skipped_ids]

    hex_card = HEX_CARDS_BY_ID.get(attempt.hex_card or '')
    if hex_card and attempt.hex_card == 'skip_one' and skip_positions:
        hex_card = {**hex_card, 'effect': '指定一道题不计入总分'}
    rewards = result_rewards(attempt)
    return {
        'submission_id': attempt.pk,
        'attempt_id': attempt.pk,
        'quiz_title': snapshot.get('session_title') or attempt.session.title,
        'status': attempt.status,
        'score': attempt.score,
        'points': attempt.points,
        'max_points': attempt.max_points,
        'correct_count': attempt.correct_count,
        'total_count': attempt.total_count,
        'submitted_at': attempt.submitted_at,
        'question_results': wrong_questions,
        # 逐题解析（含做对的题）：成绩页用它展示每个小项的对错与解析文字
        'question_reviews': build_question_reviews(snapshot, answers),
        'legacy_record': False,
        'analysis_available': True,
        'can_retry': attempt.session.status == attempt.session.STATUS_OPEN,
        'hex': {
            'card': card_payload(hex_card) if hex_card else None,
            'rarity': attempt.hex_rarity,
            'skip_positions': sorted(skip_positions),
            'protected_position': protected_position,
            'score_bonus': effects.get('score_bonus'),
            'full_score_awarded': attempt.hex_card == 'prism_perfect' and attempt.status == attempt.STATUS_SUBMITTED,
            'rescued_count': len(rescued_ids),
            'bonus_points': rewards.get(PERSONAL_REWARD),
            'purple_bonus_points': rewards.get(PURPLE_REWARD),
            'gold_bonus_points': rewards.get(GOLD_REWARD),
            'classmate_points': rewards.get(CLASSMATE_REWARD),
            'redraw_coupon_awarded': attempt.hex_card == 'redraw_coupon'
            and HexRedrawCoupon.objects.filter(awarded_attempt=attempt).exists(),
            # 金色「幸运数字」：抽卡时定下的数字，成绩页原样显示
            'lucky_number': (effects.get('params') or {}).get('lucky_number'),
        },
    }
