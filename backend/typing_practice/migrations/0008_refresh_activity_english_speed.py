"""把尚未结束的打字活动的英文速度快照升到 25 词/分钟。

背景：
- 活动发布时会把速度规则「快照」进 TypingActivity.languages，保证同一场训练
  内所有人用同一条线，中途改规则不影响已开始的局。
- 0007 只改了 TypingSpeedRule 规则表，已经发布出去的活动快照仍是旧线
  （七/八年级进阶 16/18），而 current_activity 在「同一天 + 设置版本未变」时
  会一直复用这个旧活动，于是线上学生当天仍然按 16 词/分算，
  打满 400 字符就登顶，看起来「一开局海拔就满了」。
- 这里只改「未关闭」活动的英文快照，已结束的活动与历史成绩不受影响。
  中文线不动（中文目标是 24/28 字每分）。

与 0007 的 NEW_BY_DIFFICULTY 保持一致：基础 27 / 进阶 25 / 挑战 23。
"""

from django.db import migrations

NEW_BY_DIFFICULTY = {'基础': 27, '进阶': 25, '挑战': 23}
OLD_BY_DIFFICULTY = {'基础': 18, '进阶': 16, '挑战': 14}


def _rewrite(activities, table):
    changed = 0
    for activity in activities.iterator():
        languages = activity.languages or {}
        english = languages.get('en')
        if not english:
            continue
        rule = english.get('rule') or {}
        difficulty = english.get('difficulty')
        speed = table.get(difficulty)
        if speed is None or str(rule.get('target_per_minute')) == str(speed):
            continue
        rule['target_per_minute'] = '%.2f' % speed
        english['rule'] = rule
        languages['en'] = english
        activity.languages = languages
        activity.save(update_fields=['languages'])
        changed += 1
    return changed


def forwards(apps, schema_editor):
    TypingActivity = apps.get_model('typing_practice', 'TypingActivity')
    changed = _rewrite(TypingActivity.objects.filter(closed_at__isnull=True), NEW_BY_DIFFICULTY)
    print('    未关闭活动的英文速度快照已更新：%d 场' % changed)


def backwards(apps, schema_editor):
    TypingActivity = apps.get_model('typing_practice', 'TypingActivity')
    _rewrite(TypingActivity.objects.filter(closed_at__isnull=True), OLD_BY_DIFFICULTY)


class Migration(migrations.Migration):

    dependencies = [
        ('typing_practice', '0007_english_speed_25'),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
