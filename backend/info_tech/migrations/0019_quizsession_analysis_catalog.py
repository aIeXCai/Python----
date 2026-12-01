"""为场次增加可空的答题分析题目目录。

目录在首次发布时冻结全部候选题；旧场次保持 None，接口读取时再按现存题库和
历史答卷重建。这里只加字段，不回填，避免把重建口径写进存量数据。
"""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('info_tech', '0018_drop_retired_gold_cards'),
    ]

    operations = [
        migrations.AddField(
            model_name='quizsession',
            name='analysis_catalog',
            field=models.JSONField(
                blank=True, default=None, null=True, verbose_name='答题分析目录',
            ),
        ),
    ]
