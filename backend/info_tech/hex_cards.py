"""信息科技小测「海克斯」卡池定义。

这里是卡池的唯一真相源：后端按它抽卡与结算，前端通过 /admin/info/hex/cards/ 拉取同一份定义。
新增卡时只需在这里追加一条，并保证前端 hexEffects.js 有对应效果实现。

现行牌库：docs/prd/2026-11-25-info-quiz-hex-card-library.md
初版归档：docs/archive/prd/2026-11-23-info-quiz-hextech-buff-prd.md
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

# 金色三组分档（2026-11-25 定稿：很有用 55 / 有点用 35 / 完全鸡肋 10）。
# 先按 33% 抽中金色，再按这组权重重抽一次分组，最后在组内可用卡里等概率取一张。
GOLD_TIER_USEFUL = 'useful'
GOLD_TIER_SOSO = 'soso'
GOLD_TIER_MEH = 'meh'
GOLD_TIER_WEIGHTS = {
    GOLD_TIER_USEFUL: 55,
    GOLD_TIER_SOSO: 35,
    GOLD_TIER_MEH: 10,
}
GOLD_TIER_LABELS = {
    GOLD_TIER_USEFUL: '很有用',
    GOLD_TIER_SOSO: '有点用',
    GOLD_TIER_MEH: '完全鸡肋',
}

# 固定额度的金色积分卡；错题返分与双倍积分按作答结果算，换卡回礼在抽卡时即时返还。
GOLD_POINTS = {
    'pass_supply': 25,
    'eighty_catch': 45,
    'mid_hard_bounty': 35,
    'finish_medal': 50,
}
GOLD_REDRAW_GIFT_POINTS = 100
GOLD_WRONG_REFUND_PER = 5
GOLD_WRONG_REFUND_CAP = 25
GOLD_DOUBLE_POINTS_MULTIPLIER = 2
GOLD_DOUBLE_POINTS_CAP = 200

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
# 「时间静止」累计可暂停的秒数，可分段使用，用完即失效。
TIME_STOP_QUOTA = 120
SWAP_CARDS = {'easy_shuffle', 'same_tier_swap', 'downgrade', 'easy_swap_gold'}

# 预留：花费积分刷新一次海克斯。积分模块上线前该能力不可用。
HEX_REDRAW_COST = 100

# 各卡的生效层，用于分批上线与排查：
#   A = 纯前端表现，B = 需服务端派生信息，C = 结算生效，D = 需改写试卷快照
LAYER_FRONTEND = 'A'
LAYER_SERVER_PEEK = 'B'
LAYER_SETTLE = 'C'
LAYER_RESHAPE = 'D'


def _card(card_id, name, rarity, effect, layer, implemented, params=None, tier=None):
    return {
        'id': card_id,
        'name': name,
        'rarity': rarity,
        'effect': effect,
        'layer': layer,
        'implemented': implemented,
        'params': params or {},
        'tier': tier,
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

    # ── 金色 · 很有用（15 张，2026-11-25 定稿） ───────────────────────────
    _card('death_immunity', '免死金牌', RARITY_GOLD,
          '自动把一道已答错的题按答对计分', LAYER_SETTLE, True,
          tier=GOLD_TIER_USEFUL),
    _card('easy_buffer', '易题缓冲', RARITY_GOLD,
          '一道已答错的易题拿回一半题分，最多加 5 分', LAYER_SETTLE, True,
          {'credit_ratio': 0.5, 'cap_ratio': 0.05}, tier=GOLD_TIER_USEFUL),
    _card('last_question_bonus', '末题红利', RARITY_GOLD,
          '答对卷面最后一题，额外加 10 分', LAYER_SETTLE, True,
          {'bonus': 10}, tier=GOLD_TIER_USEFUL),
    _card('streak_bonus', '连对奖励', RARITY_GOLD,
          '连续答对 3 道题，额外加 5 分', LAYER_SETTLE, True,
          {'streak': 3, 'bonus': 5}, tier=GOLD_TIER_USEFUL),
    _card('pass_supply', '及格补给', RARITY_GOLD,
          '本次原始分达到 60，额外获得 25 积分', LAYER_SETTLE, True,
          {'threshold': 60, 'points': 25}, tier=GOLD_TIER_USEFUL),
    _card('eighty_catch', '八成到手', RARITY_GOLD,
          '本次原始分达到 80，额外获得 45 积分', LAYER_SETTLE, True,
          {'threshold': 80, 'points': 45}, tier=GOLD_TIER_USEFUL),
    _card('mid_hard_bounty', '中难赏金', RARITY_GOLD,
          '本卷答对至少一道中题或难题，额外获得 35 积分', LAYER_SETTLE, True,
          {'points': 35}, tier=GOLD_TIER_USEFUL),
    _card('wrong_refund', '错题返分', RARITY_GOLD,
          '每答错 1 题返还 5 积分，最多 25 积分', LAYER_SETTLE, True,
          {'per_wrong': GOLD_WRONG_REFUND_PER, 'cap': GOLD_WRONG_REFUND_CAP},
          tier=GOLD_TIER_USEFUL),
    _card('redraw_gift', '换卡回礼', RARITY_GOLD,
          '获得 1 次免费刷新机会，并立即返还 100 积分', LAYER_SETTLE, True,
          {'points': GOLD_REDRAW_GIFT_POINTS, 'free_redraws': 1},
          tier=GOLD_TIER_USEFUL),
    _card('hourglass', '加时沙漏', RARITY_GOLD,
          '增加原定作答时间的 15%，最多 60 秒', LAYER_SETTLE, True,
          {'time_bonus_ratio': 0.15, 'time_bonus_cap': 60}, tier=GOLD_TIER_USEFUL),
    _card('single_mine', '单题排雷', RARITY_GOLD,
          '任选一道题，排除一个错误选项', LAYER_SERVER_PEEK, True,
          tier=GOLD_TIER_USEFUL),
    _card('spot_check', '定点复核', RARITY_GOLD,
          '任选一道已答题，核验当前答案对不对', LAYER_SERVER_PEEK, True,
          tier=GOLD_TIER_USEFUL),
    _card('easy_swap_gold', '熟题换挡', RARITY_GOLD,
          '任选一道易题，换成未出现过的备用易题', LAYER_RESHAPE, True,
          tier=GOLD_TIER_USEFUL),
    _card('double_points', '双倍积分', RARITY_GOLD,
          '完成小测，本场常规积分 ×2，最多 200 积分', LAYER_SETTLE, True,
          {'multiplier': GOLD_DOUBLE_POINTS_MULTIPLIER, 'cap': GOLD_DOUBLE_POINTS_CAP},
          tier=GOLD_TIER_USEFUL),
    _card('finish_medal', '冲线奖章', RARITY_GOLD,
          '在原定时长的前 80% 内完成且原始分达到 80，额外获得 50 积分', LAYER_SETTLE, True,
          {'time_ratio': 0.8, 'threshold': 80, 'points': 50}, tier=GOLD_TIER_USEFUL),

    # ── 金色 · 完全鸡肋（6 张，2026-11-25 定稿） ─────────────────────────
    # 纯装饰：不改分数、积分、倒计时、题面，也不提供任何操作能力。
    # 效果全部在前端表现层，服务端只负责让它们能被抽到。
    _card('gut_feeling', '语感提示', RARITY_GOLD,
          '每道题最长的那个选项带一枚趣味标记（与正确答案无关）', LAYER_FRONTEND, True,
          tier=GOLD_TIER_MEH),
    _card('gold_numbers', '金边题号', RARITY_GOLD,
          '你的题号换上金边', LAYER_FRONTEND, True, tier=GOLD_TIER_MEH),
    _card('lucky_number', '幸运数字', RARITY_GOLD,
          '揭晓你的今日幸运数字', LAYER_SERVER_PEEK, True, tier=GOLD_TIER_MEH),
    _card('confetti', '交卷礼花', RARITY_GOLD,
          '交卷后放一小簇金色礼花', LAYER_FRONTEND, True, tier=GOLD_TIER_MEH),
    _card('gold_seal', '金色印章', RARITY_GOLD,
          '成绩页多一枚「已完成」金印', LAYER_FRONTEND, True, tier=GOLD_TIER_MEH),
    _card('energy_bar', '满格能量', RARITY_GOLD,
          '答题进度条换成金色能量条', LAYER_FRONTEND, True, tier=GOLD_TIER_MEH),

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
    # 重做专属：抽卡时要先算出「历史最好成绩 + 10」这个目标分，首答时本场没有已交卷成绩，
    # self_improvement_target() 返回 None，available_cards() 会把它滤掉。
    # 所以它只在开启「重做也抽」的场次、第二遍及以后出现；redo_only 供教师端标注。
    _card('self_improvement', '自我超越', RARITY_PURPLE,
          '重做专属：比本场历史最好成绩高至少 10 分，额外获得 200 积分',
          LAYER_SETTLE, True, {'redo_only': True}),
    _card('time_stop', '时间静止', RARITY_PURPLE,
          '限时场可主动暂停倒计时，累计 2 分钟，可分段使用', LAYER_SETTLE, True,
          {'quota': TIME_STOP_QUOTA}),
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
          '点选项时按钮会躲开，躲 3 次后恢复正常', LAYER_FRONTEND, True,
          {'dodges': 3}),
    _card('reverse_luck', '反向欧气', RARITY_GRAY,
          '提交前先做 5 道算术题', LAYER_FRONTEND, True, {'questions': 5}),
    _card('wrong_shuffle', '错题洗牌', RARITY_GRAY,
          '每 10 秒把当前题换成一道新题，最多 8 次', LAYER_RESHAPE, True,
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
          '试卷多加 5 道题，答对每题额外 +4 分，总分封顶 100', LAYER_RESHAPE, True,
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

    # ── 灰色 · 2026-12-01 新增 7 张（显示不可信 3 / 阅读被打断 3 / 操作有摩擦 1）──
    # 全部是纯前端表现层，不改真实时间、不改卷面、不改分数。
    _card('time_illusion', '时间幻觉', RARITY_GRAY,
          '倒计时偶尔跳几十秒，一秒多后自己跳回来', LAYER_FRONTEND, True,
          {'interval_min': 15, 'interval_max': 25, 'jitter_min': 30, 'jitter_max': 90,
           'hold_ms': 1200}),
    _card('ink_blot', '墨点遮字', RARITY_GRAY,
          '题干上冒出一团墨迹挡住几个字，5 秒后淡去', LAYER_FRONTEND, True,
          {'interval_min': 10, 'interval_max': 16, 'hold_ms': 5000,
           'max_width_ratio': 0.25}),
    _card('option_echo', '选项残影', RARITY_GRAY,
          '翻到下一题时，上一题的选项文字残留 3 秒', LAYER_FRONTEND, True,
          {'hold_ms': 3000}),
    _card('hold_unlock', '长按解锁', RARITY_GRAY,
          '选项要按住 3 秒才生效，轻点一下不算', LAYER_FRONTEND, True,
          {'hold_ms': 3000}),
    _card('number_fog', '题号迷雾', RARITY_GRAY,
          '题号显示 0–99 的随机数，每 10 秒换一批', LAYER_FRONTEND, True,
          {'interval': 10, 'min': 0, 'max': 99}),
    _card('progress_fog', '进度迷雾', RARITY_GRAY,
          '进度条不再反映真实进度，会自己前进或倒退', LAYER_FRONTEND, True,
          {'interval': 4, 'step_min': 10, 'step_max': 25}),
    _card('text_shed', '字迹脱落', RARITY_GRAY,
          '每道题 5 秒后一个选项的文字逐字脱落，10 秒后再长回来', LAYER_FRONTEND, True,
          {'delay_ms': 5000, 'hidden_ms': 10000, 'fade_ms': 1200}),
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


def gold_tier_weights(available_tiers):
    """金色内部三组的归一化权重，只对当前真的有可用卡的分组分配。

    某组一张可用卡都没有时（例如「有点用」还没开发完），它的 35% 会让给其余组，
    而不是抽空。返回 None 表示没有可用的金色分组。
    """
    weights = {
        tier: GOLD_TIER_WEIGHTS[tier]
        for tier in available_tiers
        if GOLD_TIER_WEIGHTS.get(tier)
    }
    total = sum(weights.values())
    if total <= 0:
        return None
    return {tier: weight / total for tier, weight in weights.items()}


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
            'tier': card['tier'],
            'tier_label': GOLD_TIER_LABELS.get(card['tier'], ''),
            'params': dict(card['params']),
        }
        for card in HEX_CARDS
    ]
