from decimal import Decimal
from fractions import Fraction

from .models import Language


DURATION_SECONDS = 300

# 英文按「每词 4 个计分字符」折算成词数：词内字母与标点算分，词间空格不算分。
# 空格不计分的原因：原文空格位置任何人都能按出来，一直按空格就能空刷约 1/6 的进度，
# 所以 2026-12 起把词间空格排出计分口径，折算基数同步从 5 调到 4，
# 保证「25 词/分」这条线对应的实际手速不变（约每分钟 100 个非空格正确字符）。
ENGLISH_CHARS_PER_WORD = 4


def english_words(correct_count):
    """Correct English characters (spaces excluded) as fractional words."""
    return Fraction(correct_count, ENGLISH_CHARS_PER_WORD)


def target_seconds(*, language, correct_count, target_per_minute):
    """Convert correct Han characters or correct English keystrokes to target time."""
    if language not in Language.values or type(correct_count) is not int or correct_count < 0:
        raise ValueError('Invalid typing language or correct count')
    speed = Fraction(str(target_per_minute))
    if speed <= 0:
        raise ValueError('Typing target speed must be positive')

    units = english_words(correct_count) if language == Language.ENGLISH else correct_count
    return units * 60 / speed


def progress_for(total_target_seconds):
    return max(Fraction(0), min(Fraction(total_target_seconds) / DURATION_SECONDS, Fraction(1)))


def score_for(progress):
    if progress >= 1:
        return Decimal('100.0')

    # Round half up to a tenth while keeping 100 exclusive to summits.
    rounded_tenths = int(progress * 1000 + Fraction(1, 2))
    return Decimal(min(rounded_tenths, 999)).scaleb(-1)
