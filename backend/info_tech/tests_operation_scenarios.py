"""操作题场景（大题包）接口测试。

正式考试里一个场景会连着考 1 单选 + 1 连线 + 1 匹配 + 1 排序，
这里锁定“一次提交多道小题”“整包字段同步”“删场景不连坐题目”三类行为。
"""

from django.urls import reverse
from rest_framework.test import APITestCase

from info_tech.models import OperationQuestion, OperationScenario, Unit
from users.models import CustomUser


def _questions():
    return [
        {
            'kind': 'single_choice',
            'text': '智慧校园里，下列哪种设备最适合采集教室温湿度？',
            'payload': {'options': ['摄像头', '温湿度传感器', '路由器', '投影仪']},
            'answer': {'correct': 1},
            'score': 2,
        },
        {
            'kind': 'match',
            'text': '把智慧校园子系统与功能连线。',
            'payload': {'left': ['门禁系统', '照明系统'], 'right': ['身份识别', '智能调光']},
            'answer': {'right_for_left': [0, 1]},
            'score': 4,
        },
        {
            'kind': 'choice_match',
            'text': '为下列数据选择合适的存储位置。',
            'payload': {'groups': [
                {'stem': '学生人脸特征', 'options': ['本地存储', '云端存储']},
                {'stem': '实时温湿度', 'options': ['本地存储', '云端存储']},
            ]},
            'answer': {'correct': [0, 1]},
            'score': 3,
        },
        {
            'kind': 'order',
            'text': '按智慧校园一卡通刷卡进校的流程排序。',
            'payload': {'steps': ['刷卡', '读卡器上传', '系统校验', '闸机放行']},
            'answer': {'order': [0, 1, 2, 3]},
            'score': 2,
        },
    ]


class OperationScenarioApiTest(APITestCase):
    def setUp(self):
        self.teacher = CustomUser.objects.create_user(
            username='scenario-teacher', password='test', role='teacher', managed_grade='八年级',
        )
        self.big = Unit.objects.create(grade='八年级', name='operation_review', display_name='操作题专项（结业复习）')
        self.section = Unit.objects.create(
            grade='八年级', name='operation_cross', display_name='四、跨学科综合', parent=self.big,
        )
        self.client.force_authenticate(user=self.teacher)

    def _create(self, **overrides):
        data = {
            'unit': self.section.name,
            'grade': '八年级',
            'name': '智慧校园',
            'intro': '某校要建设智慧校园，请围绕下列任务作答。',
            'questions': _questions(),
        }
        data.update(overrides)
        return self.client.post(reverse('info-operation-scenarios-create'), data, format='json')

    def test_create_scenario_with_four_sub_questions(self):
        response = self._create()
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['name'], '智慧校园')
        self.assertEqual(response.data['question_count'], 4)
        self.assertEqual(response.data['total_score'], 11)
        self.assertEqual(response.data['kind_summary'], {
            'single_choice': 1, 'match': 1, 'choice_match': 1, 'order': 1,
        })
        self.assertEqual(
            [item['kind'] for item in response.data['questions']],
            ['single_choice', 'match', 'choice_match', 'order'],
        )
        self.assertEqual(OperationQuestion.objects.filter(scenario__name='智慧校园').count(), 4)

    def test_single_choice_answer_out_of_range_rejected(self):
        bad = _questions()
        bad[0]['answer'] = {'correct': 9}
        response = self._create(questions=bad)
        self.assertEqual(response.status_code, 400, response.data)
        self.assertFalse(OperationScenario.objects.exists())

    def test_duplicate_scenario_name_rejected(self):
        self.assertEqual(self._create().status_code, 201)
        response = self._create()
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn('name', response.data)

    def test_update_syncs_questions(self):
        created = self._create().data
        questions = created['questions']
        keep = questions[0]
        edited = questions[1]
        edited['text'] = '（已改）把智慧校园子系统与功能连线。'

        response = self.client.put(
            reverse('info-operation-scenarios-update', args=[created['id']]),
            {
                'unit': self.section.name,
                'grade': '八年级',
                'name': '智慧校园',
                'intro': '更新后的场景说明。',
                'questions': [keep, edited],
            },
            format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['question_count'], 2)
        self.assertTrue(response.data['intro'].startswith('更新后'))
        remaining = OperationQuestion.objects.filter(scenario_id=created['id'])
        self.assertEqual(remaining.count(), 2)
        self.assertTrue(remaining.filter(text__startswith='（已改）').exists())

    def test_delete_keeps_questions_by_default(self):
        created = self._create().data
        response = self.client.delete(
            reverse('info-operation-scenarios-delete', args=[created['id']]),
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertFalse(response.data['with_questions'])
        self.assertEqual(OperationQuestion.objects.count(), 4)
        self.assertFalse(OperationQuestion.objects.filter(scenario__isnull=False).exists())

    def test_delete_with_questions_removes_them(self):
        created = self._create().data
        response = self.client.delete(
            reverse('info-operation-scenarios-delete', args=[created['id']]) + '?with_questions=1',
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(OperationQuestion.objects.count(), 0)

    def test_list_filters_by_unit_and_returns_questions(self):
        self._create()
        response = self.client.get(
            reverse('info-operation-scenarios-list'),
            {'grade': '八年级', 'unit': self.section.name},
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(len(response.data[0]['questions']), 4)

    def test_import_with_scenario_name(self):
        response = self.client.post(reverse('info-operation-questions-import'), {
            'unit': self.section.name,
            'grade': '八年级',
            'scenario': '智慧农业',
            'scenario_intro': '温室大棚数据采集场景。',
            'questions': [
                {
                    'type': 'single',
                    'question': '监测土壤湿度应使用哪种传感器？',
                    'options': ['光敏传感器', '土壤湿度传感器', '声音传感器'],
                    'answer': 'B',
                },
                {
                    'type': 'ordering',
                    'question': '按数据流转排序。',
                    'items': ['采集', '传输', '分析'],
                    'answer': 'A → B → C',
                },
            ],
        }, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['imported'], 2)
        scenario = OperationScenario.objects.get(name='智慧农业')
        self.assertEqual(scenario.questions.count(), 2)
        single = scenario.questions.get(kind='single_choice')
        self.assertEqual(single.answer_json, {'correct': 1})
