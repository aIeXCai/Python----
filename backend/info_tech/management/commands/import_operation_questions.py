"""把结业复习的操作题库导入信息科技题库。

用法：
    python manage.py import_operation_questions --dry-run
    python manage.py import_operation_questions --limit 10      # 先看 10 道
    python manage.py import_operation_questions --topics internet --replace
    python manage.py import_operation_questions --replace       # 全量重导

题库来源：docs 里那份 questions.js（已导出成 fixtures/operation_questions_2526.json）。
默认导到八年级——信息科技结业考试在八年级，七年级没有这场考试。

2026-11-29 起默认按「场景」建包：同一 scenario 的题归到一个 OperationScenario，
场景名 + 背景说明挂在场景上（学生端只在组首展示一次），题干只保留问题本身。
"""

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from info_tech.models import OperationQuestion, OperationScenario, Unit
from info_tech.operation_import import OperationImportError, normalize_question

FIXTURE = Path(__file__).resolve().parents[2] / 'fixtures' / 'operation_questions_2526.json'


class Command(BaseCommand):
    help = '导入信息科技操作题（单选 / 连线 / 匹配 / 排序），按场景自动建包'

    def add_arguments(self, parser):
        parser.add_argument('--grade', default='八年级')
        parser.add_argument('--big-unit', default='operation_review')
        parser.add_argument('--big-unit-display', default='操作题专项（结业复习）')
        parser.add_argument('--fixture', default=str(FIXTURE))
        parser.add_argument('--topics', default='', help='只导指定主题，逗号分隔：internet,iot,ai,cross')
        parser.add_argument('--limit', type=int, default=0, help='只导前 N 道（按题型轮转，保证三种题型都有）')
        parser.add_argument('--replace', action='store_true', help='先删除该大单元下已有的操作题')
        parser.add_argument('--dry-run', action='store_true')
        parser.add_argument('--scenarios', action='store_true', default=True,
                            help='按 raw.scenario 建场景包（默认开启）')
        parser.add_argument('--no-scenarios', dest='scenarios', action='store_false',
                            help='不建场景包，退回把背景拼进题干的旧口径')
        parser.add_argument('--with-context', action='store_true', default=True,
                            help='无场景时把背景拼进题干（默认开启，单独抽题时才有上下文）')

    def handle(self, *args, **options):
        fixture_path = Path(options['fixture'])
        if not fixture_path.exists():
            raise CommandError(f'找不到题库文件：{fixture_path}')

        data = json.loads(fixture_path.read_text(encoding='utf-8'))
        topics = data.get('topics') or []
        wanted = {item.strip() for item in (options['topics'] or '').split(',') if item.strip()}
        if wanted:
            topics = [topic for topic in topics if topic['name'] in wanted]
        if not topics:
            raise CommandError('没有匹配到任何主题，请检查 --topics')

        grouped = options['scenarios']
        # 先规范化，任何一题有问题就在写库前报出来
        prepared = []
        for topic in topics:
            for raw in topic['questions']:
                try:
                    fields = normalize_question(raw)
                except OperationImportError as exc:
                    raise CommandError(f"{topic['topic']} · {raw.get('question', '')[:20]}：{exc}") from exc
                scenario_name = (raw.get('scenario') or '').strip()
                intro = (raw.get('context') or '').strip()
                text = fields['text']
                if grouped and scenario_name:
                    # 场景包：背景交给 OperationScenario，题干不再重复一遍
                    if intro and intro in text:
                        text = text.replace(intro, '').strip()
                    text = text.replace(f'【{scenario_name}】', '').strip()
                elif options['with_context'] and intro:
                    lead = f'【{scenario_name}】' if scenario_name else ''
                    if intro not in text:
                        text = f'{lead}{intro}\n\n{text}'
                fields['text'] = text
                fields['category'] = topic['topic']
                prepared.append((topic, fields, scenario_name if grouped else '', intro))

        if options['limit']:
            prepared = self._balanced_limit(prepared, options['limit'])

        counts = {}
        for _, fields, _, _ in prepared:
            counts[fields['kind']] = counts.get(fields['kind'], 0) + 1
        scenario_names = []
        for _, _, name, _ in prepared:
            if name and name not in scenario_names:
                scenario_names.append(name)
        self.stdout.write(
            f'待导入 {len(prepared)} 道：{counts}；场景 {len(scenario_names)} 个'
        )

        if options['dry_run']:
            for topic, fields, name, _ in prepared:
                label = f'[{name}] ' if name else ''
                self.stdout.write(
                    f"  [{fields['kind']}] {topic['topic']} · {label}{fields['text'][:40].replace(chr(10), ' ')}"
                )
            self.stdout.write(self.style.WARNING('dry-run，未写库'))
            return

        grade = options['grade']
        with transaction.atomic():
            big, _ = Unit.objects.update_or_create(
                name=options['big_unit'], grade=grade, parent__isnull=True,
                defaults={'display_name': options['big_unit_display'], 'order': 90},
            )
            created_units = []
            section_ids = []
            imported = 0
            skipped = 0

            for index, topic in enumerate(topics, start=1):
                section, was_created = Unit.objects.update_or_create(
                    name=f"operation_{topic['name']}", grade=grade, parent=big,
                    defaults={'display_name': topic['display_name'], 'order': index},
                )
                section_ids.append(section.pk)
                if was_created:
                    created_units.append(section.display_name)

            scenario_cache = {}
            reused_scenarios = set()
            for topic, fields, scenario_name, intro in prepared:
                section = Unit.objects.get(name=f"operation_{topic['name']}", grade=grade, parent=big)
                if scenario_name:
                    key = (section.pk, scenario_name)
                    scenario = scenario_cache.get(key)
                    if scenario is None:
                        # 同一主题内按首次出现顺序编号，保证组卷时场景顺序稳定
                        order = 1 + sum(
                            1 for (unit_id, _) in scenario_cache if unit_id == section.pk
                        )
                        scenario, _ = OperationScenario.objects.update_or_create(
                            unit=section, name=scenario_name,
                            defaults={'intro': intro, 'order': order},
                        )
                        scenario_cache[key] = scenario
                    fields['scenario'] = scenario
                    reused_scenarios.add(scenario.pk)
                if options['replace']:
                    OperationQuestion.objects.create(unit=section, **fields)
                    imported += 1
                    continue
                exists = OperationQuestion.objects.filter(unit=section, text=fields['text']).exists()
                if exists:
                    skipped += 1
                    continue
                OperationQuestion.objects.create(unit=section, **fields)
                imported += 1

            if options['replace']:
                # 只清掉本次导入范围内的旧题：--topics internet 不能顺手删掉物联网的题
                keep_texts = [fields['text'] for _, fields, _, _ in prepared]
                OperationQuestion.objects.filter(unit_id__in=section_ids).exclude(
                    text__in=keep_texts
                ).delete()
                # 重导后不再挂题的空场景一并清掉
                OperationScenario.objects.filter(unit_id__in=section_ids).filter(
                    questions__isnull=True
                ).delete()

        self.stdout.write(self.style.SUCCESS(
            f'导入完成：新增 {imported}，跳过重复 {skipped}；'
            f'新建小节 {len(created_units)} 个，场景 {len(reused_scenarios)} 个'
        ))
        self.stdout.write(f'大单元：{big.display_name}（{grade}）')

    @staticmethod
    def _balanced_limit(prepared, limit):
        """按题型轮转取样，避免 --limit 10 只拿到连线和排序。"""
        buckets = {}
        order = []
        for item in prepared:
            kind = item[1]['kind']
            if kind not in buckets:
                buckets[kind] = []
                order.append(kind)
            buckets[kind].append(item)
        picked = []
        cursor = {kind: 0 for kind in order}
        while len(picked) < limit:
            progressed = False
            for kind in order:
                if cursor[kind] < len(buckets[kind]) and len(picked) < limit:
                    picked.append(buckets[kind][cursor[kind]])
                    cursor[kind] += 1
                    progressed = True
            if not progressed:
                break
        return picked
