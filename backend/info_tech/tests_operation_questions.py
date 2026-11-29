import shutil
import tempfile

from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APITestCase

from info_tech.models import OperationQuestion, Unit
from info_tech.operation_import import OperationImportError, normalize_question
from users.models import CustomUser


class NormalizeOperationQuestionTest(APITestCase):
    """原始题库三种答案写法都要能归一，否则会出现“连对了判错”。"""

    def test_match_accepts_right_text_answer(self):
        fields = normalize_question({
            'type': 'matching',
            'question': '请连线',
            'leftItems': ['甲', '乙'],
            'rightItems': ['A. 高', 'B. 低'],
            'answer': ['B. 低', 'A. 高'],
            'score': 4,
        })
        self.assertEqual(fields['kind'], 'match')
        self.assertEqual(fields['answer_json'], {'right_for_left': [1, 0]})
        self.assertEqual(fields['payload_json']['left'], ['甲', '乙'])

    def test_match_accepts_index_answer(self):
        fields = normalize_question({
            'type': 'match', 'question': '请连线',
            'leftItems': ['甲', '乙', '丙'],
            'rightItems': ['1', '2', '3'],
            'answer': [2, 0, 1],
        })
        self.assertEqual(fields['answer_json'], {'right_for_left': [2, 0, 1]})

    def test_match_rejects_duplicate_targets(self):
        with self.assertRaises(OperationImportError):
            normalize_question({
                'type': 'matching', 'question': '请连线',
                'leftItems': ['甲', '乙'],
                'rightItems': ['A. 高', 'B. 低'],
                'answer': ['A. 高', 'A. 高'],
            })

    def test_order_accepts_arrow_letters(self):
        fields = normalize_question({
            'type': 'ordering',
            'question': '排序',
            'items': ['第一步', '第二步', '第三步', '第四步'],
            'answer': 'C → A → B → D',
        })
        self.assertEqual(fields['answer_json'], {'order': [2, 0, 1, 3]})

    def test_order_rejects_incomplete_permutation(self):
        with self.assertRaises(OperationImportError):
            normalize_question({
                'type': 'ordering', 'question': '排序',
                'items': ['甲', '乙', '丙'],
                'answer': 'A → B → B',
            })

    def test_choice_match_uses_correct_index(self):
        fields = normalize_question({
            'type': 'choiceMatch',
            'question': '填空',
            'matchGroups': [
                {'stem': '温度用____', 'opts': ['湿度', '温度'], 'correctIdx': 1},
                {'stem': '降雨用____', 'opts': ['雨量', '光照'], 'correctIdx': 0},
            ],
            'score': 3,
        })
        self.assertEqual(fields['answer_json'], {'correct': [1, 0]})
        self.assertEqual(len(fields['payload_json']['groups']), 2)

    def test_default_score_follows_kind(self):
        fields = normalize_question({
            'type': 'ordering', 'question': '排序',
            'items': ['甲', '乙'], 'answer': 'B → A',
        })
        self.assertEqual(fields['score'], OperationQuestion.DEFAULT_SCORE['order'])


class OperationQuestionApiTest(APITestCase):
    def setUp(self):
        self.media_root = tempfile.mkdtemp(prefix='operation-test-')
        self.addCleanup(shutil.rmtree, self.media_root, True)
        override = override_settings(MEDIA_ROOT=self.media_root)
        override.enable()
        self.addCleanup(override.disable)

        self.teacher = CustomUser.objects.create_user(
            username='op-teacher', password='test', role='teacher', managed_grade='八年级',
        )
        self.student = CustomUser.objects.create_user(
            username='op-student', password='test', role='student',
            grade='八年级', class_num='1', student_number='02',
        )
        self.big = Unit.objects.create(grade='八年级', name='operation_review', display_name='操作题专项（结业复习）')
        self.section = Unit.objects.create(
            grade='八年级', name='operation_iot', display_name='物联网', parent=self.big,
        )

    def _create(self, **overrides):
        payload = {
            'unit': self.section.name,
            'grade': '八年级',
            'kind': 'match',
            'text': '请把系统组件与架构层次连线。',
            'payload': {'left': ['传感器', '网关'], 'right': ['感知层', '网络层']},
            'answer': {'right_for_left': [0, 1]},
            'score': 4,
            'difficulty': 'medium',
        }
        payload.update(overrides)
        self.client.force_authenticate(user=self.teacher)
        return self.client.post(reverse('info-operation-questions-create'), payload, format='json')

    def test_teacher_can_create_and_list(self):
        response = self._create()
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['subitem_count'], 2)
        self.assertEqual(response.data['kind_label'], '连线题')

        listed = self.client.get(reverse('info-operation-questions-list'), {'grade': '八年级'})
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(len(listed.data), 1)

    def test_invalid_answer_is_rejected_with_message(self):
        response = self._create(answer={'right_for_left': [0, 0]})
        self.assertEqual(response.status_code, 400)
        self.assertIn('完整配对', str(response.data))

    def test_other_grade_teacher_cannot_see_questions(self):
        self._create()
        outsider = CustomUser.objects.create_user(
            username='op-teacher-7', password='test', role='teacher', managed_grade='七年级',
        )
        self.client.force_authenticate(user=outsider)
        response = self.client.get(reverse('info-operation-questions-list'), {'grade': '八年级'})
        self.assertEqual(response.status_code, 403)

    def test_student_cannot_create(self):
        self.client.force_authenticate(user=self.student)
        response = self.client.post(reverse('info-operation-questions-create'), {}, format='json')
        self.assertEqual(response.status_code, 403)

    def test_update_keeps_payload_in_sync(self):
        created = self._create()
        self.client.force_authenticate(user=self.teacher)
        response = self.client.put(
            reverse('info-operation-questions-update', args=[created.data['id']]),
            {
                'unit': self.section.name,
                'grade': '八年级',
                'kind': 'order',
                'text': '按顺序排列',
                'payload': {'steps': ['甲', '乙', '丙']},
                'answer': {'order': [0, 1, 2]},
                'score': 2,
            },
            format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['kind'], 'order')
        self.assertEqual(response.data['subitem_count'], 3)

    def test_import_includes_single_choice(self):
        """场景包里会有单选，导入不再跳过 choice 类型。"""
        self.client.force_authenticate(user=self.teacher)
        response = self.client.post(reverse('info-operation-questions-import'), {
            'unit': self.section.name,
            'big_unit': self.big.name,
            'grade': '八年级',
            'questions': [
                {
                    'type': 'choice', 'question': '智慧校园里用哪种传感器测温度？',
                    'options': ['摄像头', '温度传感器', '路由器'], 'answer': 'B',
                },
                {
                    'type': 'ordering', 'question': '排序',
                    'items': ['甲', '乙'], 'answer': 'B → A', 'score': 2,
                },
            ],
        }, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['imported'], 2, response.data)
        self.assertEqual(response.data['skipped'], 0)
        self.assertEqual(OperationQuestion.objects.count(), 2)
        single = OperationQuestion.objects.get(kind='single_choice')
        self.assertEqual(single.answer_json, {'correct': 1})

    def test_import_reports_bad_question_without_losing_others(self):
        self.client.force_authenticate(user=self.teacher)
        response = self.client.post(reverse('info-operation-questions-import'), {
            'unit': self.section.name,
            'grade': '八年级',
            'questions': [
                {'type': 'ordering', 'question': '排序', 'items': ['甲', '乙'], 'answer': 'A → B'},
                {'type': 'ordering', 'question': '坏题', 'items': ['甲', '乙'], 'answer': 'A → A'},
            ],
        }, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['imported'], 1)
        self.assertEqual(len(response.data['errors']), 1)

    def test_import_without_big_unit_keeps_section_parent(self):
        """界面上不再传 big_unit，导入时不能把小节从大单元里摘出来，也不能改掉显示名。"""
        self.client.force_authenticate(user=self.teacher)
        response = self.client.post(reverse('info-operation-questions-import'), {
            'unit': self.section.name,
            'grade': '八年级',
            'questions': [
                {'type': 'ordering', 'question': '排序', 'items': ['甲', '乙'], 'answer': 'A → B'},
            ],
        }, format='json')
        self.assertEqual(response.status_code, 201, response.data)

        self.section.refresh_from_db()
        self.assertEqual(self.section.parent_id, self.big.id)
        self.assertEqual(self.section.display_name, '物联网')

    def test_list_returns_unit_code_for_edit_form(self):
        """编辑弹窗要用单元 name 回填，只有 display_name 会导致保存时找不到单元。"""
        created = self._create()
        self.assertEqual(created.data['unit_code'], self.section.name)

        self.client.force_authenticate(user=self.teacher)
        listed = self.client.get(reverse('info-operation-questions-list'), {'grade': '八年级'})
        self.assertEqual(listed.data[0]['unit_code'], self.section.name)
