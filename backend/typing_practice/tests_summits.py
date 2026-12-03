from datetime import datetime, timedelta, timezone as dt_timezone
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APITestCase

from .models import (
    TypingAchievement, TypingArticleRevision, TypingAttempt, TypingSummitCollection,
)
from .peaks import PEAKS
from .summits import PEAK_INDEX, SHERPA_KEY


class SummitCollectionTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.teacher = User.objects.create_user(username='teacher', role='teacher', managed_grade='七年级')
        cls.alice = User.objects.create_user(username='alice', grade='七年级', class_num='1', student_number='1')
        cls.bob = User.objects.create_user(username='bob', grade='七年级', class_num='1', student_number='2')
        call_command('seed_typing_trial', stdout=StringIO())

    def publish(self, student=None, language='zh'):
        self.client.force_authenticate(self.teacher)
        response = self.client.post('/api/typing/teacher/activities/', {
            'title': '第 1 节训练', 'grade': 7, 'class_num': '1',
            'zh': {'mode': 'random', 'difficulty': '基础'},
            'en': {'mode': 'random', 'difficulty': '基础'},
        }, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        return response.data

    def start(self, student, activity_id, language='zh'):
        self.client.force_authenticate(student)
        response = self.client.post('/api/typing/attempts/', {
            'activity_id': activity_id, 'language': language,
        }, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        return response.data

    def summit(self, student, activity_id, language='zh'):
        """打完一整篇文章＝进度 100%，服务端会当场认定登顶。"""
        started = self.start(student, activity_id, language)
        text = ''.join(started['article']['paragraphs'])
        self.client.force_authenticate(student)
        with patch('typing_practice.workspace.timezone.now',
                   return_value=started['started_at'] + timedelta(seconds=60)):
            response = self.client.post(
                f"/api/typing/attempts/{started['id']}/sync/",
                {'seq': 1, 'segments': [{'text': text, 'first': text}], 'complete': True},
                format='json',
            )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(response.data['result']['summit'])
        return response

    def test_new_student_sees_empty_album_in_catalogue_order(self):
        self.client.force_authenticate(self.alice)
        response = self.client.get('/api/typing/me/summits/')
        self.assertEqual(response.status_code, 200)
        self.assertIn('no-store', response['Cache-Control'])
        self.assertEqual(response.data['collected_count'], 0)
        self.assertEqual(response.data['total_count'], len(PEAKS))
        self.assertEqual([peak['id'] for peak in response.data['peaks']], [peak[0] for peak in PEAKS])
        self.assertTrue(all(peak['collected'] is False for peak in response.data['peaks']))
        self.assertTrue(all(peak['first_summited_at'] is None for peak in response.data['peaks']))
        self.assertEqual(response.data['achievement']['key'], SHERPA_KEY)
        self.assertEqual(response.data['achievement']['name'], '白省夏尔巴')
        self.assertIsNone(response.data['achievement']['awarded_at'])

    def test_teacher_cannot_read_student_album(self):
        self.client.force_authenticate(self.teacher)
        self.assertEqual(self.client.get('/api/typing/me/summits/').status_code, 403)

    def test_sync_lights_peak_immediately_and_is_idempotent(self):
        activity = self.publish()
        expected_peak = activity['languages']['zh']['peak']['id']
        response = self.summit(self.alice, activity['id'])
        self.assertEqual(response.data['newly_collected_peak_id'], expected_peak)
        self.assertEqual(response.data['collection']['collected_count'], 1)
        self.assertFalse(response.data['newly_awarded_achievement'])
        # finish 的补偿路径不会重复计数
        self.assertEqual(TypingSummitCollection.objects.filter(user=self.alice).count(), 1)

        self.client.force_authenticate(self.alice)
        album = self.client.get('/api/typing/me/summits/').data
        lit = [peak for peak in album['peaks'] if peak['collected']]
        self.assertEqual([peak['id'] for peak in lit], [expected_peak])
        self.assertEqual(lit[0]['altitude'], PEAK_INDEX[expected_peak]['altitude'])
        self.assertIsNotNone(lit[0]['first_summited_at'])

    def test_partial_progress_and_missing_summit_never_light(self):
        activity = self.publish()
        started = self.start(self.alice, activity['id'])
        text = ''.join(started['article']['paragraphs'])
        self.client.force_authenticate(self.alice)
        url = f"/api/typing/attempts/{started['id']}/sync/"
        partial = self.client.post(url, {
            'seq': 1, 'segments': [{'text': text[:5], 'first': text[:5]}],
        }, format='json')
        self.assertEqual(partial.status_code, 200)
        # 时间到、没打满：结算但不算登顶
        with patch('typing_practice.workspace.timezone.now',
                   return_value=started['deadline_at'] + timedelta(seconds=1)):
            settled = self.client.post(url, {
                'seq': 2, 'segments': [{'text': text[:5], 'first': text[:5]}],
            }, format='json')
        self.assertIsNotNone(settled.data['result'])
        self.assertFalse(settled.data['result']['summit'])
        self.assertEqual(TypingSummitCollection.objects.count(), 0)

    def test_same_peak_twice_counts_once_and_unknown_peak_is_ignored(self):
        activity = self.publish()
        peak_id = activity['languages']['zh']['peak']['id']
        self.summit(self.alice, activity['id'])
        self.summit(self.alice, activity['id'])
        self.assertEqual(TypingSummitCollection.objects.filter(user=self.alice).count(), 1)
        self.assertEqual(
            TypingSummitCollection.objects.get(user=self.alice, peak_id=peak_id).peak_id, peak_id,
        )

        # 快照里的峰 ID 被改坏：不猜归属，也不写库
        broken = TypingAttempt.objects.filter(student=self.alice).first()
        languages = dict(broken.activity.languages)
        languages['zh'] = {**languages['zh'], 'peak': {**languages['zh']['peak'], 'id': '99-nowhere'}}
        broken.activity.languages = languages
        broken.activity.save(update_fields=['languages'])
        self.summit(self.bob, broken.activity_id)
        self.assertEqual(TypingSummitCollection.objects.filter(user=self.bob).count(), 0)

    def test_fourteenth_peak_awards_one_permanent_achievement(self):
        activity = self.publish()
        last_peak = activity['languages']['zh']['peak']['id']
        for peak_id in PEAK_INDEX:
            if peak_id != last_peak:
                TypingSummitCollection.objects.create(
                    user=self.alice, peak_id=peak_id, first_summited_at='2026-12-01T09:00:00+08:00',
                )
        response = self.summit(self.alice, activity['id'])
        self.assertTrue(response.data['newly_awarded_achievement'])
        self.assertEqual(response.data['collection']['collected_count'], 14)
        self.assertTrue(response.data['collection']['awarded'])
        award = TypingAchievement.objects.get(user=self.alice)
        self.assertEqual(award.key, SHERPA_KEY)

        # 重试 / 再登顶都不会多发
        self.summit(self.alice, activity['id'])
        self.assertEqual(TypingAchievement.objects.filter(user=self.alice).count(), 1)
        self.assertEqual(TypingAchievement.objects.get(user=self.alice).awarded_at, award.awarded_at)

        album = self.client.get('/api/typing/me/summits/').data
        self.assertEqual(album['collected_count'], 14)
        self.assertIsNotNone(album['achievement']['awarded_at'])

    def test_points_card_and_board_expose_achievements_without_per_row_queries(self):
        TypingAchievement.objects.create(user=self.alice, key=SHERPA_KEY, awarded_at='2026-12-02T10:00:00+08:00')

        self.client.force_authenticate(self.alice)
        me = self.client.get('/api/points/me/').data
        self.assertEqual([item['key'] for item in me['achievements']], [SHERPA_KEY])
        self.assertIn('title', me)

        self.client.force_authenticate(self.bob)
        with CaptureQueriesContext(connection) as ctx:
            board = self.client.get('/api/points/leaderboard/').data
        achievements = {entry['student_id']: entry['achievements'] for entry in board['entries']}
        self.assertEqual(achievements[self.alice.pk][0]['key'], SHERPA_KEY)
        self.assertEqual(achievements[self.bob.pk], [])
        # 成就一次性批量取，行数不影响查询次数
        self.assertLessEqual(len(ctx), 8)


class SummitBackfillTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.teacher = User.objects.create_user(username='teacher', role='teacher', managed_grade='七年级')
        cls.alice = User.objects.create_user(username='alice', grade='七年级', class_num='1', student_number='1')
        call_command('seed_typing_trial', stdout=StringIO())

    def make_history(self, peak_id, *, summit=True):
        self.client.force_authenticate(self.teacher)
        activity = self.client.post('/api/typing/teacher/activities/', {
            'title': '历史训练', 'grade': 7, 'class_num': '1',
            'zh': {'mode': 'random', 'difficulty': '基础'},
            'en': {'mode': 'random', 'difficulty': '基础'},
        }, format='json').data
        languages = dict(activity['languages'])
        languages['zh'] = {**languages['zh'], 'peak': {**languages['zh']['peak'], 'id': peak_id}}
        start = datetime(2026, 11, 1, 1, tzinfo=dt_timezone.utc)
        attempt = TypingAttempt.objects.create(
            activity_id=activity['id'], student=self.alice, language='zh',
            article_sequence=[], first_article=TypingArticleRevision.objects.first(),
            started_at=start, deadline_at=start + timedelta(minutes=5),
        )
        return attempt

    def test_dry_run_reports_without_writing_then_backfill_is_repeatable(self):
        attempt = self.make_history('03-kangchenjunga')
        TypingAttempt.objects.filter(pk=attempt.pk).update(
            summit_at=datetime(2026, 11, 1, 1, 4, tzinfo=dt_timezone.utc), progress=1,
        )
        out = StringIO()
        call_command('backfill_summit_collection', '--dry-run', stdout=out)
        self.assertIn('新增收藏 1 座', out.getvalue())
        self.assertIn('dry-run 未写库', out.getvalue())
        self.assertEqual(TypingSummitCollection.objects.count(), 0)

        out = StringIO()
        call_command('backfill_summit_collection', stdout=out)
        self.assertEqual(TypingSummitCollection.objects.count(), 1)
        self.assertIn('新增收藏 1 座', out.getvalue())

        out = StringIO()
        call_command('backfill_summit_collection', stdout=out)
        self.assertIn('新增收藏 0 座', out.getvalue())
        self.assertEqual(TypingSummitCollection.objects.count(), 1)

    def test_attempts_without_trusted_summit_are_skipped(self):
        attempt = self.make_history('04-lhotse')
        TypingAttempt.objects.filter(pk=attempt.pk).update(progress='0.9')
        out = StringIO()
        call_command('backfill_summit_collection', stdout=out)
        self.assertEqual(TypingSummitCollection.objects.count(), 0)
        self.assertIn('可信登顶 0 条', out.getvalue())
