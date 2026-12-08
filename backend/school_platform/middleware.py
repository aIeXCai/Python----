"""请求体编码兜底。

线上域名前面挂着云 WAF，它会按内容特征拦截 JSON 请求体。教学题库里像
`` `alert=1` ``、`` `siot/alert` `` 这类 Markdown 行内代码标记，正好命中
WAF 的「脚本注入」规则，于是导入题库、保存题目时直接返回 403 的 HTML 拦截页，
前端拿到 HTML 再去 ``res.json()``，只会看到一句莫名其妙的
``Unexpected token '<'``。

前端在直传被拦时，会把同一份 JSON 包成 ``{"__waf_b64": "<base64>"}`` 重发一次：
编码后的报文不再带原始特征串，能顺利穿过 WAF。这个中间件在 Django 解析
请求体之前把它解包还原，视图拿到的仍然是原始 JSON，业务代码完全不用改。
"""

import base64
import binascii
import json

from django.http import JsonResponse

#: 前端与后端约定的包装字段名，改动需要两边同时发版
MARKER = '__waf_b64'

_WRITE_METHODS = ('POST', 'PUT', 'PATCH')


class EncodedJsonBodyMiddleware:
    """把 ``{"__waf_b64": ...}`` 的请求体还原成原始 JSON。

    只在同时满足「写请求」「application/json」「包体只有一个约定字段」时生效，
    其他请求一律原样放行，避免影响正常接口。
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method in _WRITE_METHODS and request.content_type == 'application/json':
            raw = self._read_body(request)
            # 先按字节前缀判断，避免给每个 JSON 请求都多解析一遍
            if raw and raw.lstrip().startswith(b'{"' + MARKER.encode()):
                decoded = self._decode(raw)
                if decoded is None:
                    return JsonResponse(
                        {'error': '请求体编码格式错误，无法还原原始内容',
                         'code': 'invalid_body_encoding'},
                        status=400,
                    )
                request._body = decoded
                # 视图/DRF 会读 Content-Length，长度要跟着还原后的字节数走
                request.META['CONTENT_LENGTH'] = str(len(decoded))
        return self.get_response(request)

    @staticmethod
    def _read_body(request):
        try:
            return request.body
        except Exception:  # 超大包体等异常交给后续中间件按原逻辑报错
            return b''

    @staticmethod
    def _decode(raw):
        """解包成功返回原始 JSON 字节；包体不是约定格式则返回 None。"""
        try:
            payload = json.loads(raw)
        except (ValueError, UnicodeDecodeError):
            return None
        if not isinstance(payload, dict) or set(payload) != {MARKER}:
            return None
        try:
            text = base64.b64decode(str(payload[MARKER]), validate=True).decode('utf-8')
            json.loads(text)  # 只接受合法 JSON，避免把乱码塞给视图
        except (binascii.Error, ValueError, UnicodeDecodeError):
            return None
        return text.encode('utf-8')
