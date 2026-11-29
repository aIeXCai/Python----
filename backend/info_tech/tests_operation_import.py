"""操作题导入命令：按场景建包 / 只重导指定主题。

回归点：2026-11-29 之前 `--replace` 会按「大单元」整片删题，
`--topics internet --replace` 会顺手把物联网、跨学科的题一起删掉。
"""

import json
import tempfile
from pathlib import Path

from django.core.management import call_command
from django.test import TestCase

from .models import OperationQuestion, OperationScenario, Unit


def _question(question, scenario, context, kind='match'):
    return {
        'scenario': scenario,
        'context': context,
        'type': kind,
        'score': 4,
        'question': question,
        'leftItems': ['左一', '左二'],
        'rightItems': ['右一', '右二'],
        'answer': ['右一', '右二'],
    }


def _order(scenario, context, question):
    return {
        'scenario': scenario,
        'context': context,
        'type': 'ordering',
        'score': 2,
        'question': question,
        'items': ['第一步', '第二步'],
        'answer': 'A → B',
    }


FIXTURE = {
    'topics': [
        {
            'name': 'internet',
            'display_name': '一、互联网应用',
            'topic': '互联网应用',
            'questions': [
                _question('连线题一', '智慧交通出行', '学校组织体验日活动。'),
                _order('智慧交通出行', '学校组织体验日活动。', '排序题一'),
            ],
        },
        {
            'name': 'iot',
            'display_name': '二、物联网',
            'topic': '物联网',
            'questions': [_question('连线题二', '智慧校园环境监测系统', '搭建气象站。')],
        },
    ]
}


class ImportOperationQuestionsTest(TestCase):
    def setUp(self):
        handle = tempfile.NamedTemporaryFile(
            'w', suffix='.json', delete=False, encoding='utf-8',
        )
        json.dump(FIXTURE, handle, ensure_ascii=False)
        handle.close()
        self.fixture = handle.name
        self.addCleanup(Path(self.fixture).unlink)

    def _run(self, *args):
        call_command('import_operation_questions', '--fixture', self.fixture, *args, verbosity=0)

    def test_groups_questions_into_scenarios(self):
        self._run('--topics', 'internet', '--replace')
        section = Unit.objects.get(name='operation_internet')
        self.assertEqual(OperationQuestion.objects.filter(unit=section).count(), 2)
        scenario = OperationScenario.objects.get(unit=section, name='智慧交通出行')
        self.assertEqual(scenario.intro, '学校组织体验日活动。')
        self.assertEqual(scenario.questions.count(), 2)
        # 题干只留问题本身：场景背景与【场景】前缀不再重复塞进题干
        for question in scenario.questions.all():
            self.assertNotIn('【', question.text)
            self.assertNotIn('学校组织体验日活动。', question.text)

    def test_replace_only_touches_given_topics(self):
        self._run('--topics', 'internet', '--replace')
        self._run('--topics', 'iot', '--replace')
        internet = Unit.objects.get(name='operation_internet')
        self.assertEqual(OperationQuestion.objects.filter(unit=internet).count(), 2)
        self.assertEqual(
            OperationScenario.objects.filter(unit=internet, name='智慧交通出行').count(), 1,
        )

    def test_rerun_without_replace_skips_duplicates(self):
        self._run('--topics', 'internet')
        self._run('--topics', 'internet')
        internet = Unit.objects.get(name='operation_internet')
        self.assertEqual(OperationQuestion.objects.filter(unit=internet).count(), 2)

    def test_replace_drops_empty_scenario(self):
        self._run('--topics', 'internet', '--replace')
        internet = Unit.objects.get(name='operation_internet')
        # 题库里场景改名后，库里残留的旧场景应该在重导时被清掉
        stale = OperationScenario.objects.create(unit=internet, name='已废弃场景', order=9)
        self._run('--topics', 'internet', '--replace')
        self.assertFalse(OperationScenario.objects.filter(pk=stale.pk).exists())
