"""把英文速度线提到 25 词/分钟（按 5 字符 = 1 词计）。

旧线：七年级 基础 18 / 进阶 16 / 挑战 14，八年级 20 / 18 / 16。
学生实测 5 分钟内很容易打满 400 字符，满分偏松，因此进阶线统一提到 25
（5 分钟约 625 字符），基础 27、挑战 23，保持原有的难度梯度。

已经结束的成绩不受影响（分数存在 TypingAttempt.result 里）；
进行中的活动在创建时已快照 speed rule，也仍按当次的目标速度结算。
"""

from django.db import migrations

NEW_BY_DIFFICULTY = {'基础': 27, '进阶': 25, '挑战': 23}
OLD_BY_DIFFICULTY = {'基础': 18, '进阶': 16, '挑战': 14}
OLD_BY_DIFFICULTY_G8 = {'基础': 20, '进阶': 18, '挑战': 16}


def forwards(apps, schema_editor):
    TypingSpeedRule = apps.get_model('typing_practice', 'TypingSpeedRule')
    for difficulty, speed in NEW_BY_DIFFICULTY.items():
        TypingSpeedRule.objects.filter(language='en', difficulty=difficulty).update(target_per_minute=speed)


def backwards(apps, schema_editor):
    TypingSpeedRule = apps.get_model('typing_practice', 'TypingSpeedRule')
    for difficulty, speed in OLD_BY_DIFFICULTY.items():
        TypingSpeedRule.objects.filter(language='en', grade=7, difficulty=difficulty).update(target_per_minute=speed)
    for difficulty, speed in OLD_BY_DIFFICULTY_G8.items():
        TypingSpeedRule.objects.filter(language='en', grade=8, difficulty=difficulty).update(target_per_minute=speed)


class Migration(migrations.Migration):

    dependencies = [
        ('typing_practice', '0006_typingpracticesettings_and_more'),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
