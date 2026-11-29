"""
URL configuration for school_platform project.
"""
from django.contrib import admin
from django.urls import path, re_path, include
from django.conf import settings
from django.views.static import serve as static_serve
from school_platform import errors, health

handler400 = errors.bad_request
handler403 = errors.permission_denied
handler404 = errors.page_not_found
handler500 = errors.server_error

urlpatterns = [
    path('internal/runner/v1/', include('execution.urls_internal')),
    path('api/health/live/', health.live, name='health-live'),
    path('api/health/ready/', health.ready, name='health-ready'),
    path('admin/', admin.site.urls),
    path('api/auth/', include('users.urls')),
    path('api/ai/', include('ai_courses.urls')),
    path('api/', include('info_tech.urls')),           # admin 路由 /api/admin/info/
    path('api/info/', include('info_tech.urls_student')),  # 学生路由 /api/info/
    path('api/chat/', include('chat.urls')),
    path('api/typing/', include('typing_practice.urls')),
    path('api/points/', include('points.urls')),
]

# 媒体文件（题干配图、课件）：开发与生产都由 Django 直接托管。
# 校内是几十人的小流量，图片总量小，不值得为它单独上 nginx；deploy/public/server.py
# 已把 /media/ 反代回 Django，若这里只在 DEBUG 下注册，生产环境上传后会 404。
urlpatterns += [
    re_path(r'^media/(?P<path>.*)$', static_serve, {'document_root': settings.MEDIA_ROOT}),
]
