"""题干配图上传。

老师出题时把课本截图、拓扑图之类传上来，接口返回可直接粘进题干的 Markdown
（`![说明](/media/quiz-images/202611/xxx.png)`）。题目正文本身仍是纯文本字段，
图片以 Markdown 形式内嵌在文字里，因此：
  - 试卷快照 snapshot_json / blueprint_json 不需要改结构，历史场次天然兼容；
  - 学生端只要渲染器支持 ![]()，作答页、结果页、统计页会一起生效。

不引入 Pillow：只按文件头魔数判断真实类型，避免把 .exe 改名成 .png 传上来。
"""

from django.utils import timezone
from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from school_platform.question_images import (
    ALLOWED_LABEL,
    MAX_IMAGE_BYTES,
    detect_image_extension,
    safe_alt,
    save_image_bytes,
)
from users.permissions import IsTeacher

_safe_alt = safe_alt


class QuestionImageUploadView(APIView):
    """POST /api/admin/info/images/  multipart: file, 可选 alt。"""

    permission_classes = [IsTeacher]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        upload = request.FILES.get('file')
        if upload is None:
            return Response({'error': '没有收到图片文件。'}, status=status.HTTP_400_BAD_REQUEST)
        if upload.size <= 0:
            return Response({'error': '图片是空文件。'}, status=status.HTTP_400_BAD_REQUEST)
        if upload.size > MAX_IMAGE_BYTES:
            limit_mb = MAX_IMAGE_BYTES // (1024 * 1024)
            return Response(
                {'error': f'图片不能超过 {limit_mb}MB，请压缩或裁剪后再上传。'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        head = upload.read(16)
        upload.seek(0)
        ext = detect_image_extension(head)
        if not ext:
            return Response(
                {'error': f'只支持 {ALLOWED_LABEL} 格式的图片。'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        now = timezone.localtime()
        url = save_image_bytes(upload.read(), ext, now=now)
        alt = safe_alt(request.data.get('alt'))
        return Response(
            {
                'url': url,
                'alt': alt,
                'markdown': f'![{alt}]({url})',
                'size': upload.size,
            },
            status=status.HTTP_201_CREATED,
        )
