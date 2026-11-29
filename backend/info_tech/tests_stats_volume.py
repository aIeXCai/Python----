"""M5：统计口径收尾——卷面分、及格率、旧格式作答分开计数。

教师端看到的三套数字必须能对上：
- `score`（百分制，历史字段，海克斯加减分作用在这里）
- `points / max_points`（卷面分，学生成绩页显示的就是它）
- 旧格式作答（`snapshot_version=0`）没有快照，不能混进卷面均分的分母。
"""

from decimal import Decimal

from rest_framework.test import APITestCase

from users.models import CustomUser

from .models import QuizSession, QuizSubmission
from .tests_operation_answers import OperationAnswerFixture, auth


class StatsVolumeFixture(OperationAnswerFixture):
    def setUp(self):
        super().setUp()
        self.legacy_student = CustomUser.objects.create_user(
            username='m5-legacy', password='test', role='student',
            grade='八年级', class_num='1', student_number='02', display_name='老同学',
        )
        self._open()
        self._start()
        self.attempt = self._attempt()

    def _submit_all_correct(self):
        snapshot = self.attempt.snapshot_json
        response = self.client.post(
            f'/api/info/quizzes/{self.session.pk}/attempt/submit/',
            {
                'attempt_id': self.attempt.pk, 'revision': 0,
                'answers': self._correct_answers(snapshot),
            },
            format='json', **auth(self.student),
        )
        self.assertEqual(response.status_code, 200, response.data)
        return response.data

    def _make_legacy_attempt(self, score=90.0):
        """造一条 M1 之前的老作答：没有快照、没有卷面分。"""
        return QuizSubmission.objects.create(
            user=self.legacy_student, session=self.session,
            grade='八年级', class_num_snapshot='1', student_number_snapshot='02',
            status=QuizSubmission.STATUS_SUBMITTED, attempt_no=1,
            snapshot_version=0, snapshot_json=None,
            score=score, correct_count=9, total_count=10,
            answers_json='{}', current_marker=True,
        )

    def _detail(self):
        return self.client.get(
            f'/api/admin/info/stats/sessions/{self.session.pk}/', **auth(self.teacher),
        )

    def _overview(self):
        return self.client.get('/api/admin/info/stats/overview/', **auth(self.teacher))

    def _session_list(self):
        return self.client.get('/api/admin/info/stats/sessions/', **auth(self.teacher))

    def _grade_stats(self):
        return self.client.get('/api/admin/info/stats/grade/八年级/', **auth(self.teacher))


class SessionVolumeStatsTest(StatsVolumeFixture, APITestCase):
    def test_detail_reports_volume_points_and_pass_rate(self):
        self._submit_all_correct()
        response = self._detail()
        self.assertEqual(response.status_code, 200, response.data)
        data = response.data
        self.assertEqual(round(data['avg_points'], 2), 20.0)
        self.assertEqual(round(data['max_points'], 2), 20.0)
        self.assertEqual(round(data['avg_ratio'], 3), 1.0)
        self.assertEqual(data['pass_line'], 0.6)
        self.assertEqual(data['pass_rate'], 100.0)
        self.assertEqual(data['graded_count'], 1)
        self.assertEqual(data['legacy_count'], 0)
        self.assertEqual(data['ungraded_count'], 0)

    def test_legacy_attempt_is_counted_but_kept_out_of_pass_rate(self):
        # 一条 v2 全对 + 一条老格式（无卷面分）：及格率分母只能是 1
        self._submit_all_correct()
        self._make_legacy_attempt(score=90.0)
        data = self._detail().data
        self.assertEqual(data['total_submissions'], 2)
        self.assertEqual(data['legacy_count'], 1)
        self.assertEqual(data['graded_count'], 1)
        self.assertEqual(data['ungraded_count'], 1)
        self.assertEqual(data['pass_rate'], 100.0)
        self.assertEqual(round(data['avg_points'], 2), 20.0)

    def test_empty_session_reports_nulls_not_zero(self):
        QuizSubmission.objects.all().delete()
        data = self._detail().data
        self.assertEqual(data['total_submissions'], 0)
        self.assertIsNone(data['avg_points'])
        self.assertIsNone(data['pass_rate'])
        self.assertEqual(data['graded_count'], 0)


class OverviewVolumeStatsTest(StatsVolumeFixture, APITestCase):
    def test_overview_exposes_volume_keys(self):
        self._submit_all_correct()
        self._make_legacy_attempt()
        response = self._overview()
        self.assertEqual(response.status_code, 200, response.data)
        data = response.data
        for key in ('avg_points', 'max_points', 'avg_ratio', 'pass_rate', 'pass_line',
                    'legacy_count', 'graded_count', 'ungraded_count'):
            self.assertIn(key, data)
        self.assertEqual(data['legacy_count'], 1)
        self.assertEqual(data['graded_count'], 1)

    def test_session_list_includes_volume_fields(self):
        self._submit_all_correct()
        response = self._session_list()
        self.assertEqual(response.status_code, 200, response.data)
        row = next(item for item in response.data if item['session_id'] == self.session.pk)
        self.assertEqual(round(row['avg_points'], 2), 20.0)
        self.assertEqual(row['pass_rate'], 100.0)
        self.assertEqual(row['legacy_count'], 0)

    def test_grade_stats_includes_volume_fields(self):
        self._submit_all_correct()
        response = self._grade_stats()
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(round(response.data['avg_points'], 2), 20.0)
        self.assertIn('pass_rate', response.data)


class BackfillVolumePointsTest(StatsVolumeFixture, APITestCase):
    def _backfill(self, *args):
        from django.core.management import call_command
        from io import StringIO
        out = StringIO()
        call_command('backfill_volume_points', *args, stdout=out)
        return out.getvalue()

    def test_dry_run_does_not_write(self):
        legacy = self._make_legacy_attempt(score=60.0)
        output = self._backfill()
        self.assertIn('dry-run', output)
        legacy.refresh_from_db()
        self.assertIsNone(legacy.points)
        self.assertIsNone(legacy.max_points)

    def test_apply_backfills_from_session_points(self):
        # 老作答没有快照 → 用场次的分块总分 20 分折算
        legacy = self._make_legacy_attempt(score=60.0)
        self._backfill('--apply')
        legacy.refresh_from_db()
        self.assertEqual(round(legacy.max_points, 2), 20.0)
        self.assertEqual(round(legacy.points, 2), 12.0)

    def test_apply_uses_snapshot_points_when_available(self):
        self._submit_all_correct()
        attempt = self._attempt()
        # 制造「有快照但卷面分为空」的历史记录
        QuizSubmission.objects.filter(pk=attempt.pk).update(points=None, max_points=None)
        self._backfill('--apply')
        attempt.refresh_from_db()
        self.assertEqual(round(attempt.max_points, 2), 20.0)
        self.assertEqual(round(attempt.points, 2), 20.0)

    def test_records_without_any_max_points_are_skipped(self):
        # 没快照、场次也没设分块总分 → 不猜，保持为空
        QuizSession.objects.filter(pk=self.session.pk).update(
            choice_points=Decimal('0'), operation_points=Decimal('0'),
        )
        legacy = self._make_legacy_attempt(score=60.0)
        output = self._backfill('--apply')
        self.assertIn('跳过 1', output)
        legacy.refresh_from_db()
        self.assertIsNone(legacy.points)
