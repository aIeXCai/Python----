# AI 课小测接入海克斯 · 复用方案

更新日期：2026-11-30
状态：**方案待审，未动代码**
前置文档：[信息科技海克斯牌库](2026-11-25-info-quiz-hex-card-library.md)｜[海克斯 2.0 规则修订](2026-11-25-info-quiz-hex-rules-2.0.md)

---

## 一、结论

能做，但**只有约三成代码能原样搬**。一句话概括：卡池和前端动效是资产，抽卡结算是一个只认信息科技作答模型的实现，AI 课要另写一层。

三个判断：

1. **卡池定义可以完全共享**。`hex_cards.py` 348 行，**一行 import 都没有**，纯数据字典，没有任何模型耦合。
2. **前端动效层基本自包含**。`hex.css` 全部是 `.hex-*` 自带样式，不依赖信息科技页面的布局类；`HexEffects.jsx` 只跟宿主页面要 7 个回调。但 AI 课页面结构完全不同（`aiq-*`、侧边导航、编程工作区），挂载点要重写。
3. **抽卡与结算必须重写**。`hex_services.py` 659 行绑死了 `QuizSubmission` 的 6 个 hex 字段和快照的 `questions / kind / correct_option` 键名，AI 课一个都对不上。

推荐路径：**在 `ai_courses` 内写一套精简实现**（不抽公共 app）。理由见第九章。

卡池从 70 张裁到 **66 张**：剔除 4 张（技术上不成立）、改造 16 张（口径要换算）、50 张直接可用。

---

## 二、两套小测的结构对照

| 维度 | 信息科技 `info_tech` | AI 课 `ai_courses` |
|---|---|---|
| 场次模型 | `QuizSession` | `AIQuizSession` |
| 作答模型 | `QuizSubmission` | `AIQuizAttempt` |
| 题型 | 纯选择题 | **选择题 + 编程题** |
| 快照键 | `questions` | `items` |
| 题型标记 | `kind` | `type`（`choice` / `programming`） |
| 正确答案键 | `correct_option` | `correct_display_option` |
| 单题分值 | 每题自带 `score` | **无单题分值，按选择题总数均分** |
| 总分 | 卷面 100 | `choice_points + Σ编程题 points`，DB 约束 0–100 |
| 重做 | `attempt_no` | `attempt_no`（已有） |
| 积分 | `info_hex_*` 系列 | **已有** `settle_ai_quiz`，`source_type='ai_quiz_attempt'` |
| 蓝图校验 | 无 | **有** `blueprint_hash` 校验 |

### 三个必须先知道的事实

**① AI 课选择题是均分制。** 结算公式（`quizzes/settlement_services.py:164`）：

```
choice_score = choice_points × 答对数 / 选择题数
total_score  = choice_score + programming_score
```

所以「一道题值多少分」= `choice_points / 选择题数`，**不是**快照里的固定值。所有涉及「题分」的卡都要按这个换算。

**② `total_score` 有 0–100 的数据库约束**（`ai_quiz_total_score_range`）。这意味着海克斯加分**不能突破选择题部分的满分**，否则结算时会直接抛 `IntegrityError`。

**③ AI 课已经接了积分。** `points/services.py:372 settle_ai_quiz()` 按「同场最高分」发放，`source_type='ai_quiz_attempt'`。所以金色卡发积分不需要新建体系，只需新增一个来源标识。

---

## 三、五条技术红线

这五条直接决定了哪些卡做不了，不是产品取舍，是技术事实。

| # | 红线 | 受影响卡 |
|---|---|---|
| 1 | `total_score ≤ 100` 有 DB 约束，加分不能突破选择题满分 | 满分通行证必须改成「选择题满分」 |
| 2 | 结算校验 `snapshot.blueprint_hash == session.blueprint_hash`，且 `choice_score` 分母是快照里的选择题数 —— **往快照塞新题会让判分口径失真** | **题海无边**出局 |
| 3 | 编程题草稿按 `item_id` 存 localStorage，评测记录也绑 `item_id`；换掉正在写的题会让草稿错位 | **错题洗牌**出局 |
| 4 | 编程题耗时不可控（写代码 + 跑评测），大幅压缩时间是灾难 | **疾风**出局 |
| 5 | AI 课没有「积分换卡」入口，券无处核销 | **换运券**出局 |

---

## 四、作用范围：只作用于选择题

**决策：海克斯全链路只对 `type == 'choice'` 的题目生效，编程题完全豁免。**

这条是整套方案的地基。理由：

- 编程题没有「选项」，所以排雷、二选一、语感提示、手滑、漂移全部无意义
- 编程题没有「答对/答错」，只有 0–100 的评测分，免死金牌、连对、错题返分的口径都对不上
- 写代码需要连续注意力，换题 / 黑屏 / 冻结 / 跳转会直接打断，甚至让评测执行记录错位

落地要求：编程题区域顶部固定显示一行浅灰小字「本题不受海克斯影响」，避免学生以为卡失效了。

---

## 五、卡池取舍

### 5.1 剔除 4 张

| 卡 | 稀有度 | 剔除理由 |
|---|---|---|
| 题海无边 `question_sea` | 灰 | 红线 2。AI 课结算按快照里的选择题数当分母，追加题会让正确率失真，且新题不在发布蓝图里 |
| 错题洗牌 `wrong_shuffle` | 灰 | 红线 3。每 10 秒换当前题，会换掉正在写的编程题，草稿与评测记录错位 |
| 疾风 `gale` | 紫 | 红线 4。剩余时间减半，编程题必然写不完，等于直接判死 |
| 换运券 `redraw_coupon` | 紫 | 红线 5。AI 课没有积分换卡入口，券没有核销场景 |

### 5.2 需改造 16 张

改造分两类：**换口径**（分值/阈值按 AI 课重算）和**限题型**（只作用于选择题）。

| 卡 | 现状 | AI 课改法 |
|---|---|---|
| 满分通行证 `prism_perfect` | 本次成绩按 100 结算 | `choice_score = choice_points`，不含编程题 |
| 奇迹逆转 `prism_rescue` | 救最多 3 道错题 | 只救答错的选择题 |
| 免死金牌 `death_immunity` | 救最前一道错题 | 救**最前一道答错的选择题** |
| 易题缓冲 `easy_buffer` | `min(题分×0.5, 卷面 5%)` | 卷面 5% → `choice_points × 5%` |
| 末题红利 `last_question_bonus` | 答对卷面最后一题 | 答对**最后一道选择题** |
| 连对奖励 `streak_bonus` | 连续答对 3 题 | 按选择题的 `position` 升序连续 3 道 |
| 及格补给 `pass_supply` | 原始分 ≥ 60 | 用 `raw_total`（选择题得分 + 编程题得分）判定 |
| 八成到手 `eighty_catch` | 原始分 ≥ 80 | 同上 |
| 错题返分 `wrong_refund` | 每错 1 题返 5 分 | 只统计选择题错题 |
| 冲线奖章 `finish_medal` | 前 80% 时长 + 原始分 ≥ 80 | 编程题耗时不均，「前 80% 时长」失去意义 → 改为「在时限内交卷且 `raw_total` ≥ 80」 |
| 跳过一题 `skip_one` | 指定一题按答对计分 | **只能选选择题**，UI 层过滤 |
| 精英悬赏 `elite_bounty` | 原始分 ≥ 90 | 用 `raw_total` 判定 |
| 鬼画符 `traditional` | 一半题目随机变繁体 | 只转选择题题干；编程题题面含代码，转繁体可能破坏代码块 |
| 回到起点 `back_to_top` | 每 5 秒跳回第 1 题 | 只跳第 1 道**选择题**，避免打断编程 |
| 小字诅咒 `tiny_font` | 未作答题缩到 12px | 只作用于选择题题面 |
| 大字诅咒 `huge_font` | 未作答题放大到 48px | 只作用于选择题题面，并加 `overflow: hidden` 防溢出 |

### 5.3 直接可用 50 张

| 档位 | 数量 | 卡 id |
|---|---:|---|
| 彩色 | 3 | `prism_jackpot` `prism_fivefold` `prism_class_joy` |
| 金色 | 13 | `mid_hard_bounty` `redraw_gift` `hourglass` `single_mine` `spot_check` `easy_swap_gold` `double_points` + 鸡肋 6 张（`gut_feeling` `gold_numbers` `lucky_number` `confetti` `gold_seal` `energy_bar`） |
| 紫色 | 17 | `lamp` `double_choice` `omniscient` `red_alert` `double_insurance` `core_bet` `hard_hunter` `partial_refund` `violet_gift` `easy_mastery` `time_expansion` `last_stand` `easy_shuffle` `same_tier_swap` `downgrade` `self_improvement` `time_stop` |
| 灰色 | 17 | `freeze` `scratchpad` `mark_doubt` `blackout` `drift` `three_submit` `soup` `slow_start` `mirror` `slip` `reverse_luck` `delayed_result` `low_battery` `gyro` `day_night` `font_roulette` `buffering` |

**注意 `self_improvement`（自我超越）**：它依赖「同场历史最高分」。AI 课已有 `attempt_no` 重做机制，只需查同场历史最高 `total_score` 即可，不像信息科技那样必须依赖「重做也抽」开关才能生效。2026-12-01 已把它定位为「重做专属卡」（`params.redo_only=True`），AI 课这种天然带重做的场次正好是它的主场。

**注意 `buffering`（缓冲中）**：每次切题转圈 5 秒，切到编程题时也会触发 5 秒等待。建议保留但对编程题豁免。

### 5.4 概率

沿用信息科技现在的实测值：**彩 1 / 紫 17 / 金 33 / 灰 49**。金色内部沿用 `GOLD_TIER_WEIGHTS`（很有用 55 / 有点用 35 / 鸡肋 10），AI 课没有「有点用」时自动归一为 84.6 : 15.4，这段逻辑可以直接复用。

---

## 六、计分口径

### 6.1 加分落点

```
raw_choice      = choice_points × 答对选择题数 / 选择题总数
raw_programming = Σ(编程题 points × 最佳提交得分 / 100)
raw_total       = raw_choice + raw_programming

hex_choice      = min(choice_points, raw_choice + 海克斯加分)
total_score     = quantize(hex_choice + raw_programming)
```

关键点：**加分只加在 `choice_score` 上，并封顶 `choice_points`**。这样 `total_score` 天然 ≤ 100，绕开数据库约束，也不需要新增字段。

### 6.2 阈值类卡用 `raw_total`

`pass_supply` / `eighty_catch` / `elite_bounty` / `finish_medal` / `self_improvement` 统一用**加分前**的 `raw_total` 判定，与信息科技的 `raw_score` 口径保持一致，避免「靠卡加分把自己顶过阈值」的自举。

### 6.3 题分类卡的换算

凡是涉及「题分」的参数（`easy_buffer` 的 0.5、`partial_refund` 的一半、`hard_hunter` 的 +6），一律按：

```
单题分值 = choice_points / 选择题总数
```

`hard_hunter` 的「+6 分」在 AI 课要改为「+6% × choice_points」，否则选择题只有 5 道时一张卡就吃掉全卷。

---

## 七、积分口径

AI 课已有 `settle_ai_quiz`，走 `_award_session_best`（同场最高分）。海克斯积分作为**额外奖励**，与它并行发放，互不干扰。

新增来源常量（放在 `ai_courses/hex_rewards.py`）：

| 常量 | source_type | 用途 |
|---|---|---|
| `AI_GOLD_REWARD` | `ai_hex_gold` | 金色卡积分 |
| `AI_PURPLE_REWARD` | `ai_hex_purple` | 紫色卡积分 |
| `AI_PRISMATIC_REWARD` | `ai_hex_prismatic` | 彩色卡积分 |
| `AI_CLASSMATE_REWARD` | `ai_hex_classmate` | 全班同喜给同学的积分 |

幂等键：`reason=PointsReason.HEX_REWARD` + `source_type` + `source_id=f'{attempt.pk}:{card_id}'`。同一场重做时 `attempt.pk` 不同，天然区分。

积分**不设上限**的卡（`prism_jackpot` 1000 分）建议在 AI 课降到 300：AI 课一学期场次远少于信息科技，1000 分会把积分榜打穿。

---

## 八、数据模型改动

### 8.1 `AIQuizSession` 新增 5 个字段

```python
hex_enabled = models.BooleanField('启用海克斯', default=False)
hex_repeat_draw = models.BooleanField('每次重做都抽卡', default=False)
hex_gold_rate = models.PositiveSmallIntegerField('金色概率', default=33)
hex_purple_rate = models.PositiveSmallIntegerField('紫色概率', default=17)
hex_disabled_cards = models.JSONField('禁用的卡', default=list, blank=True)
```

属性 `hex_asks_opt_in = hex_enabled and not hex_repeat_draw`，逻辑与信息科技一致。

### 8.2 `AIQuizAttempt` 新增 5 个字段

```python
hex_opt_in = models.BooleanField('注入海克斯能量', null=True, blank=True, default=None)
hex_card = models.CharField('海克斯卡', max_length=40, blank=True, default='')
hex_rarity = models.CharField('稀有度', max_length=10, blank=True, default='')
hex_drawn_at = models.DateTimeField('抽卡时间', null=True, blank=True)
hex_effects = models.JSONField('海克斯生效参数', default=dict, blank=True)
```

`deadline_at` 已存在，时间类卡（`hourglass` `time_expansion` `last_stand`）直接改它即可。

### 8.3 迁移

单个迁移 `00XX_ai_quiz_hex_fields`，全部字段可空或带默认值，**不需要数据回填**，不影响存量作答。

---

## 九、接口清单

沿用信息科技的路径风格，挂在 `/api/ai/quizzes/<pk>/hex/` 下：

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `hex/opt-in/` | 首答前选择是否注入 |
| GET | `hex/state/` | 当前卡面、剩余刷新次数、交互卡可用状态 |
| POST | `hex/draw/` | 抽卡（`refresh=true` 为重抽） |
| POST | `hex/use/` | 交互卡（排雷 / 复核 / 换挡 / 跳过） |

**不做 `hex/shuffle/`**，因为「错题洗牌」已剔除。

`hex/state/` 的内容更建议合并进现有的 `GET /ai/quizzes/<pk>/attempt/` 返回体，少一次请求 —— AI 课页面已经有 `attempt_id / deadline / remaining_seconds` 这套字段，追加一个 `hex` 对象最省事。

教师端：

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/ai/admin/hex/cards/` | 卡池总览（含已剔除卡的标记） |

---

## 十、前端改造

### 10.1 可直接复用

- `HexOptInDialog.jsx` —— 全屏注入动画，纯 UI
- `HexCardDetails.jsx` —— 卡面说明，补 16 张改造卡的文案
- `hex.css` —— 样式全部自带，整份引入

### 10.2 要重写

| 文件 | 改动 |
|---|---|
| `ai/QuizPage.jsx` | 加 hex 状态机（未抽 / 抽卡中 / 已持有 / 已用）、注入弹窗、`HexEffects` 挂载；提供 `ctx`（选择题数组、`answersRef`、`currentIdx`、`patchFx`、`setBlocked`、`jumpToFirstChoice`） |
| 选择题渲染区 | 挂语感标记、排雷排除项、金边题号、漂移、手滑、字号诅咒 |
| 编程题工作区 | 顶部加「本题不受海克斯影响」提示，所有效果跳过 |
| `api/aiStudentQuiz.js` | 新增 4 个接口封装 |
| 教师端 `AIQuizzesTab.jsx` | 小测编辑区加「海克斯」折叠面板：总开关、重复抽卡、概率、卡池勾选 |

### 10.3 一个必须注意的坑

`HexEffects.jsx` 的定时器闭包拿不到最新 state，信息科技那边是靠 ref 解决的。AI 课页面状态更碎（`answersRef` / `draftsRef` / `currentIndex` / `attempt`），改造时要把「当前是否是选择题」也放进 ref，否则洗牌类效果会对着编程题触发。

---

## 十一、分阶段实施

| 阶段 | 内容 | 产出 | 预估 |
|---|---|---|---|
| **P0** | 数据模型 + 抽卡/结算后端 + 只对选择题生效 + 教师端开关 + 10 张核心卡 | 能抽、能算分、能发积分 | 1 天 |
| **P1** | 补齐 50 张直接可用卡 + 16 张改造卡 + 交互卡 + 视觉卡 | 完整卡池 | 1 天 |
| **P2** | 统计隔离：作答打标 + 教师端报表加「是否注入」维度 | 数据可比性可查 | 0.5 天 |

P0 建议只放这 10 张：`violet_gift` `mid_hard_bounty` `hourglass` `lamp` `double_choice` `freeze` `blackout` `mirror` `soup` `energy_bar`。覆盖积分、时间、交互、视觉四类，能验证全部链路。

---

## 十二、风险

| 风险 | 影响 | 应对 |
|---|---|---|
| 海克斯让成绩不可比 | AI 课是随机组卷且计入统计，抽到「双倍积分」和抽到「延迟开奖」的学生分数不具可比性 | 教师端统计加「是否注入」维度；正式计入考核的卷子默认关闭海克斯 |
| 编程题区域被打断 | 学生正在跑评测时黑屏 / 旋转 / 冻结，可能以为程序挂了 | 编程题豁免；且 `freeze` `blackout` 在编程题 tab 下停表 |
| 加分顶破 100 分 | `IntegrityError`，交卷直接失败 | 加分封顶 `choice_points`（见 6.1）；结算全部包在事务里，失败回落原始分并记日志 |
| 重做刷分 | 学生反复重做刷金色卡积分 | 积分按 `attempt.pk` 幂等，但同场多次重做仍会多次发放；建议金色积分卡只在首答生效 |
| 教师端配置复杂 | 两门课各一套开关，老师容易配错 | 卡池定义共享，UI 文案统一；默认关闭，需要时手动开 |

---

## 十三、验收标准

P0 完成时应当能通过：

1. 教师端开启海克斯 → 学生首答前看到注入弹窗 → 选「注入」抽到卡
2. 抽到 `violet_gift` 交卷后积分到账，`PointsLedger` 里有 `source_type='ai_hex_purple'` 的记录
3. 抽到 `freeze` 时选择题切换有 2 秒冻结，编程题切换不冻结
4. 抽到 `lamp` 时排雷只对选择题生效，编程题不出现在选择列表里
5. 未开启海克斯的场次，`hex` 字段为 `null`，前端不进任何弹窗分支
6. `total_score` 在满分情况下仍为 100，不触发 DB 约束
7. 存量作答不受影响（迁移后跑一次全量 `ai_courses` 测试）

---

## 十四、待确认的三个决策

1. **正式卷是否允许开海克斯？** 建议默认关闭，只在练习卷和随堂测开放。若允许，统计报表必须先做隔离（P2 提前到 P0）。
2. **`prism_jackpot` 的 1000 分要不要降到 300？** AI 课场次少，1000 分会把积分榜打穿。
3. **金色积分卡是否只在首答生效？** 若允许每次重做都拿，会出现刷分。

---

## 附：与信息科技实现的差异清单（开发时对照）

| 项 | 信息科技 | AI 课 |
|---|---|---|
| 抽卡前置 | `attempt.hex_opt_in` | 同 |
| 抽卡次数 | `attempt_no != 1 and not hex_repeat_draw` 拦截 | 同 |
| 快照键 | `questions` | `items` |
| 题型字段 | `kind` | `type` |
| 正确答案 | `correct_option` | `correct_display_option` |
| 单题分值 | `item['score']` | `choice_points / 选择题数` |
| 加分封顶 | 卷面 100 | `choice_points` |
| 换题题库 | `info_tech.Question` | `AIChoiceQuestion` |
| 积分入口 | `award_gold_reward` | 新增 `ai_hex_*` source_type |
| 结算时机 | 交卷即算 | `STATUS_SETTLING` → 异步结算完成（注意：抽卡奖励要等结算后才发） |
