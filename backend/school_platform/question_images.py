"""题干配图的落盘与内联图片外置。

题目正文是纯文本字段，图片以 Markdown `![说明](地址)` 内嵌在文字里。
图片本身有两种来源：

1. 老师在前端上传（multipart），接口直接返回 media 地址；
2. 题库 JSON 里内嵌 `data:image/png;base64,...`，导入时由本模块转存成文件，
   再把长串编码替换成短地址，避免把几十 KB 的字符串塞进数据库。

两条路径共用同一套魔数校验与落盘规则，因此 JSON 导入的图片和上传的图片
在 /media/ 下完全一致，学生端、快照、打印都无需区分。
"""

import base64
import binascii
import os
import re
import uuid

from django.conf import settings
from django.utils import timezone

MAX_IMAGE_BYTES = 4 * 1024 * 1024
ALLOWED_LABEL = 'PNG / JPG / GIF / WEBP'

# (魔数, 落盘扩展名)
_SIGNATURES = (
    (b'\x89PNG\r\n\x1a\n', 'png'),
    (b'\xff\xd8\xff', 'jpg'),
    (b'GIF87a', 'gif'),
    (b'GIF89a', 'gif'),
)

# ![说明](data:image/png;base64,xxxx)
DATA_URI_PATTERN = re.compile(
    r'!\[(?P<alt>[^\]]*)\]\((?P<uri>data:image/(?P<fmt>[A-Za-z0-9.+-]+);base64,'
    r'(?P<data>[A-Za-z0-9+/=\s]+))\)'
)


def detect_image_extension(head):
    """按文件头判断真实格式；不信任文件名后缀。"""
    for signature, ext in _SIGNATURES:
        if head.startswith(signature):
            return ext
    if head[:4] == b'RIFF' and head[8:12] == b'WEBP':
        return 'webp'
    return ''


def safe_alt(raw, fallback='题图'):
    """Markdown 替代文字不能带 ] 和换行，否则会把 ![]() 语法打断。"""
    text = str(raw or '').replace(']', '').replace('[', '').replace('\n', ' ').strip()
    return text[:80] or fallback


def save_image_bytes(payload, ext, *, now=None):
    """把图片写进 media/quiz-images/<年月>/<uuid>.<ext>，返回可访问的地址。"""
    now = now or timezone.localtime()
    rel_dir = f'quiz-images/{now:%Y%m}'
    abs_dir = os.path.join(settings.MEDIA_ROOT, *rel_dir.split('/'))
    os.makedirs(abs_dir, exist_ok=True)

    filename = f'{uuid.uuid4().hex}.{ext}'
    with open(os.path.join(abs_dir, filename), 'wb') as target:
        target.write(payload)

    return f"{settings.MEDIA_URL.rstrip('/')}/{rel_dir}/{filename}"


def _data_uri_to_url(match):
    raw = match.group('data')
    try:
        payload = base64.b64decode(''.join(raw.split()), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError('JSON 里的图片编码不是合法的 base64') from exc

    if not payload:
        raise ValueError('JSON 里的图片是空的')
    if len(payload) > MAX_IMAGE_BYTES:
        limit_mb = MAX_IMAGE_BYTES // (1024 * 1024)
        raise ValueError(f'图片不能超过 {limit_mb}MB，请压缩后再导入')

    ext = detect_image_extension(payload[:16])
    if not ext:
        raise ValueError(f'只支持 {ALLOWED_LABEL} 格式的图片')

    url = save_image_bytes(payload, ext)
    return f'![{safe_alt(match.group("alt"))}]({url})'


def externalize_inline_images(text):
    """把文本里的 data URI 图片转存为文件；没有内联图片时原样返回。"""
    value = str(text or '')
    if 'data:image/' not in value:
        return value
    return DATA_URI_PATTERN.sub(_data_uri_to_url, value)
