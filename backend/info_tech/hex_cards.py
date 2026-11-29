"""信息科技小测「海克斯」卡池定义。

这里是卡池的唯一真相源：后端按它抽卡与结算，前端通过 /admin/info/hex/cards/ 拉取同一份定义。
新增卡时只需在这里追加一条，并保证前端 hexEffects.js 有对应效果实现。

PRD: docs/prd/2026-11-23-info-quiz-hextech-buff-prd.md（6.4 节为定稿）
"""

RARITY_GOLD = 'gold'
RARITY_PURPLE = 'purple'
RARITY_GRAY = 'gray'
RARITY_PRISMATIC = 'prismatic'

RARITY_ORDER = (RARITY_PRISMATIC, RARITY_PURPLE, RARITY_GOLD, RARITY_GRAY)
RARITY_LABELS = {
    RARITY_PRISMATIC: '彩色',
    RARITY_GOLD: '金色',
    RARITY_PURPLE: '紫色',
    RARITY_GRAY: '灰色',
}

# 彩色固定为 1%，灰色用剩余概率。
PRISMATIC_RATE = 1
NORMAL_RATE_TOTAL = 100 - PRISMATIC_RATE
DEFAULT_GOLD_RATE = 33
DEFAULT_PURPLE_RATE = 17

PRISMATIC_POINTS = {'prism_jackpot': 1000, 'prism_class_joy': 300}
PRISMATIC_FIVEFOLD_MULTIPLIER = 5
PRISMATIC_FIVEFOLD_CAP = 500
PRISMATIC_CLASSMATE_POINTS = 20
PRISMATIC_RESCUE_LIMIT = 3
PURPLE_POINTS = {'violet_gift': 120, 'easy_mastery': 160, 'elite_bounty': 100, 'self_improvement': 200}
EASY_MASTERY_MIN_QUESTIONS = 4
ELITE_BOUNTY_MIN_SCORE = 90
SELF_IMPROVEMENT_DELTA = 10
REDRAW_COUPON_DISCOUNT = 50
SWAP_CARDS = {'easy_shuffle', 'same_tier_swap', 'downgrade'}

# 预留：花费积分刷新一次海克斯。积分模块上线前该能力不可用。
HEX_REDRAW_COST = 100

# 各卡的生效层，用于分批上线与排查：
#   A = 纯前端表现，B = 需服务端派生信息，C = 结算生效，D = 需改写试卷快照
LAYER_FRONTEND = 'A'
LAYER_SERVER_PEEK = 'B'
LAYER_SETTLE = 'C'
LAYER_RESHAPE = 'D'


def _card(card_id, name, rarity, effect, layer, implemented, params=None):
    return {
        'id': card_id,
        'name': name,
        'rarity': rarity,
        'effect': effect,
        'layer': layer,
        'implemented': implemented,
        'params': params or {},
    }


# implemented=False 的卡仍在卡池定义里（老师端能看到、能禁用），但抽卡时不会被抽到，
# 避免学生抽到一张毫无效果的卡。随 M2/M3 实现推进逐个翻成 True。
HEX_CARDS = [
    _card('prism_jackpot', '千分大奖', RARITY_PRISMATIC,
          '完成小测，额外获得 1000 积分', LAYER_SETTLE, True),
    _card('prism_perfect', '满分通行证', RARITY_PRISMATIC,
          '完成小测，本次成绩按 100 分结算', LAYER_SETTLE, True),
    _card('prism_rescue', '奇迹逆转', RARITY_PRISMATIC,
          '自动挽救最多 3 道已答错的题', LAYER_SETTLE, True),
    _card('prism_fivefold', '五倍加奖', RARITY_PRISMATIC,
          '额外获得本次作答得分 ×5 的积分，最多 500 积分', LAYER_SETTLE, True),
    _card('prism_class_joy', '全班同喜', RARITY_PRISMATIC,
          '完成小测，你获得 300 积分，完成同场小测的其他同班同学各获得 20 积分', LAYER_SETTLE, True),

    # ── 金色 · 现有卡池 ───────────────────────────────────────────────────
    _card('death_immunity', '免死金牌', RARITY_GOLD,
          '错 1 题仍按满分结算', LAYER_SETTLE, True),
    _card('god_view', '上帝视角', RARITY_GOLD,
          '交卷前告知是否全对（限 1 次）', LAYER_SERVER_PEEK, False),
    _card('death_immunity_plus', '免死金牌·改', RARITY_GOLD,
          '错误超 3 题时醒目提醒（限 1 次）', LAYER_SERVER_PEEK, False),
    _card('barrage', '天降弹幕', RARITY_GOLD,
          '每 20 秒飘一道未答题的正确答案，最多 3 道', LAYER_SERVER_PEEK, False,
          {'max_reveal': 3}),
    _card('time_reverse', '时间倒流', RARITY_GOLD,
          '重做时题目与选项顺序保持不变', LAYER_RESHAPE, False),
    _card('blind_box', '盲盒题', RARITY_GOLD,
          '交卷前指定 5 题换成随机新题', LAYER_RESHAPE, False, {'swap_count': 5}),
    _card('lazy_pass', '躺平特权', RARITY_GOLD,
          '砍掉最后 3 道题，按剩余题数算分', LAYER_RESHAPE, False, {'skip_last': 3}),
    _card('twin_question', '双胞胎题', RARITY_GOLD,
          '指定 1 题，把另外 2 题改成与它一样', LAYER_RESHAPE, False, {'twin_count': 2}),
    _card('wrong_collector', '错题收藏家', RARITY_GOLD,
          '交卷后生成可复制的错题卡', LAYER_FRONTEND, True),
    _card('easy_only', '简单模式', RARITY_GOLD,
          '整卷替换为同范围的简单题', LAYER_RESHAPE, False),

    # ── 紫色 · 现有卡池 ───────────────────────────────────────────────────
    _card('gale', '疾风', RARITY_PURPLE,
          '剩余时间减半。结算取「原始分 ×1.5」与「原始分 +20」中的较高值，最高 100 分', LAYER_SETTLE, True,
          {'time_factor': 0.5, 'score_multiplier': 1.5, 'score_add': 20}),
    _card('lamp', '明灯', RARITY_PURPLE,
          '给两道题各排除一个错误选项', LAYER_SERVER_PEEK, True),
    _card('double_choice', '二选一', RARITY_PURPLE,
          '指定一题，排除两个错误选项', LAYER_SERVER_PEEK, True),
    _card('omniscient', '全知神瞳', RARITY_PURPLE,
          '查看一次已作答的题中有几道错题', LAYER_SERVER_PEEK, True),
    _card('red_alert', '红色警报', RARITY_PURPLE,
          '指出一道已答错的题，限用一次', LAYER_SERVER_PEEK, True),
    _card('double_insurance', '双选保险', RARITY_PURPLE,
          '最多给两道题各加一个备选答案，任一选项正确就拿该题满分', LAYER_SETTLE, True),
    _card('core_bet', '核心押注', RARITY_PURPLE,
          '押两道未答题，至少一道中题或难题。两题全对加 12 分', LAYER_SETTLE, True),
    _card('skip_one', '跳过一题', RARITY_PURPLE,
          '指定一道题，这道题按答对计分', LAYER_SETTLE, True, {'skip': 1}),
    _card('hard_hunter', '压轴猎手', RARITY_PURPLE,
          '每答对一道难题，额外加 6 分，最多加 12 分', LAYER_SETTLE, True),
    _card('partial_refund', '部分抵扣', RARITY_PURPLE,
          '最多两道已答错的题各拿回一半题分，最多加 10 分', LAYER_SETTLE, True),
    _card('violet_gift', '紫晶礼包', RARITY_PURPLE,
          '完成小测，额外获得 120 积分', LAYER_SETTLE, True),
    _card('easy_mastery', '基础全清', RARITY_PURPLE,
          '本卷易题全答对，额外获得 160 积分', LAYER_SETTLE, True),
    _card('elite_bounty', '精英悬赏', RARITY_PURPLE,
          '原始分达到 90，额外获得 100 积分', LAYER_SETTLE, True),
    _card('time_expansion', '时间扩容', RARITY_PURPLE,
          '答题时间多 40%，最多多 3 分钟', LAYER_SETTLE, True,
          {'time_bonus_ratio': 0.4, 'time_bonus_cap': 180}),
    _card('last_stand', '最后一搏', RARITY_PURPLE,
          '原倒计时归零时，自动续 90 秒', LAYER_SETTLE, True, {'extra_seconds': 90}),
    _card('easy_shuffle', '基础洗牌', RARITY_PURPLE,
          '作答前可选最多 3 道易题，换成备用易题', LAYER_RESHAPE, True),
    _card('same_tier_swap', '换题令', RARITY_PURPLE,
          '把一道题换成同难度的备用题', LAYER_RESHAPE, True),
    _card('downgrade', '降维挑战', RARITY_PURPLE,
          '把一道中题或难题换成易题，分值照旧', LAYER_RESHAPE, True),
    _card('self_improvement', '自我超越', RARITY_PURPLE,
          '比本场历史最高原始分高至少 10 分，额外获得 200 积分', LAYER_SETTLE, True),
    _card('redraw_coupon', '换运券', RARITY_PURPLE,
          '完成交卷获得一张券，下次积分换卡立减 50', LAYER_SETTLE, True),

    # ── 灰色 · 现有卡池 ───────────────────────────────────────────────────
    _card('freeze', '冰封千里', RARITY_GRAY,
          '每答一题冻结 2 秒', LAYER_FRONTEND, True, {'freeze_seconds': 2}),
    _card('scratchpad', '草稿纸', RARITY_GRAY,
          '右侧草稿区，重做不消失', LAYER_FRONTEND, True),
    _card('mark_doubt', '标注疑问', RARITY_GRAY,
          '给题目打星号，重做不消失', LAYER_FRONTEND, True),
    _card('blackout', '猝不及防', RARITY_GRAY,
          '每 20 秒黑屏 1 秒', LAYER_FRONTEND, True),
    _card('traditional', '鬼画符', RARITY_GRAY,
          '一半题目随机变繁体', LAYER_FRONTEND, True),
    _card('drift', '漂移', RARITY_GRAY,
          '选完选项后该题选项顺序被打乱', LAYER_FRONTEND, True),
    _card('three_submit', '三段提交', RARITY_GRAY,
          '提交按钮要点 3 次', LAYER_FRONTEND, True, {'clicks': 3}),
    _card('soup', '毒鸡汤', RARITY_GRAY,
          '每答一题弹鼓励语，点确定才能继续', LAYER_FRONTEND, True),
    _card('slow_start', '慢热', RARITY_GRAY,
          '每 5 题冷却 12 秒', LAYER_FRONTEND, True,
          {'every': 5, 'cooldown': 12}),
    _card('mirror', '镜像世界', RARITY_GRAY,
          '每 30 秒左右翻转 5 秒', LAYER_FRONTEND, True),
    _card('slip', '手滑', RARITY_GRAY,
          '点按钮后鼠标飞走', LAYER_FRONTEND, True),
    _card('reverse_luck', '反向欧气', RARITY_GRAY,
          '提交前先做 5 道算术题', LAYER_FRONTEND, True, {'questions': 5}),
    _card('wrong_shuffle', '错题洗牌', RARITY_GRAY,
          '当前题每 10 秒自动换一道新题', LAYER_RESHAPE, False,
          {'interval': 10, 'per_item_limit': 3, 'session_limit': 8}),
    _card('back_to_top', '回到起点', RARITY_GRAY,
          '每 5 秒自动跳回第 1 题', LAYER_FRONTEND, True, {'interval': 5}),
    _card('tiny_font', '小字诅咒', RARITY_GRAY,
          '未作答题逐渐缩小到 12px', LAYER_FRONTEND, True,
          {'interval': 10, 'min_px': 12}),
    _card('huge_font', '大字诅咒', RARITY_GRAY,
          '未作答题逐渐放大到 48px', LAYER_FRONTEND, True,
          {'interval': 15, 'max_px': 48}),
    _card('delayed_result', '延迟开奖', RARITY_GRAY,
          '提交后 25 秒才出成绩', LAYER_FRONTEND, True, {'delay': 25}),
    _card('question_sea', '题海无边', RARITY_GRAY,
          '加 5 题，答对每题 +4 分，总分封顶 100', LAYER_RESHAPE, False,
          {'extra': 5, 'bonus_per_question': 4}),
    _card('low_battery', '电量告急', RARITY_GRAY,
          '每 30 秒降低 10% 亮度，最低 20%', LAYER_FRONTEND, True,
          {'interval': 30, 'step': 10, 'floor': 20}),
    _card('gyro', '陀螺仪', RARITY_GRAY,
          '每 20 秒旋转 90 度持续 3 秒', LAYER_FRONTEND, True),
    _card('day_night', '昼夜交替', RARITY_GRAY,
          '每 20 秒亮暗主题切换', LAYER_FRONTEND, True),
    _card('font_roulette', '字体轮盘', RARITY_GRAY,
          '每题换一种字体', LAYER_FRONTEND, True),
    _card('buffering', '缓冲中', RARITY_GRAY,
          '每次切换题目转圈 5 秒，题号与翻页按钮同步锁定', LAYER_FRONTEND, True,
          {'cooldown': 5}),
]

HEX_CARDS_BY_ID = {card['id']: card for card in HEX_CARDS}
HEX_CARDS_BY_RARITY = {
    rarity: [card for card in HEX_CARDS if card['rarity'] == rarity]
    for rarity in RARITY_ORDER
}


def normalize_rates(gold_rate=None, purple_rate=None):
    """兼容金、紫曾经可配置到 100% 的历史场次。"""
    gold = DEFAULT_GOLD_RATE if gold_rate is None else int(gold_rate)
    purple = DEFAULT_PURPLE_RATE if purple_rate is None else int(purple_rate)
    gold = max(0, min(NORMAL_RATE_TOTAL, gold))
    purple = max(0, min(NORMAL_RATE_TOTAL - gold, purple))
    return {
        RARITY_PRISMATIC: PRISMATIC_RATE,
        RARITY_GOLD: gold,
        RARITY_PURPLE: purple,
        RARITY_GRAY: NORMAL_RATE_TOTAL - gold - purple,
    }


def drawable_cards(disabled_ids=()):
    """参与抽取的卡：已实现且未被本场禁用。"""
    disabled = {str(card_id) for card_id in (disabled_ids or [])}
    return [
        card for card in HEX_CARDS
        if card['implemented'] and card['id'] not in disabled
    ]


def card_payload(card):
    """给学生端/老师端的安全卡面（不含内部实现标记以外的敏感信息）。"""
    return {
        'id': card['id'],
        'name': card['name'],
        'rarity': card['rarity'],
        'effect': card['effect'],
        'params': dict(card['params']),
    }


def catalog_payload():
    """老师端卡池总览：含未实现的卡，便于提前禁用。"""
    return [
        {
            'id': card['id'],
            'name': card['name'],
            'rarity': card['rarity'],
            'rarity_label': RARITY_LABELS[card['rarity']],
            'effect': card['effect'],
            'implemented': card['implemented'],
            'params': dict(card['params']),
        }
        for card in HEX_CARDS
    ]
