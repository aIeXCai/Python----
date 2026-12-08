"""HTML 编程题的模板编译与逐空判分（PRD 2026-12-08）。

口径（对应 docs/prd/2026-12-08-info-quiz-html-programming-prd.md 第 6 节）：

- 模板里用编号占位，如 ``<h1>①</h1>``、``<img src="②">``。
  编号必须**占据整个元素文本或整个属性值**，混在句子里不认。
- 每空四类检查：``text`` 元素文本、``attribute`` 普通属性、``relative_path`` 相对路径、
  ``css`` 样式表里某条声明的值（如 ``h1 { color: ②; }`` 的 ②）。
- 判定只读提交的文本和题目配置，**不执行脚本、不访问磁盘、不发网络请求**。
- 缩进、标签与属性大小写、引号样式等 HTML 等效写法同分；
  写错位置、改标签、绝对路径、网络地址一律不给分。

定位器优先用模板里已有的唯一 ``id``，没有就用「祖先标签 + 同标签序号」的路径。
路径按标签分桶计序号，所以学生多包一层 ``<div>`` 不会把后面的题位挤偏。
"""

import posixpath
import re
import xml.etree.ElementTree as ET

import html5lib

RULES_VERSION = 'html5lib-1'

# 圈号 ①-⑳，以及 {{1}} 形式（超过 20 空时用）
CIRCLED = '①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳'
BRACED_PATTERN = re.compile(r'^\{\{\s*(\d{1,2})\s*\}\}$')

CHECK_TEXT = 'text'
CHECK_ATTRIBUTE = 'attribute'
CHECK_RELATIVE_PATH = 'relative_path'
# 样式表里某条声明的值，如 ``body { background-color: ②; }`` 的 ②
CHECK_CSS = 'css'
CHECK_CHOICES = (CHECK_TEXT, CHECK_ATTRIBUTE, CHECK_RELATIVE_PATH, CHECK_CSS)

# 不允许出现在相对路径答案里的东西：协议、主机、根路径、盘符
ABSOLUTE_PATTERN = re.compile(
    r'^(?:[a-zA-Z][a-zA-Z0-9+.-]*:|//|\\\\|/)'
)

# 这些属性天然承载资源引用，编译时把它们标成 relative_path 候选
RESOURCE_ATTRIBUTES = ('src', 'href', 'poster', 'data', 'data-src')


class HtmlFormatError(ValueError):
    """文件无法按 UTF-8 解码，或根本不是可解析的 HTML 结构。"""


class HtmlCompileError(ValueError):
    """模板或规则配置有误，教师端保存前应当被拦下。"""


# ─── 解析 ────────────────────────────────────────────────────────────────────

def decode_html(data):
    """按 PRD 只接受 UTF-8 与 UTF-8 BOM。返回去掉 BOM 的文本。"""
    if not isinstance(data, (bytes, bytearray)):
        raise HtmlFormatError('文件内容不是二进制数据')
    raw = bytes(data)
    if not raw.strip():
        raise HtmlFormatError('文件是空的')
    if raw.startswith(b'\xef\xbb\xbf'):
        raw = raw[3:]
    try:
        return raw.decode('utf-8')
    except UnicodeDecodeError as exc:
        raise HtmlFormatError('文件不是 UTF-8 编码，请另存为 UTF-8 后重新上传') from exc


def parse_html(text):
    """解析成无命名空间的 ElementTree 元素（``html`` 根）。

    使用 html5lib 的 HTML5 树构建语义，与浏览器纠错行为一致：
    未闭合标签、标签乱序都能得到和浏览器相同的树，判分不会因为写得糙而错位。
    """
    try:
        return html5lib.parse(text, treebuilder='etree', namespaceHTMLElements=False)
    except Exception as exc:  # html5lib 的异常类型不稳定，统一折算成格式错误
        raise HtmlFormatError('文件内容无法解析为 HTML') from exc


def _local_name(tag):
    if not isinstance(tag, str):
        return ''
    return tag.rsplit('}', 1)[-1].lower()


def _marker_of(value):
    """一个字符串整体就是一个编号时返回该编号，否则返回 None。"""
    text = (value or '').strip()
    if not text:
        return None
    if text in CIRCLED:
        return text
    match = BRACED_PATTERN.match(text)
    if match:
        return text
    return None


def _element_text(elem):
    """元素全部可见文本（拼接子元素），用于 text 类判定。"""
    return ''.join(part or '' for part in elem.itertext())


# 脚本里的内容既不是题目文本，也不参与判分，遍历时整棵跳过。
# 样式表不跳过——它按 CSS 声明单独扫描（见 _css_candidates），这样 color /
# background-color / opacity 这类属性值也能挖空。
SKIP_TAGS = ('script',)


def _path_of(root, target):
    """目标元素到根的定位路径：``[[tag, 同标签序号, 子元素绝对下标], ...]``。

    同时记录「同标签序号」和「绝对下标」：前者用于定位（学生多包一层 ``<div>``
    不会挤偏），后者用于诊断——目标位置还在、只是标签被改了，要能报出改成了什么。
    """
    path = []

    def walk(node, trail):
        if node is target:
            path.extend(trail)
            return True
        counts = {}
        for flat, child in enumerate(list(node)):
            if not isinstance(child.tag, str):
                continue
            name = _local_name(child.tag)
            index = counts.get(name, 0)
            counts[name] = index + 1
            if walk(child, trail + [[name, index, flat]]):
                return True
        return False

    if not walk(root, []):
        return []
    return path


def _resolve(root, locator):
    """按定位器找回元素，返回 ``(元素, 失败原因)``。

    失败原因区分 ``id_missing`` / ``missing`` / ``tag_changed:<标签>``，
    这样复核时老师能看出是「元素结构被改」还是「只是标签写错了」。
    """
    if not isinstance(locator, dict):
        return None, 'missing'
    if locator.get('type') == 'id':
        wanted = locator.get('id')
        if not wanted:
            return None, 'missing'
        for elem in root.iter():
            if isinstance(elem.tag, str) and elem.attrib.get('id') == wanted:
                return elem, ''
        return None, 'id_missing'

    node = root
    for step in locator.get('path') or []:
        tag = step[0]
        index = step[1] if len(step) > 1 else 0
        flat = step[2] if len(step) > 2 else None
        counts = {}
        found = None
        for child in list(node):
            if not isinstance(child.tag, str):
                continue
            name = _local_name(child.tag)
            if name != tag:
                continue
            if counts.get(tag, 0) == index:
                found = child
                break
            counts[tag] = counts.get(tag, 0) + 1
        if found is None:
            if flat is not None:
                children = [child for child in list(node) if isinstance(child.tag, str)]
                if flat < len(children):
                    # 位置还在但标签变了，如实告诉老师改成了哪个标签
                    return None, f'tag_changed:{_local_name(children[flat].tag)}'
            return None, 'missing'
        node = found
    return node, ''


# ─── 模板编译 ────────────────────────────────────────────────────────────────

def collect_candidates(template_bytes):
    """扫描模板，列出所有「整块就是编号」的位置，供教师填写答案。

    返回 ``[{marker, kind_hint, tag, attribute, locator, preview}]``，按模板出现顺序。
    同一编号出现多次会在返回值里重复出现，保存时由 ``build_rules`` 报重复错误。
    ``<style>`` 里的空位按 CSS 声明扫描（``h1 { color: ②; }``），
    其余元素按「元素文本 / 属性值」扫描。
    """
    text = decode_html(template_bytes)
    root = parse_html(text)
    candidates = []
    _walk_candidates(root, root, candidates)
    return candidates


def _walk_candidates(root, node, out):
    """按文档顺序收集空位：脚本跳过，样式表按 CSS 声明扫。"""
    for child in list(node):
        if not isinstance(child.tag, str):
            continue
        name = _local_name(child.tag)
        if name in SKIP_TAGS:
            continue
        if name == 'style':
            out.extend(_css_candidates(child))
            continue
        _element_candidates(root, child, out)
        _walk_candidates(root, child, out)


def _element_candidates(root, elem, out):
    """一个元素的空位：文字整块是编号，或某个属性值整块是编号。"""
    tag = _local_name(elem.tag)
    own_text = _marker_of(elem.text)
    # 只有「元素里除了这个编号没有别的文字和子元素」才算文本空位
    if own_text and not list(elem):
        out.append({
            'marker': own_text,
            'kind_hint': CHECK_TEXT,
            'tag': tag,
            'attribute': '',
            'locator': _locator_for(root, elem),
            'preview': (elem.text or '').strip(),
        })
    for name, value in elem.attrib.items():
        marker = _marker_of(value)
        if not marker:
            continue
        attr = (name or '').lower()
        out.append({
            'marker': marker,
            'kind_hint': (
                CHECK_RELATIVE_PATH if attr in RESOURCE_ATTRIBUTES else CHECK_ATTRIBUTE
            ),
            'tag': tag,
            'attribute': attr,
            'locator': _locator_for(root, elem),
            'preview': f'<{tag} {attr}="{marker}">',
        })


# ─── 样式表 ──────────────────────────────────────────────────────────────────

CSS_RULE = re.compile(r'([^{}]+)\{([^{}]*)\}')
CSS_COMMENT = re.compile(r'/\*.*?\*/', re.S)


def _iter_css_rules(text):
    """把样式表拆成 ``(选择器, 声明块)``。只处理最朴素的规则，够课堂题使用。"""
    cleaned = CSS_COMMENT.sub('', text or '')
    for match in CSS_RULE.finditer(cleaned):
        selector = ' '.join(match.group(1).split())
        if selector:
            yield selector, match.group(2)


def _iter_css_decls(body):
    """把声明块拆成 ``(属性名, 值)``。"""
    for part in (body or '').split(';'):
        prop, sep, value = part.partition(':')
        if not sep:
            continue
        prop = prop.strip().lower()
        if not prop:
            continue
        yield prop, value.strip()


def _style_elements(root):
    return [elem for elem in root.iter()
            if isinstance(elem.tag, str) and _local_name(elem.tag) == 'style']


def _css_candidates(style_elem):
    """样式表里「值整块是编号」的声明，如 ``h1 { color: ②; }``。"""
    out = []
    seen = {}
    for selector, body in _iter_css_rules(''.join(style_elem.itertext())):
        index = seen.get(selector, 0)
        seen[selector] = index + 1
        for prop, value in _iter_css_decls(body):
            marker = _marker_of(value)
            if not marker:
                continue
            out.append({
                'marker': marker,
                'kind_hint': CHECK_CSS,
                'tag': 'style',
                'attribute': prop,
                'selector': selector,
                'locator': {
                    'type': 'css', 'selector': selector,
                    'rule_index': index, 'property': prop,
                },
                'preview': f'{selector} {{ {prop}: {marker}; }}',
            })
    return out


def _same_css_value(actual, expected):
    """CSS 值比对：忽略空白与大小写；纯数字（如 opacity）按数值比。"""
    left = ' '.join((actual or '').split()).lower()
    right = ' '.join((expected or '').split()).lower()
    if left == right:
        return True
    try:
        return abs(float(left) - float(right)) < 1e-9
    except ValueError:
        return False


def _judge_css(root, locator, expected):
    """按选择器 + 属性名找回学生写的值。"""
    selector = locator.get('selector') or ''
    property_name = (locator.get('property') or '').lower()
    index = locator.get('rule_index') or 0
    bodies = []
    for style_elem in _style_elements(root):
        for sel, body in _iter_css_rules(''.join(style_elem.itertext())):
            if sel.lower() == selector.lower():
                bodies.append(body)
    if index >= len(bodies):
        return False, '', f'样式表里找不到 {selector} 这条规则'
    actual = None
    for prop, value in _iter_css_decls(bodies[index]):
        if prop == property_name:
            actual = value
            break
    if actual is None:
        return False, '', f'{selector} 里没有写 {property_name}'
    actual = actual.strip().rstrip(';').strip()
    if not actual:
        return False, actual, f'{property_name} 是空的'
    ok = _same_css_value(actual, expected)
    return ok, actual, '' if ok else f'{property_name} 的值与参考答案不一致'


def _locator_for(root, elem):
    """有唯一 id 就用 id，否则退回结构路径。"""
    element_id = elem.attrib.get('id')
    if element_id and element_id.strip():
        same = [node for node in root.iter()
                if isinstance(node.tag, str) and node.attrib.get('id') == element_id]
        if len(same) == 1:
            return {'type': 'id', 'id': element_id, 'tag': _local_name(elem.tag)}
    return {'type': 'path', 'tag': _local_name(elem.tag), 'path': _path_of(root, elem)}


def build_rules(candidates, answers):
    """把教师的答案并入编译结果，产出可固化进快照的规则。

    ``answers`` 是按 marker 提供的
    ``{marker, label, kind, attribute, expected}`` 列表；
    缺失、重复、越权（答案不在素材清单里）都会抛 ``HtmlCompileError``，
    让教师端在保存前就看到具体是第几空有问题。
    """
    by_marker = {}
    for item in candidates:
        by_marker.setdefault(item['marker'], []).append(item)

    duplicates = sorted(marker for marker, rows in by_marker.items() if len(rows) > 1)
    if duplicates:
        raise HtmlCompileError(
            '模板里同一个编号出现了多次，无法定位：' + '、'.join(duplicates)
        )

    answer_by_marker = {}
    for row in answers or []:
        marker = (row.get('marker') or '').strip()
        if not marker:
            continue
        if marker in answer_by_marker:
            raise HtmlCompileError(f'编号 {marker} 的答案填了两次')
        answer_by_marker[marker] = row

    unknown = sorted(set(answer_by_marker) - set(by_marker))
    if unknown:
        raise HtmlCompileError(
            '模板里找不到这些编号：' + '、'.join(unknown) + '，请检查模板或重新识别空位'
        )

    rules = []
    for index, marker in enumerate(
        # 保持模板出现顺序，blank_id 由它生成，学生对空位的编号也据此稳定
        [item['marker'] for item in candidates], start=1,
    ):
        candidate = by_marker[marker][0]
        row = answer_by_marker.get(marker)
        if row is None:
            raise HtmlCompileError(f'编号 {marker} 还没有填写答案')
        kind = (row.get('kind') or candidate['kind_hint'] or CHECK_TEXT).strip()
        if kind not in CHECK_CHOICES:
            raise HtmlCompileError(f'编号 {marker} 的检查类型不支持：{kind}')
        attribute = (row.get('attribute') or candidate['attribute'] or '').strip().lower()
        if kind in (CHECK_ATTRIBUTE, CHECK_RELATIVE_PATH) and not attribute:
            raise HtmlCompileError(f'编号 {marker} 是属性检查，但没指定属性名')
        if kind == CHECK_CSS and not attribute:
            raise HtmlCompileError(f'编号 {marker} 是样式值检查，但没指定 CSS 属性名')
        if kind == CHECK_TEXT:
            attribute = ''
        expected = row.get('expected')
        expected = '' if expected is None else str(expected).strip()
        if not expected:
            raise HtmlCompileError(f'编号 {marker} 还没有填写参考答案')
        if kind == CHECK_RELATIVE_PATH and _is_absolute_path(expected):
            raise HtmlCompileError(
                f'编号 {marker} 的参考答案不能是绝对路径或网络地址，请填相对路径'
            )
        # 样式值检查的定位器带上属性名：教师改了属性名也能对上
        locator = dict(candidate['locator'])
        if kind == CHECK_CSS:
            locator['property'] = attribute
        rules.append({
            'blank_id': f'b{index}',
            'marker': marker,
            'label': (row.get('label') or '').strip() or f'第 {index} 空',
            'kind': kind,
            'attribute': attribute,
            'tag': candidate['tag'],
            'selector': candidate.get('selector', ''),
            'locator': locator,
            'expected': expected,
        })
    if not rules:
        raise HtmlCompileError('模板里没有识别到任何编号，请检查是否用了 ① 这类空位编号')
    return rules


def validate_assets(assets, rules):
    """相对路径题的答案必须落在登记的资源清单里，否则判分永远不可能命中。"""
    known = {_normalize_asset(item) for item in (assets or [])}
    missing = []
    for rule in rules:
        if rule.get('kind') != CHECK_RELATIVE_PATH:
            continue
        target = _normalize_asset(rule.get('expected'))
        if target and target not in known:
            missing.append(f"{rule['marker']} → {rule['expected']}")
    if missing:
        raise HtmlCompileError(
            '这些路径答案没有登记在素材清单里：' + '、'.join(missing)
        )


# ─── 判分 ────────────────────────────────────────────────────────────────────

def _is_absolute_path(value):
    return bool(ABSOLUTE_PATTERN.match((value or '').strip()))


def _normalize_asset(value):
    """素材路径归一化：统一斜杠、去掉 ./、解析 ..，保留大小写。"""
    text = (value or '').strip().replace('\\', '/')
    if not text or _is_absolute_path(text):
        return ''
    normalized = posixpath.normpath(text)
    if normalized == '.' or normalized.startswith('../') or normalized == '..':
        return ''
    return normalized


def _has_base_tag(root):
    for elem in root.iter():
        if isinstance(elem.tag, str) and _local_name(elem.tag) == 'base':
            return True
    return False


def _judge_text(elem, expected):
    actual = _element_text(elem).strip()
    if not actual:
        return False, actual, '目标元素里没有文字'
    # 文本按解析后的实际内容比较，只忽略首尾空白；中间文字差异算错
    return actual == expected.strip(), actual, '' if actual == expected.strip() else '文字与参考答案不一致'


def _judge_attribute(elem, attribute, expected):
    if attribute not in elem.attrib:
        return False, '', f'目标元素没有 {attribute} 属性'
    actual = (elem.attrib.get(attribute) or '').strip()
    ok = actual == expected.strip()
    return ok, actual, '' if ok else f'{attribute} 的值与参考答案不一致'


def _judge_relative_path(elem, attribute, expected, assets, has_base):
    if attribute not in elem.attrib:
        return False, '', f'目标元素没有 {attribute} 属性'
    actual = (elem.attrib.get(attribute) or '').strip()
    if not actual:
        return False, actual, f'{attribute} 是空的'
    if has_base:
        return False, actual, '页面里用了 <base>，相对路径的基准被改变'
    if _is_absolute_path(actual):
        return False, actual, '用了绝对路径或网络地址，不算相对路径'
    normalized = _normalize_asset(actual)
    if not normalized:
        return False, actual, '路径越出了素材目录'
    if normalized not in {_normalize_asset(item) for item in (assets or [])}:
        return False, actual, '指向了未登记的文件'
    target = _normalize_asset(expected)
    if normalized != target:
        return False, actual, '路径指向的文件与参考答案不同'
    return True, actual, ''


def judge_submission(source_bytes, rules, assets=()):
    """按规则逐空判定，返回 ``[{blank_id, marker, label, ok, actual, expected, reason}]``。

    定位失败、标签变化、属性缺失会给出**可区分**的原因，教师复核能看出是「没写」还是
    「写错地方」，而不是笼统一句 0 分。
    """
    text = decode_html(source_bytes)
    root = parse_html(text)
    has_base = _has_base_tag(root)
    results = []
    for rule in rules or []:
        kind = rule.get('kind')
        expected = rule.get('expected') or ''
        attribute = (rule.get('attribute') or '').lower()
        locator = rule.get('locator') or {}
        base_row = {
            'blank_id': rule.get('blank_id'),
            'marker': rule.get('marker'),
            'label': rule.get('label') or rule.get('marker'),
            'expected': expected,
        }
        if kind == CHECK_CSS:
            ok, actual, reason = _judge_css(root, locator, expected)
            results.append({**base_row, 'ok': ok, 'actual': actual, 'reason': reason})
            continue
        elem, miss_reason = _resolve(root, locator)
        expected_tag = (locator.get('tag') or rule.get('tag') or '').lower()
        if elem is None:
            if miss_reason.startswith('tag_changed:'):
                actual_tag = miss_reason.split(':', 1)[1]
                reason = (
                    f'标签被改成了 <{actual_tag}>，应为 <{expected_tag}>'
                    if expected_tag else f'标签被改成了 <{actual_tag}>'
                )
                results.append({
                    **base_row, 'ok': False, 'actual': f'<{actual_tag}>', 'reason': reason,
                })
            else:
                results.append({
                    **base_row, 'ok': False, 'actual': '',
                    'reason': '没有找到目标位置，可能改动了元素结构',
                })
            continue
        actual_tag = _local_name(elem.tag)
        if expected_tag and actual_tag != expected_tag:
            results.append({
                **base_row, 'ok': False, 'actual': f'<{actual_tag}>',
                'reason': f'标签被改成了 <{actual_tag}>，应为 <{expected_tag}>',
            })
            continue
        if kind == CHECK_TEXT:
            ok, actual, reason = _judge_text(elem, expected)
        elif kind == CHECK_RELATIVE_PATH:
            ok, actual, reason = _judge_relative_path(
                elem, attribute, expected, assets, has_base,
            )
        else:
            ok, actual, reason = _judge_attribute(elem, attribute, expected)
        results.append({**base_row, 'ok': ok, 'actual': actual, 'reason': reason})
    return results


def summarize(blanks):
    """把判定结果压成答题摘要，写进 ``answers_json[item_id]``。"""
    total = len(blanks or [])
    hit = sum(1 for row in blanks or [] if row.get('ok'))
    return {'hit': hit, 'total': total, 'blanks': blanks or []}
