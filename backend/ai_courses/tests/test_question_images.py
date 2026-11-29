"""AI 选择题库导入时，题干里的 data URI 图片应转存为 media 文件。"""

import base64
import shutil
import tempfile

from django.test import TestCase, override_settings

from users.models import CustomUser

from ..models import AIChoiceQuestion, AIUnit
from ..question_bank.services import QuestionBankError, import_choice_questions

PNG_BYTES = b'\x89PNG\r\n\x1a\n' + b'\x00' * 64


class AIInlineImageImportTest(TestCase):
    def setUp(self):
        self.media_root = tempfile.mkdtemp(prefix='ai-quiz-image-')
        self.addCleanup(shutil.rmtree, self.media_root, True)
        self.override = override_settings(MEDIA_ROOT=self.media_root)
        self.override.enable()
        self.addCleanup(self.override.disable)

        self.teacher = CustomUser.objects.create_user(
            username='ai-img-teacher', password='test', role='teacher', managed_grade='七年级',
        )
        self.parent = AIUnit.objects.create(
            grade='七年级', name='img-demo', display_name='图片演示', order=90,
        )
        self.section = AIUnit.objects.create(
            grade='七年级', parent=self.parent, name='img-demo-1',
            display_name='图片演示 · 小节', order=1,
        )

    def _question(self, text):
        return {
            'difficulty': 'easy',
            'text': text,
            'options': [
                {'key': letter, 'text': f'选项{letter}'} for letter in 'ABCD'
            ],
            'answer': 'B',
            'explanation': '',
        }

    def test_data_uri_becomes_media_url(self):
        encoded = base64.b64encode(PNG_BYTES).decode('ascii')
        created = import_choice_questions(
            actor=self.teacher,
            unit_id=self.section.pk,
            questions=[self._question(
                f'看图作答：\n\n![执行记录](data:image/png;base64,{encoded})'
            )],
        )
        self.assertEqual(len(created), 1)
        question = AIChoiceQuestion.objects.get(pk=created[0].pk)
        self.assertNotIn('base64', question.text)
        self.assertIn('/media/quiz-images/', question.text)
        url = question.text.split('](', 1)[1].split(')', 1)[0]
        with open(f'{self.media_root}{url[len("/media"):]}', 'rb') as saved:
            self.assertEqual(saved.read(), PNG_BYTES)

    def test_non_image_payload_is_rejected_with_reason(self):
        encoded = base64.b64encode(b'<svg onload=alert(1)>').decode('ascii')
        with self.assertRaises(QuestionBankError) as ctx:
            import_choice_questions(
                actor=self.teacher,
                unit_id=self.section.pk,
                questions=[self._question(f'![坏图](data:image/png;base64,{encoded})')],
            )
        self.assertIn('只支持', str(ctx.exception))
        self.assertEqual(AIChoiceQuestion.objects.count(), 0)
