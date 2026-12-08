"""HTML 编程题的上传与材料下载（PRD 2026-12-08 第 4、5 节）。

设计要点：

- **一份有效文件**。每次作答每道题只有一行 ``HtmlQuizUpload``，替换即覆盖并递增版本。
  旧内容不保留：学生只可能交一份答案，留多版本只会让结算口径含糊。
- **不改普通答案版本号**。上传独立持有 ``expected_file_version``，不碰
  ``answer_revision``；否则普通答题的自动保存会因为版本被顶掉而集体 409。
- **锁顺序与结算一致**。先锁场次、再锁作答，和 ``_settle_locked`` 同一顺序，
  避免上传与交卷/关闭场次交叉死锁。
- **判分在上传时完成**。摘要（文件名、版本、逐空结果）写进 ``answers_json``，
  结算和复核都不再读二进制。
"""

import hashlib
import posixpath
import re

from django.db import transaction
from django.utils import timezone

from .html_grading import HtmlFormatError, judge_submission, summarize
from .models import HtmlProgrammingRevision, HtmlQuizUpload, QuizSession, QuizSubmission
from .quiz_services import (
    SETTLED_STATUSES,
    QuizServiceError,
    _effective_deadline,
    canonical_answers,
    ensure_student,
)

MAX_STUDENT_BYTES = 1024 * 1024          # 学生单个 HTML，1 MiB
MAX_TEMPLATE_BYTES = 1024 * 1024         # 教师模板，1 MiB
MAX_ZIP_BYTES = 5 * 1024 * 1024          # 备用素材包，5 MiB
ALLOWED_SUFFIXES = ('.html', '.htm')
KIND_HTML = 'html_programming'

_UNSAFE_NAME = re.compile(r'[\x00-\x1f/\\:*?"<>|]+')


class HtmlUploadError(QuizServiceError):
    """沿用 QuizServiceError 的 {code, error} 响应格式。"""


def safe_filename(raw, *, default='submission.html'):
    """只留文件名本身：去掉路径、控制字符和会破坏响应头的字符。"""
    name = posixpath.basename(str(raw or '').replace('\\', '/')).strip()
    name = _UNSAFE_NAME.sub('_', name)
    if not name or name in ('.', '..'):
        name = default
    return name[:200]


def has_allowed_suffix(name):
    return name.lower().endswith(ALLOWED_SUFFIXES)


def _item_of(attempt, item_id):
    for item in (attempt.snapshot_json or {}).get('questions', []):
        if str(item.get('item_id')) == str(item_id):
            return item
    return None


def _html_item_or_404(attempt, item_id):
    item = _item_of(attempt, item_id)
    if item is None:
        raise HtmlUploadError('quiz_item_not_found', '这道题不属于本次作答', 404)
    if item.get('kind') != KIND_HTML:
        raise HtmlUploadError('quiz_item_kind_mismatch', '这道题不是 HTML 编程题', 404)
    return item


def _read_uploaded(file_obj, limit):
    """读上传文件并检查大小。Django 已把文件落到内存或临时文件，这里只取一次。"""
    if file_obj is None:
        raise HtmlUploadError('file_required', '请选择要上传的文件', 400)
    data = file_obj.read()
    if len(data) == 0:
        raise HtmlUploadError('file_empty', '文件是空的，请先在本地保存后再上传', 400)
    if len(data) > limit:
        raise HtmlUploadError(
            'file_too_large', f'文件超过 {limit // (1024 * 1024)} MB 上限', 413,
        )
    return data


def _file_summary(record):
    return {
        'item_id': record.item_id,
        'file': {
            'filename': record.filename,
            'version': record.version,
            'saved_at': record.saved_at,
        },
    }


def save_html_upload(user, session_id, item_id, *, attempt_id, expected_version,
                     uploaded_file):
    """保存学生上传的 HTML 并当场判分。

    返回 ``{item_id, file: {filename, version, saved_at}}``，与 PRD 4.2 的契约一致。
    """
    ensure_student(user)
    filename = safe_filename(getattr(uploaded_file, 'name', ''))
    if not has_allowed_suffix(filename):
        raise HtmlUploadError(
            'file_type_invalid', '只接受 .html 或 .htm 文件', 400,
        )
    data = _read_uploaded(uploaded_file, MAX_STUDENT_BYTES)
    digest = hashlib.sha256(data).hexdigest()

    try:
        with transaction.atomic():
            # 锁顺序：场次在前、作答在后，与 _settle_locked 保持一致
            QuizSession.objects.select_for_update().filter(pk=session_id).first()
            attempt = QuizSubmission.objects.select_for_update().select_related('session').filter(
                pk=attempt_id, user=user, session_id=session_id, current_marker=True,
            ).first()
            if attempt is None:
                raise HtmlUploadError('attempt_not_found', '本次作答不存在', 404)
            now = timezone.now()
            if attempt.status in SETTLED_STATUSES:
                raise HtmlUploadError('attempt_completed', '本次小测已经完成，不能再上传文件', 409)
            if attempt.status != QuizSubmission.STATUS_IN_PROGRESS:
                raise HtmlUploadError('attempt_not_active', '本次作答不可上传文件', 409)
            if attempt.session.status != QuizSession.STATUS_OPEN:
                raise HtmlUploadError('quiz_not_open', '小测已关闭，不能再上传文件', 409)
            deadline = _effective_deadline(attempt, now)
            if deadline and now > deadline:
                raise HtmlUploadError(
                    'upload_deadline_reached', '作答时间已结束，不能再上传文件', 410,
                )

            item = _html_item_or_404(attempt, item_id)

            record = HtmlQuizUpload.objects.select_for_update().filter(
                attempt=attempt, item_id=str(item_id),
            ).first()
            current_version = record.version if record else 0
            if int(expected_version) != current_version:
                # 同名同内容的重试（弱网重发）当作同一个成功结果，避免学生看到假冲突
                if record and record.sha256 == digest and record.filename == filename:
                    return _file_summary(record)
                raise HtmlUploadError(
                    'file_version_conflict', '文件已被更新，请刷新后重试', 409,
                    current_version=current_version,
                )

            try:
                blanks = judge_submission(data, item.get('blanks') or [], item.get('assets') or [])
            except HtmlFormatError as exc:
                raise HtmlUploadError('file_format_invalid', str(exc), 400) from exc

            new_version = current_version + 1
            if record is None:
                record = HtmlQuizUpload.objects.create(
                    attempt=attempt, item_id=str(item_id),
                    revision_id=item.get('html_revision_id'),
                    file_bytes=data, filename=filename, sha256=digest,
                    version=new_version, saved_at=now,
                )
            else:
                record.revision_id = item.get('html_revision_id')
                record.file_bytes = data
                record.filename = filename
                record.sha256 = digest
                record.version = new_version
                record.saved_at = now
                record.save(update_fields=[
                    'revision_id', 'file_bytes', 'filename', 'sha256', 'version', 'saved_at',
                ])

            # 摘要写进 answers_json，但不动 answer_revision：那是普通答案的乐观锁
            summary = summarize(blanks)
            answers = attempt.answers
            answers[str(item_id)] = {
                'filename': filename,
                'file_version': new_version,
                'saved_at': now.isoformat(),
                **summary,
            }
            attempt.answers_json = canonical_answers(answers)
            attempt.save(update_fields=['answers_json', 'updated_at'])
    except HtmlFormatError as exc:
        raise HtmlUploadError('file_format_invalid', str(exc), 400) from exc
    return _file_summary(record)


def revision_for_item(item):
    """按快照里固化的版本 ID 取模板，题库改模板不影响已开考的答卷。"""
    revision_id = item.get('html_revision_id')
    if not revision_id:
        raise HtmlUploadError('template_missing', '这道题没有可用的模板', 404)
    revision = HtmlProgrammingRevision.objects.filter(pk=revision_id).first()
    if revision is None:
        raise HtmlUploadError('template_missing', '这道题的模板已不可用', 404)
    return revision


def student_material(user, session_id, item_id, asset, *, attempt_id=None):
    """取模板或备用素材包。只允许本人当前作答取自己试卷里的材料。"""
    ensure_student(user)
    queryset = QuizSubmission.objects.filter(
        user=user, session_id=session_id, current_marker=True,
    )
    if attempt_id:
        queryset = queryset.filter(pk=attempt_id)
    attempt = queryset.select_related('session').first()
    if attempt is None:
        raise HtmlUploadError('attempt_not_found', '本次作答不存在', 404)
    item = _html_item_or_404(attempt, item_id)
    revision = revision_for_item(item)
    if asset == 'template':
        return revision.template_name, revision.template_bytes, 'text/html; charset=utf-8'
    if asset == 'zip':
        if not revision.asset_zip_bytes:
            raise HtmlUploadError('material_not_found', '这道题没有备用素材包', 404)
        return revision.asset_zip_name or 'assets.zip', revision.asset_zip_bytes, 'application/zip'
    raise HtmlUploadError('material_not_found', '不支持的材料类型', 404)


def teacher_download(attempt, item_id):
    """教师下载某次作答的原始文件。权限范围由调用方（看答卷查询）保证。"""
    record = HtmlQuizUpload.objects.filter(
        attempt=attempt, item_id=str(item_id),
    ).first()
    if record is None:
        raise HtmlUploadError('file_not_found', '这次作答没有上传文件', 404)
    return record.filename, record.file_bytes


def attachment_response(filename, data, content_type):
    """统一附件响应：强制下载、禁止嗅探、私有缓存。

    文件名可能带中文，同时给 ASCII 兜底名，老浏览器也不会丢扩展名。
    """
    from urllib.parse import quote

    from django.http import HttpResponse

    name = safe_filename(filename)
    response = HttpResponse(bytes(data or b''), content_type=content_type)
    fallback = re.sub(r'[^A-Za-z0-9._-]+', '_', name) or 'download'
    response['Content-Disposition'] = (
        f'attachment; filename="{fallback}"; '
        f"filename*=UTF-8''{quote(name)}"
    )
    response['X-Content-Type-Options'] = 'nosniff'
    response['Cache-Control'] = 'private, max-age=0, no-store'
    return response
