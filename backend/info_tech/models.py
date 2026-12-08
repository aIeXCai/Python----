from django.db import models
from django.utils import timezone
from users.models import CustomUser
from users.grade_levels import GRADE_CHOICES
from .hex_cards import DEFAULT_GOLD_RATE, DEFAULT_PURPLE_RATE


class Unit(models.Model):
    """单元目录 — Grade-Unit-Section 三级结构
    grade  = 年级（大单元和小节都必须属于某年级）
    parent = 所属大单元（小节用），大单元 parent=null
    """
    grade       = models.CharField('年级', max_length=20, choices=GRADE_CHOICES, default='七年级')
    parent      = models.ForeignKey('self', on_delete=models.CASCADE, null=True, blank=True, related_name='sections')
    name        = models.CharField('单元名称', max_length=100)               # 如 "1-1" 或 "unit_1_1"
    display_name = models.CharField('显示名称', max_length=200)               # 如 "1.1 变量的概念"
    order       = models.IntegerField('排序', default=0)

    class Meta:
        ordering = ['grade', 'order']
        verbose_name = '单元'
        verbose_name_plural = '单元列表'

    def __str__(self):
        return f"{self.grade} · {self.display_name}"


class Question(models.Model):
    """题库题目（单选）"""
    DIFFICULTY_CHOICES = [
        ('easy',   '容易'),
        ('medium', '中等'),
        ('hard',   '困难'),
    ]

    unit        = models.ForeignKey(Unit, on_delete=models.CASCADE, related_name='questions')
    difficulty  = models.CharField('难度', max_length=10, choices=DIFFICULTY_CHOICES, default='easy')
    category    = models.CharField('知识点分类', max_length=100, blank=True)   # 如 "网络层级结构"
    text        = models.TextField('题目正文')
    score       = models.PositiveSmallIntegerField('分值', default=2)          # 分值制：卷面满分 = 各题分值之和
    answer      = models.CharField('正确答案', max_length=1)                     # 'A'/'B'/'C'/'D'
    explanation = models.TextField('答案解析', blank=True)
    option_a    = models.CharField('选项A', max_length=500)
    option_b    = models.CharField('选项B', max_length=500)
    option_c    = models.CharField('选项C', max_length=500)
    option_d    = models.CharField('选项D', max_length=500)
    created_at  = models.DateTimeField(auto_now_add=True)
    updated_at  = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = '题目'
        verbose_name_plural = '题库'
        ordering = ['id']

    def __str__(self):
        return f"{self.unit.name} - {self.text[:30]}..."


class OperationScenario(models.Model):
    """操作题场景（大题包）。

    正式考试里一个场景（如「智慧校园」）会连着考 1 道单选 + 1 道连线 + 1 道匹配 + 1 道排序，
    场景名与背景说明整包共享，学生端只在组首呈现一次。
    """

    unit        = models.ForeignKey(Unit, on_delete=models.CASCADE, related_name='operation_scenarios')
    name        = models.CharField('场景名称', max_length=120)          # 如「智慧校园」
    intro       = models.TextField('场景说明', blank=True)               # 支持 Markdown / 图片，整包共享
    order       = models.IntegerField('排序', default=0)
    created_at  = models.DateTimeField(auto_now_add=True)
    updated_at  = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = '操作题场景'
        verbose_name_plural = '操作题场景'
        ordering = ['order', 'id']
        constraints = [
            models.UniqueConstraint(fields=['unit', 'name'], name='info_operation_scenario_unique'),
        ]

    def __str__(self):
        return f"{self.unit.display_name} · {self.name}"

    @property
    def question_count(self):
        return self.questions.count()

    @property
    def total_score(self):
        return sum(question.score for question in self.questions.all())


class OperationQuestion(models.Model):
    """操作题（单选 / 连线 / 匹配 / 排序 / HTML 编程）。结构与判分口径见 docs/prd/quiz-snapshot-v2.md。"""

    KIND_SINGLE_CHOICE = 'single_choice'    # 单选：四选一，场景包内的热身小题
    KIND_MATCH = 'match'              # 连线：左项 ↔ 右项
    KIND_CHOICE_MATCH = 'choice_match'  # 匹配：每空选一个选项
    KIND_ORDER = 'order'              # 排序：把打乱的步骤排回正确顺序
    # HTML 编程：学生本地改模板文件、只上传 HTML，服务端按编号空位判分（PRD 2026-12-08）
    KIND_HTML_PROGRAMMING = 'html_programming'
    KIND_CHOICES = [
        (KIND_SINGLE_CHOICE, '单选题'),
        (KIND_MATCH, '连线题'),
        (KIND_CHOICE_MATCH, '匹配题'),
        (KIND_ORDER, '排序题'),
        (KIND_HTML_PROGRAMMING, 'HTML 编程题'),
    ]
    DEFAULT_SCORE = {
        KIND_SINGLE_CHOICE: 2,
        KIND_MATCH: 4,
        KIND_CHOICE_MATCH: 3,
        KIND_ORDER: 2,
        KIND_HTML_PROGRAMMING: 6,
    }

    unit        = models.ForeignKey(Unit, on_delete=models.CASCADE, related_name='operation_questions')
    scenario    = models.ForeignKey(
        OperationScenario, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='questions', verbose_name='所属场景',
    )
    kind        = models.CharField('题型', max_length=20, choices=KIND_CHOICES, db_index=True)
    difficulty  = models.CharField('难度', max_length=10, choices=Question.DIFFICULTY_CHOICES, default='medium')
    category    = models.CharField('知识点分类', max_length=100, blank=True)
    text        = models.TextField('题目正文')          # 支持 Markdown（图片 / 代码块）
    payload_json = models.JSONField('题目素材')          # 作者态：left/right、groups、steps
    answer_json  = models.JSONField('正确答案')          # 作者态：下标形式，见契约文档
    score       = models.PositiveSmallIntegerField('分值', default=4)
    explanation = models.TextField('答案解析', blank=True)
    # HTML 编程题：指向当前生效的模板版本。其它题型恒为 NULL。
    # 删除版本时置空而不是删题——历史快照仍按它自己记录的版本 ID 取原件。
    html_revision = models.ForeignKey(
        'HtmlProgrammingRevision', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='current_for', verbose_name='当前 HTML 版本',
    )
    created_at  = models.DateTimeField(auto_now_add=True)
    updated_at  = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = '操作题'
        verbose_name_plural = '操作题库'
        ordering = ['id']
        indexes = [models.Index(fields=['kind', 'unit'], name='info_operation_kind_unit')]

    def __str__(self):
        return f"[{self.get_kind_display()}] {self.unit.name} - {self.text[:24]}..."

    @property
    def subitem_count(self):
        """小项数：连线对数 / 填空数 / 排序位置数 / HTML 空位数 / 单选 1 项。"""
        payload = self.payload_json or {}
        answer = self.answer_json or {}
        if self.kind == self.KIND_SINGLE_CHOICE:
            return 1
        if self.kind == self.KIND_MATCH:
            return len(answer.get('right_for_left') or payload.get('left') or [])
        if self.kind == self.KIND_CHOICE_MATCH:
            return len(payload.get('groups') or [])
        if self.kind == self.KIND_ORDER:
            return len(payload.get('steps') or [])
        if self.kind == self.KIND_HTML_PROGRAMMING:
            revision = self.html_revision
            return len(revision.rules_json or []) if revision else 0
        return 0


class QuizSession(models.Model):
    """老师发起的一场小测。学生开始时固化独立试卷快照。"""
    STATUS_DRAFT = 'draft'
    STATUS_OPEN = 'open'
    STATUS_CLOSED = 'closed'
    STATUS_CHOICES = [
        (STATUS_DRAFT, '未发布'),
        (STATUS_OPEN, '进行中'),
        (STATUS_CLOSED, '已关闭'),
    ]

    title           = models.CharField('小测标题', max_length=200)
    created_by      = models.ForeignKey(CustomUser, on_delete=models.CASCADE)
    units           = models.ManyToManyField(Unit, related_name='quiz_sessions')
    num_questions   = models.IntegerField('题目数量', default=0)   # 0 = 纯操作题小测
    operation_questions = models.ManyToManyField(
        OperationQuestion, blank=True, related_name='quiz_sessions', verbose_name='操作题',
    )
    difficulty_ratio = models.JSONField('难度比例', default=dict)   # {"easy":7,"medium":2,"hard":1}
    # ── 分块卷面分（PRD 2026-11-28）──
    # 0 表示未设置：沿用「题库每题分值直接累加」的口径，纯选择题场次等价于按题数等权。
    choice_points    = models.DecimalField('选择题总分', max_digits=6, decimal_places=1, default=0)
    operation_points = models.DecimalField('操作题总分', max_digits=6, decimal_places=1, default=0)
    time_limit      = models.IntegerField('时间限制(分钟)', null=True, blank=True)
    status           = models.CharField(
        '状态', max_length=10, choices=STATUS_CHOICES,
        default=STATUS_DRAFT, db_index=True,
    )
    opened_at        = models.DateTimeField('开放时间', null=True, blank=True)
    closed_at        = models.DateTimeField('关闭时间', null=True, blank=True)
    visible_grades  = models.JSONField('可见年级', default=list)    # [] 表示全部年级可见
    visible_classes = models.JSONField('可见班级', default=list)    # [] 表示所选年级全部班级可见
    # 答题分析目录：首次发布时冻结全量候选题；None 表示旧场次，读取时按需重建。
    analysis_catalog = models.JSONField('答题分析目录', null=True, blank=True, default=None)
    archived_at     = models.DateTimeField('删除归档时间', null=True, blank=True, db_index=True)
    # ── 海克斯抽卡（PRD 2026-11-23）──
    hex_enabled       = models.BooleanField('启用海克斯', default=True)
    # 默认关闭：沿用「仅首次作答抽卡、首答前问一次是否注入」的老规则。
    # 打开后每次重做都会重新抽卡，也不再询问是否注入。
    hex_repeat_draw   = models.BooleanField('重做也抽海克斯', default=False)
    hex_gold_rate     = models.PositiveSmallIntegerField('金色概率(%)', default=DEFAULT_GOLD_RATE)
    hex_purple_rate   = models.PositiveSmallIntegerField('紫色概率(%)', default=DEFAULT_PURPLE_RATE)
    hex_disabled_cards = models.JSONField('禁用的海克斯', default=list, blank=True)
    created_at      = models.DateTimeField(auto_now_add=True)
    updated_at      = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = '小测'
        verbose_name_plural = '小测管理'

    def __str__(self):
        return self.title

    @property
    def is_visible(self):
        """Temporary Python-level compatibility; status is the database source of truth."""
        return self.status == self.STATUS_OPEN

    @is_visible.setter
    def is_visible(self, value):
        self.status = self.STATUS_OPEN if value else self.STATUS_DRAFT

    @property
    def hex_asks_opt_in(self):
        """是否在答题前问学生「要不要注入海克斯」。

        只有「仅首次作答」的场次才问。开启「重做也抽」后不再询问，
        学生每次进入作答都直接抽卡，省掉一层弹窗。
        """
        return bool(self.hex_enabled and not self.hex_repeat_draw)


class QuizSubmission(models.Model):
    """学生小测作答。名称为兼容存量表，领域含义为 attempt。"""
    STATUS_IN_PROGRESS = 'in_progress'
    STATUS_SUBMITTED = 'submitted'
    STATUS_TIMED_OUT = 'timed_out'
    STATUS_RESET = 'reset'
    STATUS_SUPERSEDED = 'superseded'
    STATUS_CHOICES = [
        (STATUS_IN_PROGRESS, '作答中'),
        (STATUS_SUBMITTED, '已提交'),
        (STATUS_TIMED_OUT, '已超时'),
        (STATUS_RESET, '已重置'),
        (STATUS_SUPERSEDED, '历史记录'),
    ]

    user          = models.ForeignKey(CustomUser, on_delete=models.CASCADE)
    session       = models.ForeignKey(QuizSession, on_delete=models.CASCADE)
    grade         = models.CharField('学生年级', max_length=20, blank=True, default='')  # 提交时快照
    class_num_snapshot = models.CharField('班级快照', max_length=20, blank=True, default='')
    student_number_snapshot = models.CharField('学号快照', max_length=50, blank=True, default='')
    status        = models.CharField(
        '作答状态', max_length=20, choices=STATUS_CHOICES,
        default=STATUS_SUBMITTED, db_index=True,
    )
    attempt_no    = models.PositiveIntegerField('作答序号', default=1)
    current_marker = models.BooleanField('当前有效标记', null=True, blank=True, default=True)
    snapshot_version = models.PositiveSmallIntegerField('快照版本', default=0)
    snapshot_json = models.JSONField('试卷快照', null=True, blank=True)
    score         = models.FloatField('得分', null=True, blank=True)  # 百分比，如 85.0
    correct_count = models.IntegerField('正确题数', null=True, blank=True)
    total_count   = models.IntegerField('总题数', null=True, blank=True)
    answers_json  = models.TextField('学生答案')
    answer_revision = models.PositiveIntegerField('答案版本', default=0)
    started_at    = models.DateTimeField('开始时间', null=True, blank=True)
    deadline_at   = models.DateTimeField('截止时间', null=True, blank=True)
    submitted_at  = models.DateTimeField('提交时间', null=True, blank=True, default=timezone.now)
    updated_at    = models.DateTimeField('更新时间', auto_now=True)
    reset_at      = models.DateTimeField('重置时间', null=True, blank=True)
    reset_by      = models.ForeignKey(
        CustomUser, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='reset_quiz_attempts', verbose_name='重置教师',
    )
    reset_reason  = models.CharField('重置原因', max_length=300, blank=True, default='')
    # ── 海克斯抽卡（PRD 2026-11-23）──
    # 是否注入海克斯能量：None=还没选，True=注入，False=老实答题。
    # 只在首次作答（attempt_no=1）时询问一次，之后的重做沿用同一决定。
    hex_opt_in    = models.BooleanField('注入海克斯能量', null=True, blank=True, default=None)
    hex_card      = models.CharField('海克斯卡', max_length=40, blank=True, default='')
    hex_rarity    = models.CharField('稀有度', max_length=10, blank=True, default='')
    hex_drawn_at  = models.DateTimeField('抽卡时间', null=True, blank=True)
    hex_effects   = models.JSONField('海克斯生效参数', default=dict, blank=True)
    raw_score     = models.FloatField('原始分（未加成）', null=True, blank=True)
    # 卷面分（分块给分口径）：points 为实际得分、max_points 为本卷满分，score 仍是百分制供积分使用
    points        = models.FloatField('卷面得分', null=True, blank=True)
    max_points    = models.FloatField('卷面满分', null=True, blank=True)

    class Meta:
        ordering = ['-submitted_at']
        verbose_name = '小测提交'
        verbose_name_plural = '小测提交记录'
        constraints = [
            models.UniqueConstraint(
                fields=['user', 'session', 'attempt_no'],
                name='info_quiz_unique_attempt_no',
            ),
            models.UniqueConstraint(
                fields=['user', 'session', 'current_marker'],
                name='info_quiz_unique_current_attempt',
            ),
            models.CheckConstraint(
                condition=(models.Q(current_marker=True) | models.Q(current_marker__isnull=True)),
                name='info_quiz_current_true_or_null',
            ),
        ]
        indexes = [
            models.Index(fields=['session', 'status'], name='info_quiz_session_status'),
            models.Index(fields=['status', 'deadline_at'], name='info_quiz_status_deadline'),
            models.Index(fields=['grade', 'session'], name='info_quiz_grade_session'),
        ]

    def __str__(self):
        score = '-' if self.score is None else self.score
        return f"{self.user.display_name} - {self.session.title}: {score}分"

    @property
    def answers(self):
        import json
        try:
            value = json.loads(self.answers_json or '{}')
        except (TypeError, ValueError):
            return {}
        return value if isinstance(value, dict) else {}


class HexRedrawCoupon(models.Model):
    """每生每场可领取一次，领到的券可在后续任意信息科技小测使用。"""

    user = models.ForeignKey(CustomUser, on_delete=models.CASCADE)
    session = models.ForeignKey(QuizSession, on_delete=models.CASCADE)
    awarded_attempt = models.OneToOneField(
        QuizSubmission, on_delete=models.CASCADE, related_name='hex_redraw_coupon',
    )
    consumed_at = models.DateTimeField(null=True, blank=True)
    consumed_attempt = models.ForeignKey(
        QuizSubmission, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='used_hex_coupons',
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['user', 'session'], name='info_hex_coupon_once_per_session'),
        ]
        indexes = [models.Index(fields=['user', 'consumed_at'], name='info_hex_coupon_available')]


class HtmlProgrammingRevision(models.Model):
    """HTML 编程题的一次模板版本（PRD 2026-12-08）。

    与题目解耦：只记 `question_id` 整数、不建外键，所以题库删题不会连带销毁原件，
    历史快照按自己记录的 `revision_id` 仍能取到当时的模板和判分规则。
    """

    question_id       = models.PositiveIntegerField('所属操作题', db_index=True)
    version           = models.PositiveIntegerField('版本号', default=1)
    template_name     = models.CharField('模板文件名', max_length=200)
    template_bytes    = models.BinaryField('模板内容')
    template_sha256   = models.CharField('模板摘要', max_length=64)
    # 备用素材包：只在需要图片等本地素材时提供，老师课前一般直接下发文件夹。
    asset_zip_name    = models.CharField('素材包文件名', max_length=200, blank=True, default='')
    asset_zip_bytes   = models.BinaryField('素材包内容', null=True, blank=True)
    asset_zip_sha256  = models.CharField('素材包摘要', max_length=64, blank=True, default='')
    desktop_folder    = models.CharField('桌面文件夹名', max_length=200, blank=True, default='')
    open_hint         = models.TextField('打开路径说明', blank=True, default='')
    # 相对于模板所在目录的资源清单，如 ["images/student.jpg"]，路径比较的白名单
    assets            = models.JSONField('素材清单', default=list, blank=True)
    # 编译后的逐空规则，见 html_grading.compile_template
    rules_json        = models.JSONField('逐空规则', default=list)
    rules_version     = models.CharField('规则版本', max_length=40, default='html5lib-1')
    created_at        = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'HTML 模板版本'
        verbose_name_plural = 'HTML 模板版本'
        ordering = ['question_id', '-version']
        constraints = [
            models.UniqueConstraint(
                fields=['question_id', 'version'], name='info_html_revision_unique',
            ),
        ]

    def __str__(self):
        return f'题 {self.question_id} · v{self.version} · {self.template_name}'

    @property
    def blank_count(self):
        return len(self.rules_json or [])


class HtmlQuizUpload(models.Model):
    """一次作答里某道 HTML 题当前有效的文件（PRD 2026-12-08）。

    每次上传覆盖同一行并递增 `version`，旧内容不保留——学生只可能交一份有效答案。
    原始字节单独存放，`QuizSubmission.answers_json` 里只留摘要，判分和答题分析
    因此不需要加载二进制附件。
    """

    attempt     = models.ForeignKey(
        QuizSubmission, on_delete=models.CASCADE, related_name='html_uploads',
    )
    item_id     = models.CharField('快照题目标识', max_length=64, db_index=True)
    revision_id = models.PositiveIntegerField('模板版本', null=True, blank=True)
    file_bytes  = models.BinaryField('文件内容')
    filename    = models.CharField('文件名', max_length=200)
    sha256      = models.CharField('文件摘要', max_length=64)
    version     = models.PositiveIntegerField('文件版本', default=1)
    saved_at    = models.DateTimeField('保存时间', default=timezone.now)

    class Meta:
        verbose_name = 'HTML 作答文件'
        verbose_name_plural = 'HTML 作答文件'
        ordering = ['-saved_at']
        constraints = [
            models.UniqueConstraint(fields=['attempt', 'item_id'], name='info_html_upload_unique'),
        ]

    def __str__(self):
        return f'{self.attempt_id} · {self.item_id} · v{self.version} · {self.filename}'


class HexEvent(models.Model):
    """海克斯调用审计：抽卡、查询、揭示、改卷、刷新。

    存在的意义是限次与防刷（例如明灯同一题最多 3 次），也用于老师端统计每张卡的实际抽中次数。
    """

    ACTION_DRAW = 'draw'
    ACTION_REDRAW = 'redraw'
    ACTION_PEEK = 'peek'
    ACTION_REVEAL = 'reveal'
    ACTION_RESHAPE = 'reshape'
    ACTION_USE = 'use'
    ACTION_CHOICES = [
        (ACTION_DRAW, '抽卡'),
        (ACTION_REDRAW, '积分刷新'),
        (ACTION_PEEK, '查询结论'),
        (ACTION_REVEAL, '揭示答案'),
        (ACTION_RESHAPE, '改写试卷'),
        (ACTION_USE, '使用效果'),
    ]

    attempt   = models.ForeignKey(
        QuizSubmission, on_delete=models.CASCADE, related_name='hex_events',
    )
    card      = models.CharField('海克斯卡', max_length=40, blank=True, default='')
    action    = models.CharField('动作', max_length=20, choices=ACTION_CHOICES)
    payload   = models.JSONField('参数', default=dict, blank=True)
    created_at = models.DateTimeField('时间', auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-id']
        verbose_name = '海克斯事件'
        verbose_name_plural = '海克斯事件'
        indexes = [
            models.Index(fields=['attempt', 'action'], name='info_hex_attempt_action'),
            models.Index(fields=['card'], name='info_hex_card'),
        ]

    def __str__(self):
        return f"{self.attempt_id} · {self.card or '-'} · {self.action}"
