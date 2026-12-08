import json

from django.db.models import Count, Q
from rest_framework import serializers
from school_platform.question_images import externalize_inline_images
from .models import Unit, Question, OperationQuestion, OperationScenario, QuizSession, QuizSubmission
from .operation_import import KIND_ALIASES, OperationImportError, normalize_question, validate_operation
from .hex_cards import DEFAULT_GOLD_RATE, DEFAULT_PURPLE_RATE, NORMAL_RATE_TOTAL
from users.grade_levels import normalize_grade
from users.scopes import TeacherScopeError, require_teacher_grade, scope_by_grade

# 一份试卷最多几百道题，答案不该超过这个规模；超了直接 400，避免脏数据写库
MAX_ANSWER_ITEMS = 200
MAX_ANSWER_BYTES = 64 * 1024


def difficulty_counts(queryset):
    """按难度统计题量，供组卷界面提示各档库存够不够。"""
    counts = {'easy': 0, 'medium': 0, 'hard': 0}
    for row in queryset.values('difficulty').annotate(total=Count('id')):
        key = row['difficulty']
        if key in counts:
            counts[key] = row['total']
    return counts


class UnitSerializer(serializers.ModelSerializer):
    question_count = serializers.SerializerMethodField()
    operation_question_count = serializers.SerializerMethodField()
    operation_scenario_count = serializers.SerializerMethodField()
    difficulty_counts = serializers.SerializerMethodField()
    sections = serializers.SerializerMethodField()

    class Meta:
        model = Unit
        fields = [
            'id', 'grade', 'parent', 'name', 'display_name', 'order',
            'question_count', 'operation_question_count', 'operation_scenario_count',
            'difficulty_counts', 'sections',
        ]

    def get_difficulty_counts(self, obj):
        queryset = Question.objects.filter(unit_id=obj.pk)
        if obj.parent_id is None:
            queryset = Question.objects.filter(Q(unit_id=obj.pk) | Q(unit__parent_id=obj.pk))
        return difficulty_counts(queryset)

    def get_question_count(self, obj):
        # 大单元本身不挂题，题都在小节里，所以大单元要累加子节点，否则列表永远显示 0
        count = obj.questions.count()
        if obj.parent_id is None:
            count += Question.objects.filter(unit__parent=obj).count()
        return count

    def get_operation_question_count(self, obj):
        count = obj.operation_questions.count()
        if obj.parent_id is None:
            count += OperationQuestion.objects.filter(unit__parent=obj).count()
        return count

    def get_operation_scenario_count(self, obj):
        count = obj.operation_scenarios.count()
        if obj.parent_id is None:
            count += OperationScenario.objects.filter(unit__parent=obj).count()
        return count

    def get_sections(self, obj):
        # 只返回小节（parent 不为空）
        sections = obj.sections.all().order_by('order')
        return UnitSectionSerializer(sections, many=True).data


class UnitSectionSerializer(serializers.ModelSerializer):
    """小节的简化序列化（不含递归sections）"""
    question_count = serializers.IntegerField(source='questions.count', read_only=True)
    operation_question_count = serializers.IntegerField(source='operation_questions.count', read_only=True)
    operation_scenario_count = serializers.IntegerField(source='operation_scenarios.count', read_only=True)
    difficulty_counts = serializers.SerializerMethodField()

    class Meta:
        model = Unit
        fields = [
            'id', 'grade', 'parent', 'name', 'display_name', 'order',
            'question_count', 'operation_question_count', 'operation_scenario_count',
            'difficulty_counts',
        ]

    def get_difficulty_counts(self, obj):
        return difficulty_counts(obj.questions.all())


class QuestionSerializer(serializers.ModelSerializer):
    unit_name = serializers.CharField(source='unit.display_name', read_only=True)
    big_unit_name = serializers.SerializerMethodField()
    grade = serializers.CharField(source='unit.grade', read_only=True)

    class Meta:
        model = Question
        fields = [
            'id', 'unit', 'grade', 'unit_name', 'big_unit_name', 'difficulty', 'category',
            'text', 'score', 'answer', 'explanation',
            'option_a', 'option_b', 'option_c', 'option_d',
            'created_at', 'updated_at'
        ]

    def get_big_unit_name(self, obj):
        if obj.unit.parent:
            return obj.unit.parent.display_name
        return ''


class QuestionCreateSerializer(serializers.Serializer):
    """新增/编辑单题"""
    unit = serializers.CharField()           # 传单元 name，如 "第四单元"
    grade = serializers.CharField(required=False, write_only=True)
    difficulty = serializers.ChoiceField(choices=['easy', 'medium', 'hard'], default='easy')
    category = serializers.CharField(required=False, default='', allow_blank=True)
    text = serializers.CharField()
    score = serializers.IntegerField(required=False, min_value=1, max_value=100)
    option_a = serializers.CharField()
    option_b = serializers.CharField()
    option_c = serializers.CharField()
    option_d = serializers.CharField()
    answer = serializers.ChoiceField(choices=['A', 'B', 'C', 'D'])
    explanation = serializers.CharField(required=False, default='', allow_blank=True)

    def validate_unit(self, value):
        try:
            units = Unit.objects.filter(name=value)
            grade = self.initial_data.get('grade')
            if grade:
                units = units.filter(grade=normalize_grade(grade))
            request = self.context.get('request')
            if request:
                units = scope_by_grade(units, request.user)
            unit = units.get()
            return unit
        except (Unit.DoesNotExist, Unit.MultipleObjectsReturned):
            raise serializers.ValidationError(f"单元 '{value}' 不存在，请先创建单元")

    def create(self, validated_data):
        unit = validated_data.pop('unit')
        validated_data.pop('grade', None)
        return Question.objects.create(unit=unit, **validated_data)

    def update(self, instance, validated_data):
        unit = validated_data.pop('unit')
        validated_data.pop('grade', None)
        validated_data['unit'] = unit
        for key, value in validated_data.items():
            setattr(instance, key, value)
        instance.save()
        return instance


class QuestionImportSerializer(serializers.Serializer):
    """批量导入 JSON"""
    unit = serializers.CharField()                    # 单元 name（小节 name）
    unit_display_name = serializers.CharField(required=False, default='')
    grade = serializers.CharField(required=False, default='七年级')  # 用于唯一定位同名单元
    questions = serializers.ListField(child=serializers.DictField())

    def validate_questions(self, value):
        if not value:
            raise serializers.ValidationError("题目列表不能为空")
        return value

    def validate(self, data):
        unit_name = data['unit']
        unit_display = data.get('unit_display_name', '')
        try:
            grade = normalize_grade(data.get('grade', '七年级'))
            request = self.context.get('request')
            if request:
                require_teacher_grade(request.user, grade)
        except Exception as exc:
            raise serializers.ValidationError({'grade': str(exc)}) from exc
        data['grade'] = grade

        # 用 name + grade 唯一定位（解决七年级/八年级单元 name 相同的问题）
        unit, created = Unit.objects.update_or_create(
            name=unit_name,
            grade=grade,
            defaults={'display_name': unit_display or unit_name}
        )
        data['unit'] = unit
        data['unit_created'] = created
        return data

    def create(self, validated_data):
        unit = validated_data['unit']
        imported = 0
        errors = []

        for i, q in enumerate(validated_data['questions']):
            try:
                opts = q.get('options', [])
                opt_map = {}
                for o in opts:
                    key = o.get('key', '').upper()
                    if key in ('A', 'B', 'C', 'D'):
                        opt_map[key] = o.get('text', '')

                Question.objects.create(
                    unit=unit,
                    difficulty=q.get('difficulty', 'easy'),
                    category=q.get('category', ''),
                    # JSON 里可以直接内嵌 data:image/...;base64，这里转存成 media 地址
                    text=externalize_inline_images(q.get('text', '')),
                    answer=q.get('answer', 'A'),
                    explanation=externalize_inline_images(q.get('explanation', '')),
                    option_a=externalize_inline_images(opt_map.get('A', '')),
                    option_b=externalize_inline_images(opt_map.get('B', '')),
                    option_c=externalize_inline_images(opt_map.get('C', '')),
                    option_d=externalize_inline_images(opt_map.get('D', '')),
                )
                imported += 1
            except Exception as e:
                errors.append(f"第{i+1}题: {str(e)}")

        return {'imported': imported, 'errors': errors}


# ─── OperationQuestion Serializers ───────────────────────────────────────────

def _externalize_payload(payload):
    """操作题素材里的文字也允许内嵌 base64 图片，写库前统一转成 media 地址。"""
    if isinstance(payload, str):
        return externalize_inline_images(payload)
    if isinstance(payload, list):
        return [_externalize_payload(item) for item in payload]
    if isinstance(payload, dict):
        return {key: _externalize_payload(value) for key, value in payload.items()}
    return payload


class OperationQuestionSerializer(serializers.ModelSerializer):
    unit_name = serializers.CharField(source='unit.display_name', read_only=True)
    unit_code = serializers.CharField(source='unit.name', read_only=True)
    big_unit_name = serializers.SerializerMethodField()
    grade = serializers.CharField(source='unit.grade', read_only=True)
    kind_label = serializers.CharField(source='get_kind_display', read_only=True)
    subitem_count = serializers.IntegerField(read_only=True)
    scenario_name = serializers.CharField(source='scenario.name', read_only=True, default='')
    html_detail = serializers.SerializerMethodField()

    class Meta:
        model = OperationQuestion
        fields = [
            'id', 'unit', 'unit_code', 'grade', 'unit_name', 'big_unit_name',
            'scenario', 'scenario_name',
            'kind', 'kind_label', 'difficulty', 'category', 'text',
            'payload_json', 'answer_json', 'score', 'subitem_count', 'explanation',
            'html_detail', 'created_at', 'updated_at',
        ]

    def get_big_unit_name(self, obj):
        return obj.unit.parent.display_name if obj.unit.parent else ''

    def get_html_detail(self, obj):
        """HTML 题的模板与逐空规则。其它题型返回 None。

        规则里带参考答案，只给教师端用；学生端走 `student_snapshot_questions` 的白名单。
        """
        if obj.kind != OperationQuestion.KIND_HTML_PROGRAMMING:
            return None
        revision = obj.html_revision
        if revision is None:
            return None
        return {
            'revision_id': revision.pk,
            'version': revision.version,
            'template_name': revision.template_name,
            'template_sha256': revision.template_sha256,
            'asset_zip_name': revision.asset_zip_name,
            'has_zip': bool(revision.asset_zip_bytes),
            'desktop_folder': revision.desktop_folder,
            'open_hint': revision.open_hint,
            'assets': list(revision.assets or []),
            'rules': [dict(rule) for rule in (revision.rules_json or [])],
            'rules_version': revision.rules_version,
        }


class OperationQuestionCreateSerializer(serializers.Serializer):
    """新增/编辑单道操作题。payload/answer 用契约文档里的下标结构。"""
    unit = serializers.CharField()
    scenario = serializers.IntegerField(required=False, allow_null=True)
    grade = serializers.CharField(required=False, write_only=True)
    kind = serializers.ChoiceField(choices=[choice[0] for choice in OperationQuestion.KIND_CHOICES])
    text = serializers.CharField()
    payload = serializers.JSONField()
    answer = serializers.JSONField()
    score = serializers.IntegerField(required=False, min_value=1, max_value=100)
    difficulty = serializers.ChoiceField(choices=['easy', 'medium', 'hard'], default='medium')
    category = serializers.CharField(required=False, default='', allow_blank=True)
    explanation = serializers.CharField(required=False, default='', allow_blank=True)

    def validate_unit(self, value):
        try:
            units = Unit.objects.filter(name=value)
            grade = self.initial_data.get('grade')
            if grade:
                units = units.filter(grade=normalize_grade(grade))
            request = self.context.get('request')
            if request:
                units = scope_by_grade(units, request.user)
            return units.get()
        except (Unit.DoesNotExist, Unit.MultipleObjectsReturned):
            raise serializers.ValidationError(f"单元 '{value}' 不存在，请先创建单元")

    def validate(self, attrs):
        kind = attrs['kind']
        if kind == OperationQuestion.KIND_HTML_PROGRAMMING:
            # HTML 题要带模板文件和多空规则，只能走 multipart 表单，JSON 提交会丢配置
            raise serializers.ValidationError({
                'kind': 'HTML 编程题需要上传模板文件，请用「HTML 题」表单保存',
            })
        try:
            payload, answer = validate_operation(kind, attrs.get('payload'), attrs.get('answer'))
        except OperationImportError as exc:
            raise serializers.ValidationError({'payload': str(exc)}) from exc
        attrs['payload'] = payload
        attrs['answer'] = answer
        attrs['text'] = externalize_inline_images(attrs.get('text', ''))
        attrs['explanation'] = externalize_inline_images(attrs.get('explanation', ''))
        attrs.pop('grade', None)
        if 'scenario' in attrs:
            attrs['scenario'] = self._resolve_scenario(attrs.get('scenario'), attrs.get('unit'))
        if not attrs.get('score'):
            attrs['score'] = OperationQuestion.DEFAULT_SCORE[kind]
        return attrs

    def _resolve_scenario(self, scenario_id, unit):
        if not scenario_id:
            return None
        try:
            scenario = OperationScenario.objects.get(pk=scenario_id)
        except OperationScenario.DoesNotExist:
            raise serializers.ValidationError({'scenario': '场景不存在'})
        if unit and scenario.unit_id != unit.id:
            raise serializers.ValidationError({'scenario': '场景与题目所属小节不一致'})
        return scenario

    def create(self, validated_data):
        unit = validated_data.pop('unit')
        return OperationQuestion.objects.create(
            unit=unit,
            payload_json=validated_data.pop('payload'),
            answer_json=validated_data.pop('answer'),
            **validated_data,
        )

    def update(self, instance, validated_data):
        unit = validated_data.pop('unit', instance.unit)
        payload = validated_data.pop('payload', None)
        answer = validated_data.pop('answer', None)
        instance.unit = unit
        if payload is not None:
            instance.payload_json = payload
        if answer is not None:
            instance.answer_json = answer
        for key, value in validated_data.items():
            setattr(instance, key, value)
        instance.save()
        return instance


class OperationQuestionImportSerializer(serializers.Serializer):
    """批量导入操作题 JSON。支持原始题库格式（type/leftItems/answer）与归一格式。"""
    unit = serializers.CharField()                    # 小节 name
    unit_display_name = serializers.CharField(required=False, default='')
    big_unit = serializers.CharField(required=False, default='')          # 大单元 name（可选）
    big_unit_display_name = serializers.CharField(required=False, default='')
    grade = serializers.CharField(required=False, default='七年级')
    scenario = serializers.CharField(required=False, default='', allow_blank=True)   # 场景名（可选）
    scenario_intro = serializers.CharField(required=False, default='', allow_blank=True)
    questions = serializers.ListField(child=serializers.DictField())

    def validate_questions(self, value):
        if not value:
            raise serializers.ValidationError('题目列表不能为空')
        return value

    def validate(self, data):
        try:
            grade = normalize_grade(data.get('grade', '七年级'))
            request = self.context.get('request')
            if request:
                require_teacher_grade(request.user, grade)
        except Exception as exc:
            raise serializers.ValidationError({'grade': str(exc)}) from exc
        data['grade'] = grade

        parent = None
        big_unit = (data.get('big_unit') or '').strip()
        if big_unit:
            parent, _ = Unit.objects.update_or_create(
                name=big_unit, grade=grade, parent__isnull=True,
                defaults={'display_name': data.get('big_unit_display_name') or big_unit},
            )
        unit, created = Unit.objects.get_or_create(
            name=data['unit'], grade=grade,
            defaults={
                'display_name': data.get('unit_display_name') or data['unit'],
                'parent': parent,
            },
        )
        if not created:
            # 小节已存在时只更新调用方明确给出的字段：
            # 不传 big_unit 就不动归属，否则会把小节从原来的大单元里摘出来。
            changed = []
            if parent is not None and unit.parent_id != parent.id:
                unit.parent = parent
                changed.append('parent')
            display_name = data.get('unit_display_name')
            if display_name and unit.display_name != display_name:
                unit.display_name = display_name
                changed.append('display_name')
            if changed:
                unit.save(update_fields=changed)
        data['unit'] = unit
        data['unit_created'] = created

        # 场景（可选）：同一个 JSON 里的题目落在同一个场景包里
        scenario_name = (data.get('scenario') or '').strip()
        scenario = None
        if scenario_name:
            scenario, _ = OperationScenario.objects.get_or_create(
                unit=unit, name=scenario_name,
                defaults={'intro': externalize_inline_images(data.get('scenario_intro') or '')},
            )
        data['scenario'] = scenario
        return data

    def create(self, validated_data):
        unit = validated_data['unit']
        scenario = validated_data.get('scenario')
        imported = 0
        skipped = 0
        errors = []

        for index, raw in enumerate(validated_data['questions'], start=1):
            try:
                fields = normalize_question(raw)
                fields['text'] = externalize_inline_images(fields['text'])
                fields['explanation'] = externalize_inline_images(fields['explanation'])
                fields['payload_json'] = _externalize_payload(fields['payload_json'])
                OperationQuestion.objects.create(unit=unit, scenario=scenario, **fields)
                imported += 1
            except Exception as exc:  # 单题失败不影响整批
                errors.append(f'第{index}题: {exc}')

        return {'imported': imported, 'skipped': skipped, 'errors': errors}


class OperationScenarioSerializer(serializers.ModelSerializer):
    """场景（大题包）读取：含场景内全部小题与题型构成。"""
    unit_code = serializers.CharField(source='unit.name', read_only=True)
    unit_name = serializers.CharField(source='unit.display_name', read_only=True)
    grade = serializers.CharField(source='unit.grade', read_only=True)
    questions = serializers.SerializerMethodField()
    question_count = serializers.SerializerMethodField()
    total_score = serializers.SerializerMethodField()
    kind_summary = serializers.SerializerMethodField()

    class Meta:
        model = OperationScenario
        fields = [
            'id', 'unit', 'unit_code', 'unit_name', 'grade',
            'name', 'intro', 'order',
            'questions', 'question_count', 'total_score', 'kind_summary',
            'created_at', 'updated_at',
        ]

    def _questions(self, obj):
        # 走 prefetch 缓存；没预取时退回按 id 排序（出题顺序）
        return sorted(obj.questions.all(), key=lambda item: item.pk)

    def get_questions(self, obj):
        return OperationQuestionSerializer(self._questions(obj), many=True).data

    def get_question_count(self, obj):
        return len(self._questions(obj))

    def get_total_score(self, obj):
        return sum(question.score for question in self._questions(obj))

    def get_kind_summary(self, obj):
        summary = {}
        for question in self._questions(obj):
            summary[question.kind] = summary.get(question.kind, 0) + 1
        return summary


class OperationScenarioCreateSerializer(serializers.Serializer):
    """新建/编辑场景。questions 传了就按列表全量同步（带 id 的更新、无 id 的新建、缺的删除）。"""
    unit = serializers.CharField()
    grade = serializers.CharField(required=False, default='')
    name = serializers.CharField(max_length=120)
    intro = serializers.CharField(required=False, default='', allow_blank=True)
    order = serializers.IntegerField(required=False, default=0)
    questions = serializers.ListField(child=serializers.DictField(), required=False)

    def validate_unit(self, value):
        try:
            units = Unit.objects.filter(name=value)
            grade = self.initial_data.get('grade')
            if grade:
                units = units.filter(grade=normalize_grade(grade))
            request = self.context.get('request')
            if request:
                units = scope_by_grade(units, request.user)
            return units.get()
        except (Unit.DoesNotExist, Unit.MultipleObjectsReturned):
            raise serializers.ValidationError(f"单元 '{value}' 不存在，请先创建单元")

    def validate(self, attrs):
        unit = attrs['unit']
        attrs.pop('grade', None)
        name = (attrs.get('name') or '').strip()
        if not name:
            raise serializers.ValidationError({'name': '场景名称不能为空'})
        attrs['name'] = name
        attrs['intro'] = externalize_inline_images(attrs.get('intro') or '')

        duplicated = OperationScenario.objects.filter(unit=unit, name=name)
        if self.instance:
            duplicated = duplicated.exclude(pk=self.instance.pk)
        if duplicated.exists():
            raise serializers.ValidationError({'name': f'「{unit.display_name}」下已有同名场景'})

        questions = attrs.get('questions')
        if questions is not None:
            attrs['questions'] = [
                self._normalize_item(item, index) for index, item in enumerate(questions, start=1)
            ]
        return attrs

    def _normalize_item(self, raw, index):
        raw_kind = str(raw.get('kind') or raw.get('type') or '').strip()
        kind = KIND_ALIASES.get(raw_kind) or KIND_ALIASES.get(raw_kind.lower()) or raw_kind
        if kind not in dict(OperationQuestion.KIND_CHOICES):
            raise serializers.ValidationError({f'questions[{index}]': f'不支持的题型：{raw_kind or "未填写"}'})

        payload = raw.get('payload') if raw.get('payload') is not None else raw.get('payload_json')
        answer = raw.get('answer') if raw.get('answer') is not None else raw.get('answer_json')
        try:
            payload, answer = validate_operation(kind, payload, answer)
        except OperationImportError as exc:
            raise serializers.ValidationError({f'questions[{index}]': str(exc)}) from exc

        text = str(raw.get('text') or '').strip()
        if not text:
            raise serializers.ValidationError({f'questions[{index}]': '题干不能为空'})

        try:
            score = int(raw.get('score') or 0)
        except (TypeError, ValueError):
            score = 0
        item = {
            'kind': kind,
            'text': externalize_inline_images(text),
            'payload_json': _externalize_payload(payload),
            'answer_json': answer,
            'score': score if score > 0 else OperationQuestion.DEFAULT_SCORE[kind],
            'difficulty': raw.get('difficulty') if raw.get('difficulty') in ('easy', 'medium', 'hard') else 'medium',
            'category': str(raw.get('category') or '')[:100],
            'explanation': externalize_inline_images(str(raw.get('explanation') or '')),
        }
        if raw.get('id'):
            item['id'] = int(raw['id'])
        return item

    def create(self, validated_data):
        unit = validated_data.pop('unit')
        questions = validated_data.pop('questions', []) or []
        scenario = OperationScenario.objects.create(unit=unit, **validated_data)
        for item in questions:
            item.pop('id', None)
            OperationQuestion.objects.create(unit=unit, scenario=scenario, **item)
        return scenario

    def update(self, instance, validated_data):
        unit = validated_data.pop('unit', instance.unit)
        questions = validated_data.pop('questions', None)
        instance.unit = unit
        for key, value in validated_data.items():
            setattr(instance, key, value)
        instance.save()

        if questions is not None:
            kept = []
            for item in questions:
                question_id = item.pop('id', None)
                existing = None
                if question_id:
                    existing = OperationQuestion.objects.filter(pk=question_id, scenario=instance).first()
                if existing:
                    for key, value in item.items():
                        setattr(existing, key, value)
                    existing.unit = unit
                    existing.save()
                    kept.append(existing.pk)
                else:
                    created = OperationQuestion.objects.create(unit=unit, scenario=instance, **item)
                    kept.append(created.pk)
            OperationQuestion.objects.filter(scenario=instance).exclude(pk__in=kept).delete()
        return instance


# ─── QuizSession Serializers ──────────────────────────────────────────────────

class QuizSessionSerializer(serializers.ModelSerializer):
    """小测详情（完整，含关联单元与操作题）"""
    units = serializers.SerializerMethodField()
    unit_names = serializers.SerializerMethodField()
    big_unit_names = serializers.SerializerMethodField()
    section_names = serializers.SerializerMethodField()
    grade = serializers.SerializerMethodField()   # visible_grades[0] 或第一个单元的年级
    submission_count = serializers.SerializerMethodField()
    is_visible = serializers.SerializerMethodField()
    operation_questions = serializers.SerializerMethodField()
    operation_question_count = serializers.SerializerMethodField()
    total_question_count = serializers.SerializerMethodField()
    choice_points = serializers.SerializerMethodField()
    operation_points = serializers.SerializerMethodField()
    paper_points = serializers.SerializerMethodField()

    class Meta:
        model = QuizSession
        fields = [
            'id', 'title', 'created_by', 'units', 'unit_names', 'big_unit_names', 'section_names', 'grade',
            'num_questions', 'operation_questions', 'operation_question_count', 'total_question_count',
            'choice_points', 'operation_points', 'paper_points',
            'difficulty_ratio', 'time_limit',
            'status', 'is_visible', 'visible_grades', 'visible_classes', 'submission_count',
            'hex_enabled', 'hex_repeat_draw', 'hex_gold_rate', 'hex_purple_rate', 'hex_disabled_cards',
            'opened_at', 'closed_at', 'archived_at',
            'created_at', 'updated_at'
        ]

    def get_choice_points(self, obj):
        return float(obj.choice_points or 0)

    def get_operation_points(self, obj):
        return float(obj.operation_points or 0)

    def get_paper_points(self, obj):
        """卷面满分预览：设了就用设置值，没设就按题库分值累加（选择题按默认 2 分算）。"""
        from .quiz_snapshot import paper_points_preview

        return paper_points_preview(
            obj,
            choice_count=obj.num_questions or 0,
            operation_questions=list(obj.operation_questions.all()),
        )


    def get_operation_questions(self, obj):
        # 编辑弹窗要按 id 回填勾选状态；用 .all() 才能吃到 prefetch_related 的缓存
        return [question.pk for question in obj.operation_questions.all()]

    def get_operation_question_count(self, obj):
        return len(self.get_operation_questions(obj))

    def get_total_question_count(self, obj):
        return (obj.num_questions or 0) + self.get_operation_question_count(obj)

    def get_is_visible(self, obj):
        return obj.status == QuizSession.STATUS_OPEN

    def get_submission_count(self, obj):
        return obj.quizsubmission_set.filter(
            status__in=(QuizSubmission.STATUS_SUBMITTED, QuizSubmission.STATUS_TIMED_OUT),
        ).values('user_id').distinct().count()

    def get_units(self, obj):
        return [u.id for u in obj.units.all()]

    def get_unit_names(self, obj):
        return [u.display_name for u in obj.units.all()]

    def get_big_unit_names(self, obj):
        seen = set()
        result = []
        for u in obj.units.all():
            if u.parent and u.parent.id not in seen:
                seen.add(u.parent.id)
                result.append(u.parent.display_name)
        return result

    def get_section_names(self, obj):
        # 小节：所有非根单元（即 parent 不为空的）
        return [u.display_name for u in obj.units.all() if u.parent]

    def get_grade(self, obj):
        if obj.visible_grades:
            return obj.visible_grades[0]
        first_unit = obj.units.first()
        if first_unit:
            return first_unit.grade
        # 纯操作题小测没有关联小节，年级跟操作题所在小节走
        first_operation = obj.operation_questions.select_related('unit').first()
        return first_operation.unit.grade if first_operation else '七年级'


class QuizSessionCreateSerializer(serializers.Serializer):
    """创建/编辑小测（选择 + 操作，任一可为 0）"""
    title            = serializers.CharField(max_length=200)
    units            = serializers.ListField(
        child=serializers.IntegerField(), default=list, required=False,
    )  # [unit_id, ...]，纯操作题小测可以为空
    num_questions    = serializers.IntegerField(min_value=0, default=0)
    operation_questions = serializers.ListField(
        child=serializers.IntegerField(), default=list, required=False,
    )
    difficulty_ratio = serializers.JSONField(default=dict)   # {"easy":7,"medium":2,"hard":1}
    # ── 分块卷面分（0 = 未设置，按题库分值累加）──
    choice_points    = serializers.DecimalField(
        max_digits=6, decimal_places=1, min_value=0, max_value=1000,
        default=0, required=False,
    )
    operation_points = serializers.DecimalField(
        max_digits=6, decimal_places=1, min_value=0, max_value=1000,
        default=0, required=False,
    )
    time_limit       = serializers.IntegerField(required=False, min_value=1, allow_null=True)
    is_visible       = serializers.BooleanField(default=False)
    visible_grades   = serializers.ListField(
        child=serializers.CharField(max_length=20), default=list,
    )
    visible_classes  = serializers.ListField(
        child=serializers.CharField(max_length=20, trim_whitespace=True), default=list,
    )  # [] = 所选年级全部班级
    # ── 海克斯 ──
    hex_enabled        = serializers.BooleanField(default=True)
    # 默认关闭：只在首次作答抽卡，并在首答前问一次是否注入。
    hex_repeat_draw    = serializers.BooleanField(default=False)
    hex_gold_rate      = serializers.IntegerField(min_value=0, max_value=NORMAL_RATE_TOTAL, default=DEFAULT_GOLD_RATE)
    hex_purple_rate    = serializers.IntegerField(min_value=0, max_value=NORMAL_RATE_TOTAL, default=DEFAULT_PURPLE_RATE)
    hex_disabled_cards = serializers.ListField(
        child=serializers.CharField(max_length=40), default=list, required=False,
    )

    def validate_hex_disabled_cards(self, value):
        from .hex_cards import HEX_CARDS_BY_ID

        unknown = [card_id for card_id in value if card_id not in HEX_CARDS_BY_ID]
        if unknown:
            raise serializers.ValidationError(f'未知的海克斯：{", ".join(unknown)}')
        if len(set(value)) != len(value):
            raise serializers.ValidationError('禁用的海克斯不能重复')
        return value

    def validate_operation_questions(self, value):
        if len(set(value)) != len(value):
            raise serializers.ValidationError('操作题不能重复勾选')
        if not value:
            return []
        questions = OperationQuestion.objects.filter(id__in=value)
        request = self.context.get('request')
        if request:
            questions = scope_by_grade(questions, request.user, 'unit__grade')
        if questions.count() != len(value):
            raise serializers.ValidationError('存在无效或不在管理范围内的操作题')
        return value

    def validate(self, attrs):
        if self.instance is not None:
            # PUT 允许只改部分字段：缺失项按现有值判断，
            # 否则一个只改标题的请求会把题数/单元/操作题都当成空。
            if 'num_questions' not in self.initial_data:
                attrs['num_questions'] = self.instance.num_questions
            if 'units' not in self.initial_data:
                attrs['units'] = list(self.instance.units.values_list('pk', flat=True))
            if 'operation_questions' not in self.initial_data:
                attrs['operation_questions'] = list(
                    self.instance.operation_questions.values_list('pk', flat=True)
                )
            if 'difficulty_ratio' not in self.initial_data:
                attrs['difficulty_ratio'] = self.instance.difficulty_ratio or {}
            if 'choice_points' not in self.initial_data:
                attrs['choice_points'] = self.instance.choice_points
            if 'operation_points' not in self.initial_data:
                attrs['operation_points'] = self.instance.operation_points
            # 只改标题之类的 PUT 不该把「重做也抽」悄悄关掉
            if 'hex_repeat_draw' not in self.initial_data:
                attrs['hex_repeat_draw'] = self.instance.hex_repeat_draw

        num_questions = attrs.get('num_questions') or 0
        operation_ids = attrs.get('operation_questions') or []
        if num_questions + len(operation_ids) < 1:
            raise serializers.ValidationError(
                {'num_questions': '选择题和操作题至少要选 1 道'}
            )
        # 没有对应题型的块，总分强制清零，避免卷面虚高
        if num_questions == 0:
            attrs['choice_points'] = 0
        if not operation_ids:
            attrs['operation_points'] = 0

        ratio = attrs.get('difficulty_ratio') or {}
        if num_questions == 0:
            # 纯操作题小测没有抽题比例可言，清掉避免残留脏值
            ratio = {}
            attrs['difficulty_ratio'] = ratio
        else:
            if not ratio:
                ratio = {'easy': num_questions}
                attrs['difficulty_ratio'] = ratio
            total = sum(int(v) for v in ratio.values() if isinstance(v, (int, float)) and v >= 0)
            if total > num_questions:
                raise serializers.ValidationError({'difficulty_ratio': '难度题数总和不能超过小测题数'})

        unit_ids = attrs.get('units', [])
        if num_questions > 0 and not unit_ids:
            raise serializers.ValidationError({'units': '要抽选择题时必须选择至少一个单元'})

        grades = set(Unit.objects.filter(id__in=unit_ids).values_list('grade', flat=True))
        grades.update(
            OperationQuestion.objects.filter(id__in=operation_ids)
            .values_list('unit__grade', flat=True)
        )
        visible_grades = attrs.get('visible_grades') or []
        visible_classes = attrs.get('visible_classes') or []
        if len(set(visible_classes)) != len(visible_classes) or any(not value for value in visible_classes):
            raise serializers.ValidationError({'visible_classes': '班级范围不能包含空值或重复值'})
        request = self.context.get('request')
        if request and not request.user.is_superuser:
            try:
                managed_grade = require_teacher_grade(request.user)
            except TeacherScopeError as exc:
                raise serializers.ValidationError({'code': exc.code, 'detail': exc.message}) from exc
            if grades - {managed_grade} or set(visible_grades) - {managed_grade}:
                raise serializers.ValidationError('不能管理其他年级的小测')
            if not visible_grades:
                attrs['visible_grades'] = [managed_grade]
        gold = attrs.get('hex_gold_rate', DEFAULT_GOLD_RATE)
        purple = attrs.get('hex_purple_rate', DEFAULT_PURPLE_RATE)
        if gold + purple > NORMAL_RATE_TOTAL:
            raise serializers.ValidationError({'hex_purple_rate': '彩色固定占 1%，金色与紫色概率之和不能超过 99%'})
        # 含操作题的场次强制关海克斯（契约 4.3）：不报错、不拦老师，直接写 False
        if operation_ids:
            attrs['hex_enabled'] = False
        return attrs

    def validate_units(self, value):
        if not value:
            return []
        units = Unit.objects.filter(id__in=value)
        request = self.context.get('request')
        if request:
            units = scope_by_grade(units, request.user)
        if units.count() != len(set(value)):
            raise serializers.ValidationError("存在无效的单元ID")
        return value

    def validate_difficulty_ratio(self, value):
        if not value:
            return {}
        total = sum(v for v in value.values() if isinstance(v, (int, float)))
        if total == 0:
            raise serializers.ValidationError("难度比例总和不能为0")
        return value

    def create(self, validated_data):
        unit_ids = validated_data.pop('units', [])
        operation_ids = validated_data.pop('operation_questions', [])
        validated_data.pop('is_visible', False)
        session = QuizSession.objects.create(
            created_by=self.context['request'].user,
            **validated_data
        )
        session.units.set(unit_ids)
        session.operation_questions.set(operation_ids)
        return session

    def update(self, instance, validated_data):
        unit_ids = validated_data.pop('units', None)
        operation_ids = validated_data.pop('operation_questions', None)
        # ListField 有 default，没传也会进 validated_data；只更新调用方显式给出的字段，
        # 否则一个不带 units 的 PUT 会把这场的关联单元清空。
        if 'units' not in self.initial_data:
            unit_ids = None
        if 'operation_questions' not in self.initial_data:
            operation_ids = None
        validated_data.pop('is_visible', False)
        for key, value in validated_data.items():
            setattr(instance, key, value)
        instance.save()
        if unit_ids is not None:
            instance.units.set(unit_ids)
        if operation_ids is not None:
            instance.operation_questions.set(operation_ids)
        return instance


class QuizSessionToggleSerializer(serializers.Serializer):
    """切换可见性"""
    is_visible     = serializers.BooleanField()
    visible_grades  = serializers.JSONField(required=False, default=list)
    visible_classes = serializers.ListField(
        child=serializers.CharField(max_length=20, trim_whitespace=True), required=False,
    )


class QuizSessionStatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=(QuizSession.STATUS_OPEN, QuizSession.STATUS_CLOSED))
    visible_grades = serializers.ListField(
        child=serializers.CharField(max_length=20), required=False,
    )
    visible_classes = serializers.ListField(
        child=serializers.CharField(max_length=20, trim_whitespace=True), required=False,
    )


class QuizAttemptAnswersSerializer(serializers.Serializer):
    attempt_id = serializers.IntegerField(min_value=1)
    revision = serializers.IntegerField(min_value=0)
    # 操作题的答案是 dict（连线/匹配）或数组（排序），所以这里只做"是 JSON"这一层校验，
    # 结构与 id 合法性交给 quiz_services._normalize_answers（那里才知道本题的结构）
    answers = serializers.DictField(child=serializers.JSONField(), allow_empty=True)
    backup_answers = serializers.DictField(
        child=serializers.ChoiceField(choices=('A', 'B', 'C', 'D')),
        required=False,
    )

    def validate_answers(self, value):
        if len(value) > MAX_ANSWER_ITEMS:
            raise serializers.ValidationError('答案条目过多')
        try:
            payload = json.dumps(value, ensure_ascii=False)
        except (TypeError, ValueError) as exc:
            raise serializers.ValidationError('答案不是合法 JSON') from exc
        if len(payload) > MAX_ANSWER_BYTES:
            raise serializers.ValidationError('答案过大')
        return value


class QuizHexActionSerializer(serializers.Serializer):
    attempt_id = serializers.IntegerField(min_value=1)
    revision = serializers.IntegerField(min_value=0)
    item_ids = serializers.ListField(
        child=serializers.CharField(max_length=64, trim_whitespace=False),
        required=False, default=list, max_length=3,
    )


class QuizAttemptResetSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=300, allow_blank=False, trim_whitespace=True)


class QuizHexShuffleSerializer(serializers.Serializer):
    """「错题洗牌」自动换题：前端告诉后端当前正在看第几题。"""

    attempt_id = serializers.IntegerField(min_value=1)
    position = serializers.IntegerField(min_value=1)


class QuizHexTimeStopSerializer(serializers.Serializer):
    """「时间静止」：暂停或继续倒计时。"""

    attempt_id = serializers.IntegerField(min_value=1)
    revision = serializers.IntegerField(min_value=0)
    action = serializers.ChoiceField(choices=('pause', 'resume'))
