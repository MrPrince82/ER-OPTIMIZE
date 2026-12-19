"""
Django settings for backend project (ER-OPTIMIZE).
"""

from pathlib import Path
import os
import dj_database_url
from dotenv import load_dotenv

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent

# Load environment variables from .env if present (root or backend)
load_dotenv(BASE_DIR.parent / '.env')
load_dotenv(BASE_DIR / '.env')

# Security Settings (Environment-driven with safe development fallbacks)
SECRET_KEY = os.environ.get(
    'DJANGO_SECRET_KEY',
    os.environ.get('SECRET_KEY', 'django-insecure-s+ir_-%#j$50n=)aoqrkb1v(m@^-m_l1dtk0$zf)55a+aisuf-')
)

DEBUG = os.environ.get('DJANGO_DEBUG', os.environ.get('DEBUG', 'True')).lower() in ('true', '1', 'yes')

PUBLIC_TUNNEL_HOST = os.environ.get('PUBLIC_TUNNEL_HOST', '').strip().removeprefix('https://').removeprefix('http://').rstrip('/')

_allowed_hosts_env = os.environ.get('ALLOWED_HOSTS', '127.0.0.1,localhost')
_parsed_hosts = [h.strip() for h in _allowed_hosts_env.split(',') if h.strip()]

if DEBUG:
    ALLOWED_HOSTS = ['*'] if _allowed_hosts_env.strip() == '*' else _parsed_hosts
else:
    # Never allow wildcard '*' when DEBUG=False (e.g., public HTTPS tunnel sessions)
    ALLOWED_HOSTS = [h for h in _parsed_hosts if h != '*']
    for _local_host in ('127.0.0.1', 'localhost'):
        if _local_host not in ALLOWED_HOSTS:
            ALLOWED_HOSTS.append(_local_host)

if PUBLIC_TUNNEL_HOST and PUBLIC_TUNNEL_HOST not in ALLOWED_HOSTS and '*' not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(PUBLIC_TUNNEL_HOST)

_csrf_trusted_env = os.environ.get('CSRF_TRUSTED_ORIGINS', '').strip()
if _csrf_trusted_env:
    CSRF_TRUSTED_ORIGINS = [o.strip() for o in _csrf_trusted_env.split(',') if o.strip() and '*' not in o]
elif DEBUG:
    CSRF_TRUSTED_ORIGINS = [
        'http://127.0.0.1:8000',
        'http://localhost:8000',
    ]
else:
    CSRF_TRUSTED_ORIGINS = []

if PUBLIC_TUNNEL_HOST:
    _tunnel_origin = f'https://{PUBLIC_TUNNEL_HOST}'
    if _tunnel_origin not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(_tunnel_origin)

SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
USE_X_FORWARDED_HOST = True
X_FRAME_OPTIONS = 'DENY'
SECURE_CONTENT_TYPE_NOSNIFF = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = 'Lax'
CSRF_COOKIE_SAMESITE = 'Lax'
SESSION_COOKIE_SECURE = os.environ.get('SECURE_COOKIES', 'False').strip().lower() in ('true', '1', 'yes')
CSRF_COOKIE_SECURE = SESSION_COOKIE_SECURE

# Django Admin Exposure (disabled when DEBUG=False unless explicitly opted in)
ENABLE_DJANGO_ADMIN = os.environ.get('ENABLE_DJANGO_ADMIN', 'True' if DEBUG else 'False').strip().lower() in ('true', '1', 'yes')

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',

    'rest_framework',
    'corsheaders',
    'emergency_api',
]

MIDDLEWARE = [
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'backend.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR.parent / 'frontend'],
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

WSGI_APPLICATION = 'backend.wsgi.application'

# Database Configuration
# Priority 1: DATABASE_URL (Standard on Render, Heroku, Railway, Supabase, Neon)
# Priority 2: Discrete DB_* environment variables (DB_NAME, DB_USER, DB_PASSWORD, DB_HOST, DB_PORT)
# Priority 3: SQLite local file fallback for offline/local development
DATABASE_URL = os.environ.get('DATABASE_URL')
DB_ENGINE = os.environ.get('DB_ENGINE', '').lower()

if DATABASE_URL:
    DATABASES = {
        'default': dj_database_url.config(
            default=DATABASE_URL,
            conn_max_age=600,
            conn_health_checks=True,
        )
    }
elif DB_ENGINE in ('postgres', 'postgresql') or (os.environ.get('DB_NAME') and os.environ.get('DB_USER') and DB_ENGINE != 'sqlite'):
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': os.environ.get('DB_NAME', 'er_optimize'),
            'USER': os.environ.get('DB_USER', 'postgres'),
            'PASSWORD': os.environ.get('DB_PASSWORD', ''),
            'HOST': os.environ.get('DB_HOST', 'localhost'),
            'PORT': os.environ.get('DB_PORT', '5432'),
            'CONN_MAX_AGE': 600,
        }
    }
elif DB_ENGINE == 'mysql':
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.mysql',
            'NAME': os.environ.get('DB_NAME', 'er_optimize'),
            'USER': os.environ.get('DB_USER', 'root'),
            'PASSWORD': os.environ.get('DB_PASSWORD', ''),
            'HOST': os.environ.get('DB_HOST', 'localhost'),
            'PORT': os.environ.get('DB_PORT', '3306'),
        }
    }
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / 'db.sqlite3',
            'OPTIONS': {
                'timeout': 25,
            }
        }
    }

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'UTC'
USE_I18N = True
USE_TZ = True

STATIC_URL = '/static/'
STATICFILES_DIRS = [
    BASE_DIR.parent / 'frontend',
]

# Private Media Storage (served strictly via authenticated API endpoints)
MEDIA_ROOT = Path(os.environ.get('MEDIA_ROOT', BASE_DIR / 'media'))

# Emergency Evidence Upload Constraints
EVIDENCE_ALLOWED_IMAGE_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.webp'}
EVIDENCE_ALLOWED_VIDEO_EXTENSIONS = {'.mp4', '.mov', '.webm'}
EVIDENCE_MAX_IMAGE_SIZE_BYTES = int(os.environ.get('EVIDENCE_MAX_IMAGE_SIZE_MB', 10)) * 1024 * 1024
EVIDENCE_MAX_VIDEO_SIZE_BYTES = int(os.environ.get('EVIDENCE_MAX_VIDEO_SIZE_MB', 50)) * 1024 * 1024
EVIDENCE_MAX_FILES_PER_REQUEST = int(os.environ.get('EVIDENCE_MAX_FILES_PER_REQUEST', 10))

# Same-Location Common Incident Grouping Configuration
INCIDENT_GROUPING_RADIUS_METERS = float(os.environ.get('INCIDENT_GROUPING_RADIUS_METERS', 100.0))
INCIDENT_GROUPING_WINDOW_MINUTES = int(os.environ.get('INCIDENT_GROUPING_WINDOW_MINUTES', 60))

# Operator / Admin Authority Credentials (configure via environment variables)
ADMIN_EMAIL = os.environ.get('ADMIN_EMAIL', 'admin@gnoida.gov.in' if DEBUG else '')
ADMIN_PASSWORD = os.environ.get('ADMIN_PASSWORD', 'adminpassword123' if DEBUG else '')
AUTH_TOKEN_SALT = os.environ.get('AUTH_TOKEN_SALT', 'er-optimize-auth-salt')

# Development-only Demo Seeding (must be explicitly enabled; never auto-seeds by default)
ENABLE_DEMO_SEED = os.environ.get('ENABLE_DEMO_SEED', 'False').strip().lower() in ('true', '1', 'yes')
DEMO_DRIVER_PIN = os.environ.get('DEMO_DRIVER_PIN', '').strip()

# External Traffic & Routing Integration (optional; when unset, traffic is marked Unavailable)
LIVE_TRAFFIC_API_PROVIDER = os.environ.get('LIVE_TRAFFIC_API_PROVIDER', '').strip().lower()
LIVE_TRAFFIC_API_KEY = os.environ.get('LIVE_TRAFFIC_API_KEY', '').strip()
ROUTING_SERVICE_URL = os.environ.get('ROUTING_SERVICE_URL', '').strip()

from corsheaders.defaults import default_headers

CORS_ALLOW_ALL_ORIGINS = (
    os.environ.get('CORS_ALLOW_ALL_ORIGINS', 'True' if DEBUG else 'False').strip().lower() in ('true', '1', 'yes')
    if DEBUG else False
)
_cors_allowed_env = os.environ.get('CORS_ALLOWED_ORIGINS', '').strip()
if _cors_allowed_env:
    CORS_ALLOWED_ORIGINS = [o.strip() for o in _cors_allowed_env.split(',') if o.strip()]
elif PUBLIC_TUNNEL_HOST:
    CORS_ALLOWED_ORIGINS = [f'https://{PUBLIC_TUNNEL_HOST}']
CORS_ALLOW_CREDENTIALS = True
CORS_ALLOW_HEADERS = (*default_headers, 'x-auth-token', 'ngrok-skip-browser-warning')
