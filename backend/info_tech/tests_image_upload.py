import base64
import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APITestCase

from info_tech.models import Question
from users.models import CustomUser

PNG_BYTES = b'\x89PNG\r\n\x1a\n' + b'\x00' * 64
JPG_BYTES = b'\xff\xd8\xff\xe0' + b'\x00' * 64


class QuestionImageUploadTest(APITestCase):
    def setUp(self):
        self.media_root = tempfile.mkdtemp(prefix='quiz-image-test-')
        self.addCleanup(shutil.rmtree, self.media_root, True)
        self.override = override_settings(MEDIA_ROOT=self.media_root)
        self.override.enable()
        self.addCleanup(self.override.disable)

        self.teacher = CustomUser.objects.create_user(
            username='img-teacher', password='test', role='teacher', managed_grade='七年级',
        )
        self.student = CustomUser.objects.create_user(
            username='img-student', password='test', role='student',
            grade='七年级', class_num='1', student_number='01',
        )
        self.url = reverse('info-question-image-upload')

    def _upload(self, user, content=PNG_BYTES, name='shot.png', alt='网络拓扑'):
        self.client.force_authenticate(user=user)
        return self.client.post(
            self.url,
            {'file': SimpleUploadedFile(name, content, content_type='image/png'), 'alt': alt},
            format='multipart',
        )

    def test_teacher_gets_markdown_pointing_at_media_url(self):
        response = self._upload(self.teacher)
        self.assertEqual(response.status_code, 201, response.data)
        self.assertTrue(response.data['url'].startswith('/media/quiz-images/'))
        self.assertTrue(response.data['url'].endswith('.png'))
        self.assertEqual(response.data['markdown'], f'![网络拓扑]({response.data["url"]})')
        with open(f'{self.media_root}{response.data["url"][len("/media"):]}', 'rb') as saved:
            self.assertEqual(saved.read(), PNG_BYTES)

    def test_extension_follows_real_content_not_filename(self):
        response = self._upload(self.teacher, content=JPG_BYTES, name='disguised.png')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertTrue(response.data['url'].endswith('.jpg'))

    def test_rejects_non_image_payload(self):
        response = self._upload(self.teacher, content=b'<html>not an image</html>', name='x.png')
        self.assertEqual(response.status_code, 400)
        self.assertIn('只支持', response.data['error'])

    def test_rejects_oversized_image(self):
        response = self._upload(self.teacher, content=PNG_BYTES + b'\x00' * (4 * 1024 * 1024))
        self.assertEqual(response.status_code, 400)
        self.assertIn('4MB', response.data['error'])

    def test_student_cannot_upload(self):
        response = self._upload(self.student)
        self.assertEqual(response.status_code, 403)

    def test_alt_is_escaped_so_markdown_stays_valid(self):
        response = self._upload(self.teacher, alt='图1] 注入\n换行')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['markdown'].count(']('), 1)
        self.assertNotIn('\n', response.data['markdown'])


class InlineBase64ImportTest(APITestCase):
    """题库 JSON 里内嵌 data URI 时，导入应转存为 media 文件。"""

    def setUp(self):
        self.media_root = tempfile.mkdtemp(prefix='quiz-inline-image-')
        self.addCleanup(shutil.rmtree, self.media_root, True)
        self.override = override_settings(MEDIA_ROOT=self.media_root)
        self.override.enable()
        self.addCleanup(self.override.disable)

        self.teacher = CustomUser.objects.create_user(
            username='inline-teacher', password='test', role='teacher', managed_grade='七年级',
        )
        self.client.force_authenticate(user=self.teacher)
        self.url = reverse('info-questions-import')

    def _payload(self, text):
        return {
            'unit': 'inline-demo',
            'unit_display_name': '内联图片演示',
            'grade': '七年级',
            'questions': [{
                'difficulty': 'easy',
                'text': text,
                'answer': 'A',
                'options': [
                    {'key': letter, 'text': f'选项{letter}'} for letter in 'ABCD'
                ],
            }],
        }

    def test_data_uri_is_saved_and_replaced_with_media_url(self):
        encoded = base64.b64encode(PNG_BYTES).decode('ascii')
        response = self.client.post(
            self.url,
            self._payload(f'看图作答：\n\n![拓扑图](data:image/png;base64,{encoded})'),
            format='json',
        )
        self.assertEqual(response.status_code, 201, response.content[:300])
        self.assertEqual(response.data['imported'], 1)

        question = Question.objects.get(unit__name='inline-demo')
        self.assertNotIn('base64', question.text)
        self.assertIn('/media/quiz-images/', question.text)
        self.assertIn('![拓扑图]', question.text)
        url = question.text.split('](', 1)[1].split(')', 1)[0]
        with open(f'{self.media_root}{url[len("/media"):]}', 'rb') as saved:
            self.assertEqual(saved.read(), PNG_BYTES)

    def test_payload_that_is_not_an_image_is_reported_not_stored(self):
        encoded = base64.b64encode(b'<html>not an image</html>').decode('ascii')
        response = self.client.post(
            self.url,
            self._payload(f'![坏图](data:image/png;base64,{encoded})'),
            format='json',
        )
        self.assertEqual(response.status_code, 201, response.content[:300])
        self.assertEqual(response.data['imported'], 0)
        self.assertTrue(response.data['errors'])
        self.assertIn('只支持', response.data['errors'][0])

    def test_plain_text_without_images_is_untouched(self):
        response = self.client.post(self.url, self._payload('普通题干，无图片'), format='json')
        self.assertEqual(response.data['imported'], 1)
        self.assertEqual(Question.objects.get(unit__name='inline-demo').text, '普通题干，无图片')
