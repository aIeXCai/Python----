# 信息科技小测：试卷快照 v2 与操作题判分契约

> 状态：已定稿（2026-11-27）。后续前后端、统计、判分全部按本文件实现，不再各自约定。

## 1. 为什么要有 v2

v1 快照只有单选题：`questions[]` 每项必然是 `options{A..D}` + `correct_option`。加入操作题（连线 / 匹配 / 排序）后，题目结构出现分支，且计分从"题数制"改为"分值制"，因此升 `schema_version = 2`。

**兼容原则**：`schema_version == 1` 的老场次永远走旧逻辑（题数制、每项 `correct_option`），不迁移、不回填、不改写。所有读取 `score` 的地方必须 `item.get('score', 2)` 兜底。

## 2. 快照结构（v2）

```json
{
  "schema_version": 2,
  "unit_ids": [8, 13],
  "session_title": "第七单元 操作题练习",
  "question_count": 6,
  "max_points": 100,
  "choice_points": 80,
  "operation_points": 20,
  "questions": [
    {
      "item_id": "uuid",
      "position": 1,
      "kind": "choice",
      "text": "题干，允许 Markdown（代码块 / 图片）",
      "points": 8,
      "score": 2,
      "difficulty": "easy",
      "category": "",
      "explanation": "解析",
      "options": {"A": "…", "B": "…", "C": "…", "D": "…"},
      "correct_option": "B"
    },
    {
      "item_id": "uuid",
      "position": 4,
      "kind": "single_choice",
      "text": "采集教室温湿度最适合用哪种设备？",
      "points": 3.6,
      "score": 2,
      "scenario": {"id": 7, "name": "智慧校园", "intro": "某校要建设智慧校园……", "question_count": 4, "index": 1},
      "options": {"A": "…", "B": "…", "C": "…", "D": "…"},
      "correct_option": "B"
    },
    {
      "item_id": "uuid",
      "position": 5,
      "kind": "match",
      "text": "请将左侧与右侧连线",
      "points": 7.3,
      "score": 4,
      "scenario": {"id": 7, "name": "智慧校园", "intro": "", "question_count": 4, "index": 2},
      "left":  [{"id": "L1", "text": "…"}, {"id": "L2", "text": "…"}],
      "right": [{"id": "R1", "text": "…"}, {"id": "R2", "text": "…"}],
      "answer": {"L1": "R2", "L2": "R1"}
    },
    {
      "item_id": "uuid",
      "position": 5,
      "kind": "choice_match",
      "text": "为每个空选择合适的技术",
      "points": 5.5,
      "score": 3,
      "groups": [
        {"id": "G1", "stem": "监测温度应选用______。", "options": [{"id": "A", "text": "…"}]}
      ],
      "answer": {"G1": "B"}
    },
    {
      "item_id": "uuid",
      "position": 6,
      "kind": "order",
      "text": "按正确顺序排列",
      "points": 3.6,
      "score": 2,
      "steps": [{"id": "S1", "text": "…"}, {"id": "S2", "text": "…"}],
      "answer": ["S2", "S1"]
    }
  ]
}
```

约定：

- `item_id`：每题一个 uuid，跨刷新稳定（快照生成时写死）。
- `points`：本题**卷面分**，由分块总分分配而来（见 4.0）；`score` 保留题库原始分值，便于追溯。判分一律用 `points`。
- `left/right/steps/groups[].options` 的 `id` 是**按人随机化后**的展示顺序编号（`L1`… 按展示位置从 1 递增）。答案用这些 id 表达，所以学生看到的顺序、服务端判分用的 id 一一对应。
- `answer`、`correct_option` **只存在于服务端快照**，`student_snapshot_questions()` 的白名单必须逐字段挑，不允许整项透传。
- `choice` 的选项字母在快照里已经打乱（沿用 v1 行为），`correct_option` 对应打乱后的字母。
- `single_choice` 是操作题场景里的单选题，结构与 `choice` 完全一致（`options` + `correct_option`），但 `kind` 不同，便于前端按场景渲染。
- `scenario` 只出现在操作题上。**同一场景的小题在快照里必须连续相邻**：组间乱序、组内按出题顺序。`intro` 只在组首题下发，其余题为空字符串，避免学生端重复展示；`question_count` 是本次实际选入的题数（老师只选了 2 道就是 2），`index` 是组内序号。
- 散题（没有场景）各自成组参与乱序。

## 3. 学生答案结构

存储位置不变：`QuizSubmission.answers_json`，是一个 `{item_id: value}` 的 dict。

| kind | value | 说明 |
|---|---|---|
| `choice` | `"B"` | 单个大写字母 |
| `single_choice` | `"B"` | 同 `choice`，场景内的单选小题 |
| `match` | `{"L1": "R3", "L2": "R1"}` | 左侧 id → 右侧 id；未连的左侧不出现 |
| `choice_match` | `{"G1": "B", "G2": "C"}` | 组 id → 选项 id；未选不出现 |
| `order` | `["S3", "S1", "S2"]` | 完整序列；长度必须等于 `steps` 长度，缺项视为未作答 |

规范化规则（`_normalize_answers`，M3 已实现）：

- 只接受快照里存在的 `item_id`；未知 id 直接 400。
- 按该题 `kind` 校验结构，结构不符返回 400 且报出题号，不静默丢弃。
- 空值（`None` / `""` / `{}` / `[]`）视为未作答，直接跳过，不计入答案。

## 4. 判分与计分

### 4.0 分块卷面分（2026-11-28 定稿）

小测上有两个总分字段，和 AI 课口径一致：

| 字段 | 含义 | 0 的含义 |
|---|---|---|
| `QuizSession.choice_points` | 选择题块总分 | 未设置 → 按题库每题分值累加 |
| `QuizSession.operation_points` | 操作题块总分 | 未设置 → 按题库每题 `score` 累加 |

块内分配规则：

- **选择题**：`choice_points` **等权平分**到每题（`每分 = choice_points ÷ 选择题数`）。题库里选择题的 `score` 不再参与分配。
- **操作题**：题库 `score` 当**权重**，等比缩放到 `operation_points`：
  `该题卷面分 = operation_points × 该题 score ÷ 本卷操作题 score 之和`。
- 分配必须自洽：等比后按 0.1 四舍五入，尾差补给权重最大的一题，保证 `Σ 单题分值 == 块总分`。

举例（操作题设 20 分，带入「智慧校园」4 题，题库分值 2 : 4 : 3 : 2，和为 11）：

| 小题 | 题型 | 权重 | 卷面分 |
|---|---|---|---|
| 1 | 单选 | 2 | 3.6 |
| 2 | 连线 | 4 | 7.3 |
| 3 | 匹配 | 3 | 5.5 |
| 4 | 排序 | 2 | 3.6 |
| | | | **20.0** |

改总分只需改一个数字，四道小题全部自动重算。场景包里的 `single_choice` 属于**操作题块**，不计入 `choice_points`。

快照里：

- 每题写入 `points`（本题卷面分），同时保留 `score`（题库原始分值，便于追溯）。
- `snapshot["choice_points"]` / `snapshot["operation_points"]` / `snapshot["max_points"]` 三者满足 `max_points = choice_points + operation_points`。
- 海克斯换题（`hex_swaps`）时，换进来的题**继承被换掉那道题的 `points`**，否则卷面总分会对不上。

### 4.1 逐小项给分

每道题的满分 = `item["points"]`（未设分时退化为 `item["score"]`），小项数 = 该题需要判断的对数 / 空数 / 位置数：

| kind | 小项 | 得分 |
|---|---|---|
| `match` | 每一对 `L→R` | `points / 配对数` |
| `choice_match` | 每个空 | `points / 空数` |
| `order` | 每个位置 | `points / 位置数` |
| `single_choice` | 整题 1 个小项 | 全对得满分，否则 0 |

示例：7.3 分的连线题连对 2/3 对 → `7.3 × 2/3 = 4.87` 分；20 分的排序题（3 步）第 1、2 位对 → `20 × 2/3 = 13.33` 分。

小数保留到 0.1（内部用 `Fraction` 或先乘 100 取整再除，避免 0.30000000000000004 写进成绩）。

### 4.2 卷面与百分制

- `max_points = Σ item["points"]`（快照生成时同时写入 `snapshot["max_points"]`，便于历史回看）。
- `points_earned = Σ 逐题得分`。
- `score = round(points_earned / max_points * 100, 1)`。
- **内部一律保留百分制 `score`**：积分（同场只认最高分）、成绩统计、海克斯全部按 0–100 运算，卷面分另存 `QuizSubmission.points` / `max_points`。
- 未设分的老场次：选择题每题 `points = score`（题库值，默认 2 分且全库一致），`max_points` 与旧题数制等价，判分结果不变。
- `correct_count` 的语义是"**完全答对的题数**"（部分得分不算 correct），`total_count = len(questions)`。统计页的"正确率"另按小项算。

### 4.3 逐题解析（`question_reviews`）

交卷后 `GET /api/info/quizzes/<id>/result/` 除 `question_results`（只放错题，供错题卡/海克斯）外，
另给 `question_reviews`：**整卷每一题**（含做对的），前端成绩页直接渲染，不再自己解析题型。

```json
{
  "item_id": "...", "position": 2, "kind": "match",
  "text": "请把智慧校园子系统与它的主要功能连线。",
  "scenario": {"id": 1, "name": "智慧校园", "index": 2, "question_count": 4},
  "points": 7.3, "earned": 3.65, "ratio": 0.5, "is_correct": false,
  "explanation": "门禁管身份识别……", "explanation_hidden": false,
  "rows": [
    {"label": "门禁系统", "your": "身份识别与放行", "correct": "身份识别与放行", "ok": true, "picked": true},
    {"label": "照明系统", "your": "未作答", "correct": "按光照自动调光", "ok": false, "picked": true}
  ]
}
```

- `rows` 一行一个对照项：连线一对、匹配一空、排序一位、选择题一个选项。
  选择题的干扰项 `picked=false`，前端渲染成"中性"（不标叉），只有"选错的那一项"才标红。
- `explanation` 取快照里的解析；快照为空时**回落到题库当前解析**（解析不参与判分，题库补写后老记录也能看到）。
- **全对的题学生端不给解析**：`is_correct=true` 时 `explanation` 恒为空、`explanation_hidden=true`，
  前端据此不渲染解析块、也不提示"题库还没写解析"（复习只看错题，全对再挂讲解是噪音）。
  教师端 `GET /api/admin/info/submissions/<id>/review/` 传 `explanation_for_correct=True`，保留全部解析，便于讲评投影。
- **按场景成卡**：同一场景的题在快照里相邻，前端 `components/reviewGroups.js#groupReviews`
  把它收进一张卡（卡头：场景名 + 共 n 小题 + 得分/失分），组内小题标「第 i/n 小题」，
  场景名不再逐题重复；散题各自成卡。
- **学生端只保留错题**：成绩页只有一块「错题解析」，内容 = `question_reviews` 里 `is_correct=false` 的题，
  同一场景的错题合成一张卡（卡头显示"错 2 题 · 失 7 分"）；全部答对时显示"本次小测全部答对，没有错题"。
  教师端答卷弹窗则展示整卷（含做对的题），同样按场景成卡。
- 教师端「逐题正确率」卡按场景分组（场景名 + 共 n 小题），题行补「第 i/n 小题」。
- 分项得分之和 = `points`，与 `settle_score` 的卷面分一致（海克斯加成只体现在 `score` / `points` 总分上）。

### 4.4 海克斯

- **含操作题（`kind != "choice"` 的题 ≥ 1）的场次强制 `hex_enabled = False`**：前端开关置灰并提示，服务端在创建/更新时兜底写成 False，不报错、不拦老师。
- 纯选择题场次的海克斯逻辑保留，但改为**按分值加权**计算：`raw_score` 用 `points_earned / max_points × 100`，
  救援 / 抵扣 / 免死 / 备份答案都按"把该题的 `points` 计入得分"实现，加减分类卡片（疾风 +12、猎手 +6、豪赌 +12）仍作用在百分制上。
  因此选择题块设 80 分时，「+12」实际是 `80 × 12% = 9.6` 分——语义是"总分的 12 个百分点"。
- 每题权重相等时，加权公式与旧的 `correct / total × 100` 完全等价，历史场次重算结果不变。


## 5. 组卷

- `QuizSession.num_questions` 可以为 0（纯操作题小测）；新增 `operation_questions` 多对多。
- 校验：`num_questions + operation_questions.count() >= 1`。
- 编号：选择题在前、操作题在后，`position` 从 1 连续编号。
- 选择题仍按"小节 + 难度比例"随机抽；操作题按老师勾选的集合带入（不随机抽、不重复）。
- 每个学生的操作题顺序、连线右列、排序初始顺序、匹配选项顺序都独立打乱（`random.SystemRandom`），同一场不同学生不可互抄。

### 5.1 学生端呈现：一个场景一页

- 快照保证同一场景的小题相邻，学生端按"连续同场景 = 一页"切页（`operation/answers.js: buildPages`），
  散装选择题/操作题仍是一题一页。
- 页内只出一次场景抬头（场景名、共几小题、题型构成、本页合计分）+ 场景说明，
  每道小题前挂"第 n 小题 · 题型 · 分值"。
- 进度、进度点、上一题/下一题都按页走；提交前的"还有 N 题未作答"仍按**题**统计。
- 排序题进入即预填答案，所以"没拖动"也算已答，不会因为整组同页而误报未答。

## 6. 数据表（M1）

```python
class QuizSession(models.Model):
    # ……既有字段……
    choice_points    = DecimalField(max_digits=6, decimal_places=1, default=0)  # 选择题块总分，0=未设置
    operation_points = DecimalField(max_digits=6, decimal_places=1, default=0)  # 操作题块总分，0=未设置

class QuizSubmission(models.Model):
    # ……既有字段……
    score      = FloatField()   # 百分制，积分与统计沿用
    points     = FloatField(null=True)   # 卷面得分
    max_points = FloatField(null=True)   # 卷面满分

class OperationScenario(models.Model):
    unit        = FK(Unit, related_name='operation_scenarios')
    name        = CharField(max_length=120)     # 场景名，如「智慧校园」
    intro       = TextField(blank=True)         # 场景说明，整包共享，学生只看到一次
    order       = IntegerField(default=0)
    # 唯一约束：(unit, name)

class OperationQuestion(models.Model):
    unit        = FK(Unit, related_name='operation_questions')
    scenario    = FK(OperationScenario, null=True, on_delete=SET_NULL)  # 可空 = 散题
    kind        = CharField(choices=[('single_choice','单选'),('match','连线'),('choice_match','匹配'),('order','排序')])
    text        = TextField()          # 支持 Markdown（图片 / 代码块）
    payload_json= JSONField()          # 按 kind 存 options、left/right、groups、steps
    answer_json = JSONField()          # 按 kind 存下标或索引序列
    score       = PositiveSmallIntegerField(default=4)
    difficulty  = CharField(choices=easy/medium/hard, default='medium')
    explanation = TextField(blank=True)
    category    = CharField(blank=True)
```

场景（大题包）是正式考试的组织单位：一个场景挂 1~4 道小题（通常 1 单选 + 1 连线 + 1 匹配 + 1 排序）。
组卷时点「选入整场」把场景内小题一次性带进小测；`QuizSession.operation_questions` 仍然存题目 id，不额外存场景，
快照生成时再按 `scenario_id` 还原分组和相邻顺序。

`payload_json` 的**作者态**（与快照不同，保持"老师录入时的顺序"）：

```json
// single_choice
{"options": ["摄像头", "温湿度传感器", "路由器"]}
// match
{"left": ["…"], "right": ["…"]}
// choice_match
{"groups": [{"stem": "…", "options": ["…"]}]}
// order
{"steps": ["…"]}
```

`answer_json` 的**作者态**（一律用下标，不用文本，避免文本改动导致答案失效）：

```json
{"correct": 1}                     // single_choice：正确选项下标
{"right_for_left": [2, 0, 1, 3]}   // match：左 i 连右 [i]
{"correct": [1, 1, 2]}             // choice_match：每组正确选项下标
{"order": [1, 3, 0, 2]}            // order：正确顺序对应的 steps 下标
```

> 排序题的作者态允许两种存法：原始题库是「乱序 steps + 排列」，教师端编辑器是「正确顺序 steps + 恒等排列 `[0,1,2…]`」。快照生成时一律按人打乱并重写为 id 序列，所以两种存法对判分等价。

导入（`questions.js` 那类原始格式）在写入前统一转换成上面的下标形式；转换函数见 `info_tech/operation_import.py`，必须有单测覆盖"答案文本数组 / 字母序列 / 下标数组"三种写法。

**场景化导入（2026-11-29）**：`import_operation_questions` 默认按原始题库的 `scenario` 字段自动建 `OperationScenario`，
`scenario` 名进 `name`、`context` 进 `intro`，题干只保留问题本身（不再拼 `【场景】+背景`）。
`--no-scenarios` 可退回旧口径；`--replace` 只清理本次 `--topics` 范围内的旧题与空场景，
不允许跨主题连带删除（`--topics internet` 不能碰物联网的题）。

## 7. 验收口径

1. v1 老场次：重新打开作答页、交卷、看统计，`score` 与改动前逐位一致。
2. v2 纯选择题：与 v1 同题量同答案时，`score` 完全一致。
3. v2 混合：手算分数与系统一致（含部分得分）。
4. 学生端任何接口都不出现 `answer` / `correct_option` / `explanation`（`explanation` 仅交卷后返回）。
5. 纯操作题场次交卷后，成绩页能逐题看到"每个小项 你的 / 正确"与解析；同一场景的小题在作答页同屏出现。

验收执行方式（M5 已落成测试）：

| 条目 | 对应测试 |
|---|---|
| 1 老场次分数不变 | `tests_m5_acceptance.LegacyResultPageTest` |
| 2 纯选择题口径一致 | `tests_quiz_scoring.SettleScoreByPointsTest.test_unset_points_still_behave_like_before` |
| 3 混合卷部分得分 | `tests_m5_acceptance.MixedPaperScoreTest`、`tests_quiz_scoring.SettleScoreByPointsTest` |
| 4 解析/答案不下发 | `tests_m5_acceptance.ExplanationGatingTest`、`tests_quiz_snapshot_v2.StudentSnapshotAllowListTest` |
| 5 逐小项对照 + 同场景同屏 | `tests_result_review`、`tests_teacher_review`、前端 `operation/answers.test.js` |

全量回归：后端 `python manage.py test info_tech`（287 例），前端 `npx vitest run`（48 文件 451 例）。

## 8. 实施进度

| 里程碑 | 内容 | 状态 |
|---|---|---|
| M1 | 数据表、快照 v2、卷面分字段、迁移 | ✅ 2026-11-27 |
| M2 | 教师端场景包编辑器、分块总分设置、快照分组与判分公式 | ✅ 2026-11-28 |
| M3 | 学生端操作题作答（连线 / 匹配 / 排序 / 场景单选）、开放场次闸门移除、答案结构校验 | ✅ 2026-11-29 |
| M4 | 判分结果下发与成绩页（逐题解析、逐小项对照、卷面分展示） | ✅ 2026-11-29 |
| M4+ | 解析按场景成卡：学生端只留错题、教师端整卷分组、逐题正确率带场景归属 | ✅ 2026-11-29 |
| M5 | 统计口径收尾、历史数据回填、题库全量导入、验收 | ✅ 2026-11-29 |

M3 实现要点：

- 作答界面：`frontend/src/pages/student/info/operation/`（`MatchQuestion` / `ChoiceMatchQuestion` / `OrderQuestion` / `ScenarioBanner`），
  连线用"点左项再点右项"+SVG 曲线，排序用拖拽 + ↑↓，匹配逐空选择；单选小题复用选择题按钮样式。
- 排序题在加载时就按快照顺序预填答案（屏幕上那一列就是学生的答案），避免"没拖动"被判未作答 0 分。
- `_normalize_answers` 按 kind 校验结构：非法 `item_id` / 右项 / 步骤 id 一律 400 并带 `position`，不再静默丢弃。
- `QuizAttemptAnswersSerializer.answers` 放开为任意 JSON（限 200 条 / 64KB），结构校验交给服务层。

M4 实现要点：

- 后端 `info_tech/result_review.py`：`build_question_reviews(snapshot, answers)` 产出整卷逐题解析（含做对的题），
  行结构统一为 `label / your / correct / ok / picked`，成绩页不再自己判断题型。
  做对的题默认不带解析（`explanation_hidden=true`），教师端传 `explanation_for_correct=True` 保留全部。
- 成绩页新增解析区：按场景成卡（`ReviewGroupCard`），卡头是场景名 + 共 n 小题 + 得分/失分；
  **学生端只列错题**（`is_correct=false`），全对时显示"本次小测全部答对"；教师端列整卷。
  每题显示题型、`第 i/n 小题`、`得 x / y 分`、逐小项对照、解析文字；
  顶部总分从写死的"100 分"改为真实卷面分 `points / max_points`。
- 题库补写解析：智慧校园 4 道小题原本 `explanation` 为空，已补齐；快照解析为空时回落到题库当前解析。

M4 教师端（同日补齐）：

- `GET /api/admin/info/submissions/<attempt_id>/review/`：教师查看任意一次提交（含非最高分）的逐题解析，
  与学生成绩页共用 `build_question_reviews`，权限走 `scope_by_grade`；旧格式作答返回 409 `legacy_attempt`。
- 场次统计 `question_stats` 支持操作题：正确率按「整题全对」、另给 `avg_ratio`（按小项得分率）与 `avg_earned`；
  旧实现只比对 `correct_option`，操作题会一律算成 0% 正确率。响应新增 `avg_points` / `max_points`（卷面）。
- 成绩矩阵接口补 `attempt_ids` / `points` / `max_points`（与 `sessions` 下标对齐），供「看答卷」与卷面分展示。
- 教师端「成绩统计」页：选中某场小测后右下出现「逐题正确率」卡（按场景分组、题型、全对率、平均得分/得分率）；
  每行学生多一个「看答卷」按钮，弹窗复用 `ReviewGroupCard`（与学生成绩页同一组件，`mode='teacher'` 保留全对题的解析）。

M4 数据清理（2026-11-29 晚）：

- 连线题右列原有 `A./B./C./D.` 文本前缀，解析里会显示成「正确：C. 可信度较高…」，看着像单选题。
  已清掉 fixture（`operation_questions_2526.json`，25 道连线题）与库内 5 道已导入题（pk 15/17/19/21/23）的前缀；
  答案走 `right_for_left` 下标，清理前后逐题比对一致。历史快照是冻结事实，不回改。

M5 实现要点（2026-11-29）：

- **统计口径**：`views._volume_stats()` 统一收口，四个统计接口（overview / sessions 列表 / session 详情 / grade）
  都多返回 `avg_points`、`max_points`、`avg_ratio`、`pass_line`、`pass_rate`、`legacy_count`、`graded_count`、`ungraded_count`。
  及格率 = 卷面得分率 ≥ 60% 的人数占比；老格式作答（`snapshot_version=0`）单独计数，不进分母。
- **筛选口径对齐**：场次详情接口接受 `grade` / `class_num`，与成绩矩阵同一套过滤。
  此前只按 session 过滤，切年级后右侧「N 人提交」会和左边表格人数对不上。
- **老快照题分值兜底**：schema v1 快照不存 `points`，逐题正确率会显示「平均得分 0 / 0 分（得分率 0%）」却又是 100% 全对。
  现在按 `source_question_id` 回题库取 `Question.score`，题库也没有时用本场卷面满分在题数上均分。
- **历史回填**：`manage.py backfill_volume_points`（默认 dry-run，`--apply` 写库）。
  `points = 百分制 / 100 × 卷面满分`，百分制优先 `raw_score`（避开海克斯加成）；
  满分三级兜底：快照累加 → 场次分块总分 → 回题库取分值（题目缺一不采用）。
  真实库 16 条可回填中 14 条成功，2 条（既无快照、场次也没设分块总分）留空并在统计里算 `ungraded`。
- **题库全量导入**：internet 10 + iot 20 + ai 10 + cross 10 = 50 道，21 个场景，0 散题。
  物联网 20 道原先只有 3 道散题、题干带【场景】前缀，已按 5 个场景重新拆包；
  手工造的「智慧校园」4 道测试题移到「测试数据（手工 · 非正式题库）」小节，不占正式题库。
- **验收**：`tests_m5_acceptance.py` 把第 7 节落成 5 例可执行断言
  （老作答分数不变、交卷前不下发解析、混合卷部分得分自洽）；其余两条由既有测试覆盖。

M5 遗留（需人工决定）：

1. 智慧交通连线题（pk 15）第 4 项「专业学术期刊 → 可信度较低，可能存在主观误导」明显错，
   且右列只有一个「高」档位，要改得先补一档「高·同行评议期刊」再重连。
2. 场次设置里若既不填分块总分、作答又无快照，卷面分无法折算，只能保持为空（目前 2 条）。
