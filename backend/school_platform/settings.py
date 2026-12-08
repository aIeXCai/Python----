"""
Django settings for school_platform project.
"""

import os
from pathlib import Path
from dotenv import load_dotenv

from .database import build_database_settings, get_database_engine
from .environment import (
    get_bool,
    get_environment,
    get_int,
    get_list,
    validate_production_settings,
)

BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / '.env.security.local')
load_dotenv(BASE_DIR / '.env')

ENVIRONMENT = get_environment()
# Local Runner and Django share only the runner protocol settings. Test runs do
# not load machine-local runtime state; explicit process values keep precedence.
if ENVIRONMENT != 'test':
    load_dotenv(BASE_DIR.parent / '.env.runner.local')
DEVELOPMENT_SECRET_KEY = 'django-insecure-development-only-change-me'
TEST_SECRET_KEY = 'django-insecure-test-environment-only'

if ENVIRONMENT == 'production':
    default_secret_key = ''
elif ENVIRONMENT == 'test':
    default_secret_key = TEST_SECRET_KEY
else:
    default_secret_key = DEVELOPMENT_SECRET_KEY

SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY', default_secret_key)
DEBUG = get_bool('DJANGO_DEBUG', default=ENVIRONMENT == 'development')

default_hosts = {
    'development': ('localhost', '127.0.0.1', '[::1]'),
    'test': ('testserver', 'localhost'),
    'production': (),
}[ENVIRONMENT]
ALLOWED_HOSTS = get_list('DJANGO_ALLOWED_HOSTS', default=default_hosts)
CORS_ALLOWED_ORIGINS = get_list('DJANGO_CORS_ALLOWED_ORIGINS')
CSRF_TRUSTED_ORIGINS = get_list('DJANGO_CSRF_TRUSTED_ORIGINS')
CORS_ALLOW_ALL_ORIGINS = False
DATABASE_ENGINE = get_database_engine()

from users.security import parse_password_key_config  # noqa: E402

STUDENT_PASSWORD_KEY_CONFIG = parse_password_key_config(
    os.environ.get('DJANGO_STUDENT_PASSWORD_KEYS', ''),
    os.environ.get('DJANGO_STUDENT_PASSWORD_PRIMARY_KEY_ID', ''),
)
TOKEN_TTL_HOURS = get_int('DJANGO_TOKEN_TTL_HOURS', 12, minimum=1, maximum=720)
PASSWORD_REVEAL_LIMIT = get_int('DJANGO_PASSWORD_REVEAL_LIMIT', 30, minimum=1, maximum=300)
PASSWORD_REVEAL_SECONDS = get_int('DJANGO_PASSWORD_REVEAL_SECONDS', 30, minimum=5, maximum=300)

# Student code is only queued by Django. It is never executed in a Web worker.
CODE_EXECUTION_ENABLED = get_bool(
    'CODE_EXECUTION_ENABLED',
    default=ENVIRONMENT != 'production',
)
# Refuse new tasks when no local Runner has a fresh online heartbeat. Tests
# and installations without Local Runner remain unchanged unless their explicit
# Runner configuration opts into this runtime check.
EXECUTION_REQUIRE_HEALTHY_RUNNER = get_bool(
    'EXECUTION_REQUIRE_HEALTHY_RUNNER',
    default=False,
)
EXECUTION_CODE_MAX_BYTES = get_int(
    'EXECUTION_CODE_MAX_BYTES', 65536, minimum=1, maximum=1048576,
)
EXECUTION_STDIN_MAX_BYTES = get_int(
    'EXECUTION_STDIN_MAX_BYTES', 65536, minimum=0, maximum=1048576,
)
EXECUTION_TEST_CASE_MAX_BYTES = get_int(
    'EXECUTION_TEST_CASE_MAX_BYTES', 65536, minimum=1, maximum=1048576,
)
EXECUTION_TEST_CASES_MAX = get_int(
    'EXECUTION_TEST_CASES_MAX', 100, minimum=1, maximum=1000,
)
EXECUTION_USER_RUNNING_LIMIT = get_int(
    'EXECUTION_USER_RUNNING_LIMIT', 1, minimum=1, maximum=20,
)
EXECUTION_USER_QUEUED_LIMIT = get_int(
    'EXECUTION_USER_QUEUED_LIMIT', 2, minimum=1, maximum=100,
)
EXECUTION_QUEUE_TTL_SECONDS = get_int(
    'EXECUTION_QUEUE_TTL_SECONDS', 120, minimum=10, maximum=3600,
)
EXECUTION_LEASE_SECONDS = get_int(
    'EXECUTION_LEASE_SECONDS', 30, minimum=10, maximum=300,
)
EXECUTION_MAX_ATTEMPTS = get_int(
    'EXECUTION_MAX_ATTEMPTS', 2, minimum=1, maximum=10,
)
EXECUTION_MAX_OUTPUT_BYTES = get_int(
    'EXECUTION_MAX_OUTPUT_BYTES', 131072, minimum=1024, maximum=1048576,
)
EXECUTION_MAX_RESULT_BYTES = get_int(
    'EXECUTION_MAX_RESULT_BYTES', 262144, minimum=1024, maximum=2097152,
)
RUNNER_PROTOCOL_VERSION = os.environ.get('RUNNER_PROTOCOL_VERSION', 'runner.v1').strip()
RUNNER_SERVICE_SECRET = os.environ.get('RUNNER_SERVICE_SECRET', '')
RUNNER_CLOCK_SKEW_SECONDS = get_int(
    'RUNNER_CLOCK_SKEW_SECONDS', 60, minimum=10, maximum=300,
)
RUNNER_RECEIPT_TTL_SECONDS = get_int(
    'RUNNER_RECEIPT_TTL_SECONDS', 86400, minimum=300, maximum=604800,
)
RUNNER_NODE_STALE_SECONDS = get_int(
    'RUNNER_NODE_STALE_SECONDS', 30, minimum=10, maximum=300,
)

if ENVIRONMENT == 'production' and CODE_EXECUTION_ENABLED:
    from django.core.exceptions import ImproperlyConfigured

    if len(RUNNER_SERVICE_SECRET) < 32 or RUNNER_SERVICE_SECRET.startswith('replace-'):
        raise ImproperlyConfigured(
            '生产环境启用代码执行时，RUNNER_SERVICE_SECRET 必须是至少 32 位的独立密钥。'
        )

if ENVIRONMENT == 'production' and not STUDENT_PASSWORD_KEY_CONFIG.configured:
    from django.core.exceptions import ImproperlyConfigured

    raise ImproperlyConfigured(
        '生产环境必须配置有效的学生密码加密密钥和主密钥 ID。'
    )

validate_production_settings(
    environment=ENVIRONMENT,
    secret_key=SECRET_KEY,
    debug=DEBUG,
    allowed_hosts=ALLOWED_HOSTS,
    cors_allowed_origins=CORS_ALLOWED_ORIGINS,
    csrf_trusted_origins=CSRF_TRUSTED_ORIGINS,
    development_secret_key=DEVELOPMENT_SECRET_KEY,
    database_engine=DATABASE_ENGINE,
)

# Application definition
INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    # 第三方
    'rest_framework',
    'rest_framework.authtoken',
    'corsheaders',
    # 自定义 app
    'users',
    'ai_courses',
    'info_tech',
    'chat',
    'platform_ops',
    'execution',
    'typing_practice',
    'points',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'corsheaders.middleware.CorsMiddleware',  # CORS 要在最前面
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    # 云 WAF 会按内容特征拦截含行内代码标记的 JSON 请求体，前端被拦后会改用
    # {"__waf_b64": ...} 编码重发；这里在视图之前还原，业务代码无感知。
    'school_platform.middleware.EncodedJsonBodyMiddleware',
]

ROOT_URLCONF = 'school_platform.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'school_platform.wsgi.application'

# Database
DATABASES = {
    'default': build_database_settings(BASE_DIR, ENVIRONMENT),
}

# 自定义用户模型
AUTH_USER_MODEL = 'users.CustomUser'

# Password validation
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

# Django REST Framework
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'users.authentication.ExpiringTokenAuthentication',
        'rest_framework.authentication.SessionAuthentication',
    ],
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.IsAuthenticated',
    ],
    'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
    'PAGE_SIZE': 50,
}

# Internationalization
LANGUAGE_CODE = 'zh-hans'
TIME_ZONE = 'Asia/Shanghai'
USE_I18N = True
USE_TZ = True

# Static files
STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'

# Media files（上传的课件、quiz JSON等）
MEDIA_URL = '/media/'
# 允许用 DJANGO_MEDIA_ROOT 指到持久化目录。线上发布包每次都会用源码覆盖 app/，
# 图片留在 BASE_DIR/media 会随发布丢失，因此 start.sh 里指向 data/media。
MEDIA_ROOT = Path(os.environ.get('DJANGO_MEDIA_ROOT') or (BASE_DIR / 'media'))

# AI课题目目录（与 server.py 共用，在 backend/ 的上一层）
PROBLEMS_DIR = BASE_DIR.parent / 'problems'

# Submissions 目录

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Production security. Local development stays on HTTP; production is expected
# to run behind an HTTPS reverse proxy.
IS_PRODUCTION = ENVIRONMENT == 'production'
TYPING_PRACTICE_FORMAL = get_bool('TYPING_PRACTICE_FORMAL', default=IS_PRODUCTION)
# 积分系统上线时刻（ISO 8601）。早于该时刻结算的成绩不发积分，避免历史数据被补发。
# 留空表示不设限（服务只在结算时记账，本身不会回溯历史）。
POINTS_START_AT = (os.environ.get('POINTS_START_AT') or '').strip()
# 道号（疾风/智识/双修）判定参数：弱项达到强项的这个比例即算「双修」。
# 觉得双修太难（人人都是疾风）就调低，如 0.6；调高到 0.8 则只有极均衡的学生能拿。
POINTS_PATH_BALANCE_RATIO = (os.environ.get('POINTS_PATH_BALANCE_RATIO') or '0.7').strip()
POINTS_PATH_MIN = (os.environ.get('POINTS_PATH_MIN') or '50').strip()
# 打字积分折算系数（默认 0.6）。打字可无限重复、小测一场封顶 100 分，
# 若 1:1 发放则「2 次打字 + 1 次小测」的标准节奏下打字恒为小测两倍，
# 道号「智识」永远出不来。折算后标准节奏约 120 : 100，两条路才可比。
POINTS_TYPING_WEIGHT = (os.environ.get('POINTS_TYPING_WEIGHT') or '0.6').strip()
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https') if IS_PRODUCTION else None
SECURE_SSL_REDIRECT = get_bool('DJANGO_SECURE_SSL_REDIRECT', default=IS_PRODUCTION)
SESSION_COOKIE_SECURE = get_bool('DJANGO_SESSION_COOKIE_SECURE', default=IS_PRODUCTION)
CSRF_COOKIE_SECURE = get_bool('DJANGO_CSRF_COOKIE_SECURE', default=IS_PRODUCTION)
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_HSTS_SECONDS = 31536000 if IS_PRODUCTION else 0
SECURE_HSTS_INCLUDE_SUBDOMAINS = IS_PRODUCTION
SECURE_HSTS_PRELOAD = IS_PRODUCTION
X_FRAME_OPTIONS = 'DENY'

# Console logging is suitable for local terminals now and cloud log collection
# later. No request bodies, cookies, or authorization headers are logged.
LOG_LEVEL = os.environ.get(
    'DJANGO_LOG_LEVEL',
    'WARNING' if ENVIRONMENT == 'test' else 'INFO',
).strip().upper()
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'standard': {
            'format': '{asctime} {levelname} {name} {message}',
            'style': '{',
        },
    },
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
            'formatter': 'standard',
        },
    },
    'root': {
        'handlers': ['console'],
        'level': LOG_LEVEL,
    },
    'loggers': {
        'django': {
            'handlers': ['console'],
            'level': LOG_LEVEL,
            'propagate': False,
        },
    },
}

# MiniMax API 配置
MINIMAX_API_KEY = os.environ.get('MINIMAX_API_KEY', '')
MINIMAX_API_BASE = 'https://api.minimax.chat/v1'
MINIMAX_MODEL = 'minimax-m2.5'
