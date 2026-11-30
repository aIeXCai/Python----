"""清掉已删除的 v1 金卡在存量作答里的残留绑定。

牌库 PRD 2.0 定稿后，9 张 v1 金卡（上帝视角、免死金牌·改、天降弹幕、时间倒流、
盲盒题、躺平特权、双胞胎题、错题收藏家、简单模式）已从卡池定义里删除。
存量作答里还留着这些 id 的话，成绩页会解析不到卡面（显示成「没有海克斯」），
开着的作答还会被当成「没抽过卡」重新抽一次，容易前后矛盾。

这里只把指向这些卡的两列清空，不改分数、积分和作答记录本身。
"""

from django.db import migrations

RETIRED_GOLD_CARDS = [
    'god_view',
    'death_immunity_plus',
    'barrage',
    'time_reverse',
    'blind_box',
    'lazy_pass',
    'twin_question',
    'wrong_collector',
    'easy_only',
]


def clear_retired_cards(apps, schema_editor):
    QuizSubmission = apps.get_model('info_tech', 'QuizSubmission')
    QuizSubmission.objects.filter(hex_card__in=RETIRED_GOLD_CARDS).update(
        hex_card='', hex_rarity='',
    )


def noop(apps, schema_editor):
    """回滚无意义：卡已经不在卡池里，恢复绑定只会再出现一次空卡。"""


class Migration(migrations.Migration):

    dependencies = [
        ('info_tech', '0017_quizsession_hex_repeat_draw'),
    ]

    operations = [
        migrations.RunPython(clear_retired_cards, noop),
    ]
