"""回填历史作答的卷面分（points / max_points）。

背景：M1 之前的作答只有百分制 `score`，没有卷面分字段；教师在「成绩统计」里
看到的是 85 这种百分制数字，和学生成绩页的「卷面 17 / 20」对不上。

本命令按百分制折算回填：

    points = 百分制得分 / 100 × 卷面满分

- 百分制优先取 `raw_score`（未加成的原始分），没有再用 `score`。
  海克斯的 +12 之类只作用在 `score` 上，用 `raw_score` 能避免把加成算进卷面分。
- 卷面满分按三级兜底取：
  1) 快照里累加（`snapshot.questions[].points`，v2 快照）；
  2) 场次设置的分块总分 `choice_points + operation_points`；
  3) 老快照没有分值字段时，按 `source_question_id` 回题库取当前分值累加
     （只有全部题都能在题库里找到才采用，避免拿残缺分值猜）。
- 三级都拿不到的作答跳过，不做猜测。

默认 dry-run 只打印方案，加 `--apply` 才写库。

    python manage.py backfill_volume_points                 # 预览
    python manage.py backfill_volume_points --apply         # 写库
    python manage.py backfill_volume_points --grade 八年级 --apply
    python manage.py backfill_volume_points --overwrite --apply   # 连已有卷面分的重算
"""

from django.core.management.base import BaseCommand
from django.db.models import Q

from info_tech.models import OperationQuestion, Question, QuizSubmission  # noqa: F401


SETTLED = (QuizSubmission.STATUS_SUBMITTED, QuizSubmission.STATUS_TIMED_OUT)


def max_points_from_snapshot(snapshot):
    """快照里每题卷面分之和；快照缺失或全为 0 时返回 None。"""
    items = (snapshot or {}).get('questions') or []
    total = 0.0
    for item in items:
        try:
            total += float(item.get('points', item.get('score', 0)) or 0)
        except (TypeError, ValueError):
            continue
    total = round(total, 2)
    return total if total > 0 else None


def max_points_from_bank(snapshot):
    """老快照（schema v1）没有分值，按题目 id 回题库取当前分值。

    题库里少一道题就不采用——残缺的满分折算出来的卷面分会误导教师。
    """
    ids = [
        item.get('source_question_id')
        for item in (snapshot or {}).get('questions') or []
        if item.get('source_question_id')
    ]
    if not ids:
        return None
    scores = dict(Question.objects.filter(pk__in=ids).values_list('pk', 'score'))
    if len(scores) != len(set(ids)):
        return None
    total = round(sum(float(value or 0) for value in scores.values()), 2)
    return total if total > 0 else None


def max_points_from_session(session):
    total = float(session.choice_points or 0) + float(session.operation_points or 0)
    return round(total, 2) if total > 0 else None


class Command(BaseCommand):
    help = '回填历史作答的卷面分（points / max_points），默认 dry-run'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true', help='真正写库（默认只预览）')
        parser.add_argument('--grade', default='', help='只处理某个年级，如 八年级')
        parser.add_argument('--session-id', type=int, default=0, help='只处理某场小测')
        parser.add_argument('--overwrite', action='store_true',
                            help='已有卷面分的也按百分制重算（默认跳过）')

    def handle(self, *args, **options):
        apply = options['apply']
        subs = QuizSubmission.objects.select_related('session').filter(status__in=SETTLED)
        if options['grade']:
            subs = subs.filter(grade=options['grade'])
        if options['session_id']:
            subs = subs.filter(session_id=options['session_id'])
        if not options['overwrite']:
            subs = subs.filter(
                Q(points__isnull=True) | Q(max_points__isnull=True) | Q(max_points__lte=0)
            )
        subs = subs.order_by('id')

        updated = skipped = 0
        samples = []
        for sub in subs.iterator():
            snapshot = sub.snapshot_json or {}
            max_points = (
                max_points_from_snapshot(snapshot)
                or max_points_from_session(sub.session)
                or max_points_from_bank(snapshot)
            )
            percent = sub.raw_score if sub.raw_score is not None else sub.score
            if not max_points or percent is None:
                skipped += 1
                continue
            points = round(max(0.0, min(100.0, float(percent))) / 100 * max_points, 2)
            if apply:
                QuizSubmission.objects.filter(pk=sub.pk).update(
                    points=points, max_points=max_points,
                )
            updated += 1
            if len(samples) < 10:
                source = (
                    '快照' if max_points_from_snapshot(snapshot)
                    else '场次总分' if max_points_from_session(sub.session)
                    else '题库分值'
                )
                samples.append(
                    f'#{sub.pk} 场次{sub.session_id} {percent}% → 卷面 {points} / {max_points}（满分取自{source}）'
                )

        mode = '已写库' if apply else 'dry-run（未写库，加 --apply 执行）'
        self.stdout.write(f'命中 {updated + skipped} 条：可回填 {updated}，跳过 {skipped} —— {mode}')
        for line in samples:
            self.stdout.write(f'  {line}')
        if skipped:
            self.stdout.write(
                '跳过的都是拿不到卷面满分的（既无快照、场次也没设分块总分），需要人工补。'
            )
