from django.db import migrations, models


def update_defaults(apps, schema_editor):
    QuizSession = apps.get_model('info_tech', 'QuizSession')
    sessions = QuizSession.objects.using(schema_editor.connection.alias)
    sessions.filter(hex_gold_rate=15, hex_purple_rate=30).update(
        hex_gold_rate=33, hex_purple_rate=17,
    )
    # 留出彩色的 1%。旧设置最多只有 100%，因此至多扣掉一个百分点。
    sessions.filter(hex_gold_rate__lt=100, hex_gold_rate=100 - models.F('hex_purple_rate')).update(
        hex_purple_rate=models.F('hex_purple_rate') - 1,
    )
    sessions.filter(hex_gold_rate=100).update(hex_gold_rate=99, hex_purple_rate=0)


class Migration(migrations.Migration):
    dependencies = [('info_tech', '0010_alter_hexevent_action')]

    operations = [
        migrations.AlterField(
            model_name='quizsession',
            name='hex_gold_rate',
            field=models.PositiveSmallIntegerField('金色概率(%)', default=33),
        ),
        migrations.AlterField(
            model_name='quizsession',
            name='hex_purple_rate',
            field=models.PositiveSmallIntegerField('紫色概率(%)', default=17),
        ),
        migrations.RunPython(update_defaults, migrations.RunPython.noop),
    ]
