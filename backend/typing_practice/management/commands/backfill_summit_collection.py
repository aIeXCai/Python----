"""历史登顶补录：把上线前的可信登顶补进雪山收藏与成就。

只补「服务端有可信登顶证据」的记录：
- `summit_at` 非空，或已落库的 `result.summit` 明确为真；
- 能从该 attempt 的活动快照取到合法峰 ID。

只有高分、接近山顶、客户端进度、缺少峰快照的旧记录一律跳过并计数，不猜归属。
命令可重复执行：已收藏的山不会再记一次，已发的成就不会再发一枚。
"""

from collections import defaultdict

from django.core.management.base import BaseCommand
from django.db import transaction

from typing_practice.models import TypingAchievement, TypingAttempt, TypingSummitCollection
from typing_practice.summits import (
    PEAK_INDEX, SHERPA_KEY, TOTAL_PEAKS, award_attempt, is_summit, peak_id_for_attempt,
)


class Command(BaseCommand):
    help = '按可信历史登顶补录雪山收藏与白省夏尔巴成就（可重复执行）。'

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true', help='只统计，不写库')
        parser.add_argument('--batch-size', type=int, default=500, help='每批处理的 attempt 数')
        parser.add_argument('--student-id', type=int, help='只处理某一名学生（排障用）')

    def handle(self, *, dry_run, batch_size, student_id, **options):
        queryset = TypingAttempt.objects.select_related('activity').order_by('id')
        if student_id:
            queryset = queryset.filter(student_id=student_id)

        stats = {'scanned': 0, 'summited': 0, 'collected': 0, 'already': 0, 'no_peak': 0}
        # dry-run 用内存里记「补完之后每人会有哪些峰」，正式跑则直接读库。
        peaks_by_student = defaultdict(set)
        existing_pairs = set(
            TypingSummitCollection.objects.values_list('user_id', 'peak_id')
        ) if dry_run else set()
        awarded_now = set()

        batch = []
        for attempt in queryset.iterator(chunk_size=batch_size):
            stats['scanned'] += 1
            if not is_summit(attempt):
                continue
            stats['summited'] += 1
            peak_id = peak_id_for_attempt(attempt)
            if peak_id is None:
                stats['no_peak'] += 1
                continue
            if dry_run:
                pair = (attempt.student_id, peak_id)
                if pair in existing_pairs or peak_id in peaks_by_student[attempt.student_id]:
                    if pair in existing_pairs:
                        stats['already'] += 1
                    continue
                peaks_by_student[attempt.student_id].add(peak_id)
                stats['collected'] += 1
                continue
            batch.append(attempt)
            if len(batch) >= batch_size:
                self._flush(batch, stats, awarded_now)
                batch = []
        if batch and not dry_run:
            self._flush(batch, stats, awarded_now)

        pending_awards = self._pending_awards(peaks_by_student) if dry_run else awarded_now

        self.stdout.write(
            f"{'[dry-run] ' if dry_run else ''}"
            f"扫描 attempt {stats['scanned']} 条，其中可信登顶 {stats['summited']} 条；"
            f"新增收藏 {stats['collected']} 座，已存在 {stats['already']} 座，"
            f"缺峰 ID 跳过 {stats['no_peak']} 条；"
            f"{'应发' if dry_run else '新发'}成就 {len(pending_awards)} 人。"
        )
        if dry_run:
            for user_id in sorted(pending_awards):
                names = '、'.join(
                    PEAK_INDEX[peak_id]['name']
                    for peak_id in sorted(peaks_by_student[user_id] & set(PEAK_INDEX))
                )
                self.stdout.write(f'  学生 {user_id} → 白省夏尔巴（{names}）')
            self.stdout.write('dry-run 未写库。')

    def _flush(self, attempts, stats, awarded_now):
        for attempt in attempts:
            with transaction.atomic():
                outcome = award_attempt(attempt)
            if outcome['newly_collected_peak_id']:
                stats['collected'] += 1
            else:
                stats['already'] += 1
            if outcome['newly_awarded']:
                awarded_now.add(attempt.student_id)

    @staticmethod
    def _pending_awards(peaks_by_student):
        """dry-run：已有收藏 + 本次待补，凑满 14 座且尚未发奖的学生。"""
        pending = set()
        for user_id, peak_ids in peaks_by_student.items():
            existing = set(
                TypingSummitCollection.objects.filter(user_id=user_id)
                .values_list('peak_id', flat=True)
            )
            total = len((existing | peak_ids) & set(PEAK_INDEX))
            if total < TOTAL_PEAKS:
                continue
            if TypingAchievement.objects.filter(user_id=user_id, key=SHERPA_KEY).exists():
                continue
            pending.add(user_id)
        return pending
