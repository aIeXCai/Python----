"""教师端 HTML 编程题的模板识别与保存（PRD 2026-12-08 第 4.1 节）。

版本策略：

- 模板字节、备用 ZIP、逐空规则（含参考答案）任一变化 → **新增版本**。
  历史快照按 revision_id 取规则，原地改会让已开考的答卷按新答案判分。
- 只改桌面文件夹名、打开路径这类非判分说明 → 原地更新当前版本。
- 编辑时省略模板文件表示沿用当前模板，只是不重新识别空位。
"""

import hashlib
import json
import posixpath
import re

from django.db import transaction
from django.db.models import Max

from users.grade_levels import normalize_grade
from users.scopes import scope_by_grade

from .html_grading import (
    CHECK_RELATIVE_PATH,
    HtmlCompileError,
    HtmlFormatError,
    build_rules,
    collect_candidates,
    decode_html,
    validate_assets,
)
from .html_uploads import (
    MAX_TEMPLATE_BYTES,
    MAX_ZIP_BYTES,
    HtmlUploadError,
    has_allowed_suffix,
    safe_filename,
)
from .models import HtmlProgrammingRevision, OperationQuestion, OperationScenario, Unit


class HtmlAdminError(HtmlUploadError):
    """编题相关的可预期错误，沿用 {code, error} 响应格式。"""


def _metadata(request):
    raw = request.data.get('metadata')
    if isinstance(raw, dict):
        return raw
    if not raw:
        raise HtmlAdminError('metadata_required', '缺少题目配置', 400)
    try:
        data = json.loads(raw)
    except (TypeError, ValueError) as exc:
        raise HtmlAdminError('metadata_invalid', '题目配置不是合法 JSON', 400) from exc
    if not isinstance(data, dict):
        raise HtmlAdminError('metadata_invalid', '题目配置格式不正确', 400)
    return data


def _read_limited(file_obj, limit, label):
    data = file_obj.read()
    if not data:
        raise HtmlAdminError('file_empty', f'{label}是空的', 400)
    if len(data) > limit:
        raise HtmlAdminError(
            'file_too_large', f'{label}超过 {limit // (1024 * 1024)} MB 上限', 413,
        )
    return data


def _resolve_unit(metadata, user):
    name = (metadata.get('unit') or '').strip()
    if not name:
        raise HtmlAdminError('unit_required', '请选择所属小节', 400)
    units = Unit.objects.filter(name=name)
    grade = (metadata.get('grade') or '').strip()
    if grade:
        units = units.filter(grade=normalize_grade(grade))
    units = scope_by_grade(units, user)
    unit = units.first()
    if unit is None:
        raise HtmlAdminError('unit_not_found', f'小节「{name}」不存在或不在管理范围', 400)
    return unit


def _resolve_scenario(metadata, unit):
    scenario_id = metadata.get('scenario')
    if not scenario_id:
        return None
    try:
        scenario = OperationScenario.objects.get(pk=scenario_id)
    except OperationScenario.DoesNotExist as exc:
        raise HtmlAdminError('scenario_not_found', '场景不存在', 400) from exc
    if scenario.unit_id != unit.id:
        raise HtmlAdminError('scenario_unit_mismatch', '场景与题目所属小节不一致', 400)
    return scenario


def rules_to_candidates(rules):
    """把已保存的规则还原成候选项，供「只改答案、不换模板」时重编译。"""
    return [
        {
            'marker': rule.get('marker'),
            'kind_hint': rule.get('kind'),
            'tag': rule.get('tag'),
            'attribute': rule.get('attribute') or '',
            # 样式值空位靠选择器定位，沿用模板时必须带回来
            'selector': rule.get('selector') or (rule.get('locator') or {}).get('selector', ''),
            'locator': rule.get('locator') or {},
            'preview': '',
        }
        for rule in rules or []
    ]


def inspect_template(uploaded):
    """只识别空位，不入库。教师上传模板后立刻看到要填哪几空。"""
    filename = safe_filename(getattr(uploaded, 'name', ''), default='template.html')
    if not has_allowed_suffix(filename):
        raise HtmlAdminError('file_type_invalid', '模板必须是 .html 或 .htm 文件', 400)
    data = _read_limited(uploaded, MAX_TEMPLATE_BYTES, '模板')
    try:
        decode_html(data)
        candidates = collect_candidates(data)
    except HtmlFormatError as exc:
        raise HtmlAdminError('file_format_invalid', str(exc), 400) from exc
    return {
        'template_name': filename,
        'size': len(data),
        'sha256': hashlib.sha256(data).hexdigest(),
        'candidates': [
            {
                'marker': row['marker'],
                'kind_hint': row['kind_hint'],
                'tag': row['tag'],
                'attribute': row['attribute'],
                'preview': row['preview'],
            }
            for row in candidates
        ],
    }


def _normalize_answers(raw):
    if not isinstance(raw, list):
        raise HtmlAdminError('answers_invalid', '空位答案格式不正确', 400)
    cleaned = []
    for row in raw:
        if not isinstance(row, dict):
            raise HtmlAdminError('answers_invalid', '空位答案格式不正确', 400)
        cleaned.append({
            'marker': str(row.get('marker') or '').strip(),
            'label': str(row.get('label') or '').strip(),
            'kind': str(row.get('kind') or '').strip(),
            'attribute': str(row.get('attribute') or '').strip(),
            'expected': '' if row.get('expected') is None else str(row.get('expected')).strip(),
        })
    return cleaned


def _normalize_assets(raw):
    if raw in (None, ''):
        return []
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except (TypeError, ValueError) as exc:
            raise HtmlAdminError('assets_invalid', '素材清单格式不正确', 400) from exc
    if not isinstance(raw, list):
        raise HtmlAdminError('assets_invalid', '素材清单必须是数组', 400)
    assets = []
    for item in raw:
        text = str(item or '').strip().replace('\\', '/')
        if not text:
            continue
        # 先判绝对路径再归一化：否则 normpath 会把 /a 悄悄改成 a，绝对路径就混进来了
        if text.startswith('/') or '://' in text or re.match(r'^[a-zA-Z]:', text):
            raise HtmlAdminError('assets_invalid', f'素材路径必须是相对路径：{text}', 400)
        normalized = posixpath.normpath(text)
        if normalized in ('.', '..') or normalized.startswith('../'):
            raise HtmlAdminError('assets_invalid', f'素材路径越出了模板目录：{text}', 400)
        assets.append(normalized)
    return list(dict.fromkeys(assets))


def _revision_fields(current, *, template_bytes, template_name, zip_bytes, zip_name,
                     remove_zip, desktop_folder, open_hint, assets, rules):
    """按「哪些附件换了、哪些沿用」拼出一版完整内容。"""
    return {
        'template_name': template_name or (current.template_name if current else 'template.html'),
        'template_bytes': template_bytes or (current.template_bytes if current else b''),
        'template_sha256': (
            hashlib.sha256(template_bytes).hexdigest() if template_bytes
            else (current.template_sha256 if current else '')
        ),
        'asset_zip_name': (
            '' if remove_zip else (zip_name or (current.asset_zip_name if current else ''))
        ),
        'asset_zip_bytes': (
            None if remove_zip else (zip_bytes or (current.asset_zip_bytes if current else None))
        ),
        'asset_zip_sha256': (
            '' if remove_zip else (
                hashlib.sha256(zip_bytes).hexdigest() if zip_bytes
                else (current.asset_zip_sha256 if current else '')
            )
        ),
        'desktop_folder': desktop_folder,
        'open_hint': open_hint,
        'assets': assets,
        'rules_json': rules,
    }


def save_html_question(request, *, question=None):
    """新建或更新一道 HTML 编程题，按需生成新模板版本。"""
    metadata = _metadata(request)
    user = request.user
    unit = _resolve_unit(metadata, user)
    scenario = _resolve_scenario(metadata, unit)

    text = (metadata.get('text') or '').strip()
    if not text:
        raise HtmlAdminError('text_required', '题干不能为空', 400)

    answers = _normalize_answers(metadata.get('answers'))
    assets = _normalize_assets(metadata.get('assets'))
    desktop_folder = (metadata.get('desktop_folder') or '').strip()[:200]
    open_hint = (metadata.get('open_hint') or '').strip()

    template_file = request.FILES.get('template')
    zip_file = request.FILES.get('asset_zip')
    remove_zip = str(metadata.get('remove_asset_zip') or '').lower() in ('1', 'true', 'yes')

    current = question.html_revision if question is not None else None

    template_bytes = None
    template_name = ''
    if template_file is not None:
        template_name = safe_filename(getattr(template_file, 'name', ''), default='template.html')
        if not has_allowed_suffix(template_name):
            raise HtmlAdminError('file_type_invalid', '模板必须是 .html 或 .htm 文件', 400)
        template_bytes = _read_limited(template_file, MAX_TEMPLATE_BYTES, '模板')
        try:
            decode_html(template_bytes)
            candidates = collect_candidates(template_bytes)
        except HtmlFormatError as exc:
            raise HtmlAdminError('file_format_invalid', str(exc), 400) from exc
    elif current is not None:
        # 沿用当前模板：从已保存的规则还原定位，只重算答案
        candidates = rules_to_candidates(current.rules_json)
    else:
        raise HtmlAdminError('template_required', '请上传 HTML 模板', 400)

    try:
        rules = build_rules(candidates, answers)
        validate_assets(assets, rules)
    except HtmlCompileError as exc:
        raise HtmlAdminError('rules_invalid', str(exc), 400) from exc

    zip_bytes = None
    zip_name = ''
    if zip_file is not None:
        zip_name = safe_filename(getattr(zip_file, 'name', ''), default='assets.zip')
        if not zip_name.lower().endswith('.zip'):
            raise HtmlAdminError('file_type_invalid', '备用素材包必须是 .zip 文件', 400)
        zip_bytes = _read_limited(zip_file, MAX_ZIP_BYTES, '素材包')

    with transaction.atomic():
        if question is not None:
            question = scope_by_grade(
                OperationQuestion.objects.all(), user, 'unit__grade',
            ).select_for_update().get(pk=question.pk)

        # 哪些变化必须开新版本：模板字节、备用 ZIP、逐空规则
        rules_changed = current is None or rules != (current.rules_json or [])
        template_changed = (
            template_bytes is not None
            and (current is None
                 or hashlib.sha256(template_bytes).hexdigest() != current.template_sha256)
        )
        zip_changed = zip_bytes is not None or remove_zip
        need_new_revision = current is None or rules_changed or template_changed or zip_changed

        fields = {
            'unit': unit,
            'scenario': scenario,
            'kind': OperationQuestion.KIND_HTML_PROGRAMMING,
            'text': text,
            'difficulty': (metadata.get('difficulty') or 'medium'),
            'category': (metadata.get('category') or '').strip(),
            'explanation': metadata.get('explanation') or '',
            'score': int(metadata.get('score') or OperationQuestion.DEFAULT_SCORE[
                OperationQuestion.KIND_HTML_PROGRAMMING
            ]),
            'payload_json': {
                'desktop_folder': desktop_folder,
                'open_hint': open_hint,
                'assets': assets,
            },
            'answer_json': {},
        }
        if question is None:
            # 先落题拿到主键，版本记录才能挂到正确的 question_id 上
            question = OperationQuestion.objects.create(**fields, html_revision=None)

        revision_fields = _revision_fields(
            current,
            template_bytes=template_bytes, template_name=template_name,
            zip_bytes=zip_bytes, zip_name=zip_name, remove_zip=remove_zip,
            desktop_folder=desktop_folder, open_hint=open_hint,
            assets=assets, rules=rules,
        )
        if need_new_revision:
            latest = HtmlProgrammingRevision.objects.filter(
                question_id=question.pk,
            ).aggregate(value=Max('version'))['value'] or 0
            revision = HtmlProgrammingRevision.objects.create(
                question_id=question.pk, version=latest + 1, **revision_fields,
            )
        else:
            # 只有说明类字段变了，原地更新，历史快照的判分口径不受影响
            revision = current
            for key, value in revision_fields.items():
                setattr(revision, key, value)
            revision.save()

        for key, value in fields.items():
            setattr(question, key, value)
        question.html_revision = revision
        question.save()
    return question
