"""Settings for the Burger Dog Grill web application."""

import os
from pathlib import Path

import dj_database_url
from django.core.exceptions import ImproperlyConfigured


BASE_DIR = Path(__file__).resolve().parent.parent

configured_secret_key = os.environ.get("DJANGO_SECRET_KEY")
is_render = bool(os.environ.get("RENDER"))
DEBUG = os.environ.get("DJANGO_DEBUG", "False" if is_render else "True").lower() == "true"
database_url = os.environ.get("DATABASE_URL")

if not DEBUG and not configured_secret_key:
    raise ImproperlyConfigured("Define DJANGO_SECRET_KEY antes de desplegar con DEBUG desactivado.")
if not DEBUG and not database_url:
    raise ImproperlyConfigured("Define DATABASE_URL para usar PostgreSQL en producción.")

SECRET_KEY = configured_secret_key or "django-insecure-local-development-only-change-before-deploy"
ALLOWED_HOSTS = [
    host.strip()
    for host in os.environ.get("DJANGO_ALLOWED_HOSTS", "127.0.0.1,localhost").split(",")
    if host.strip()
]
render_hostname = os.environ.get("RENDER_EXTERNAL_HOSTNAME")
if render_hostname:
    ALLOWED_HOSTS.append(render_hostname)

CSRF_TRUSTED_ORIGINS = [
    origin.strip()
    for origin in os.environ.get("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",")
    if origin.strip()
]
if render_hostname:
    CSRF_TRUSTED_ORIGINS.append(f"https://{render_hostname}")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "accounts.apps.AccountsConfig",
    "menu.apps.MenuConfig",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "burgerdog.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "menu.context_processors.panel_access",
            ],
        },
    },
]

WSGI_APPLICATION = "burgerdog.wsgi.application"
ASGI_APPLICATION = "burgerdog.asgi.application"

if database_url:
    DATABASES = {
        "default": dj_database_url.parse(
            database_url,
            conn_max_age=600,
            conn_health_checks=True,
            ssl_require=not DEBUG,
        )
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }

AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
    {"NAME": "accounts.validators.LetterAndNumberValidator"},
]

LANGUAGE_CODE = "es-co"
TIME_ZONE = "America/Bogota"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

# Almacenamiento de imágenes.
# En local se usa la carpeta media/. En producción se usa Supabase Storage,
# porque el disco de Render es temporal y las imágenes subidas se perderían.
supabase_s3_endpoint = os.environ.get("SUPABASE_S3_ENDPOINT", "").strip().rstrip("/")
supabase_storage_bucket = os.environ.get("SUPABASE_STORAGE_BUCKET", "").strip()
supabase_storage_public_url = (
    os.environ.get("SUPABASE_STORAGE_PUBLIC_URL", "").strip().rstrip("/")
)
# Si no se indica la URL pública, se deduce del endpoint S3:
# https://<ref>.supabase.co/storage/v1/s3 -> https://<ref>.supabase.co/storage/v1/object/public/<bucket>
if not supabase_storage_public_url and supabase_s3_endpoint.endswith("/storage/v1/s3"):
    supabase_storage_public_url = (
        supabase_s3_endpoint[: -len("/s3")] + f"/object/public/{supabase_storage_bucket}"
    )
supabase_storage_configured = all(
    [
        supabase_s3_endpoint,
        os.environ.get("SUPABASE_S3_ACCESS_KEY"),
        os.environ.get("SUPABASE_S3_SECRET_KEY"),
        supabase_storage_bucket,
        supabase_storage_public_url,
    ]
)

if supabase_storage_configured:
    default_storage = {
        "BACKEND": "storages.backends.s3.S3Storage",
        "OPTIONS": {
            "access_key": os.environ["SUPABASE_S3_ACCESS_KEY"],
            "secret_key": os.environ["SUPABASE_S3_SECRET_KEY"],
            "bucket_name": supabase_storage_bucket,
            "endpoint_url": supabase_s3_endpoint,
            "region_name": os.environ.get("SUPABASE_S3_REGION", "us-east-1"),
            "custom_domain": supabase_storage_public_url.split("://", 1)[-1],
            "querystring_auth": False,
            "default_acl": None,
            "file_overwrite": False,
            "addressing_style": "path",
            "signature_version": "s3v4",
            "object_parameters": {"CacheControl": "max-age=86400"},
        },
    }
else:
    default_storage = {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    }

if DEBUG:
    staticfiles_storage = {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
    }
else:
    staticfiles_storage = {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
    }

STORAGES = {
    "default": default_storage,
    "staticfiles": staticfiles_storage,
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "accounts:dashboard"
LOGOUT_REDIRECT_URL = "accounts:login"

SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = True
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"

MAP_STYLE_URL = os.environ.get(
    "DJANGO_MAP_STYLE_URL", "https://tiles.openfreemap.org/styles/positron"
)
MAP_ATTRIBUTION = os.environ.get(
    "DJANGO_MAP_ATTRIBUTION",
    '<a href="https://openfreemap.org" target="_blank">OpenFreeMap</a> '
    '<a href="https://www.openmaptiles.org/" target="_blank">&copy; OpenMapTiles</a> '
    'Data from <a href="https://www.openstreetmap.org/copyright" target="_blank">OpenStreetMap</a>',
)

if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True

MERCADOPAGO_ACCESS_TOKEN = os.environ.get("MERCADOPAGO_ACCESS_TOKEN", "").strip()

DEMO_MODE = bool(os.environ.get("DEMO_CLIENT_PASSWORD", "").strip())

RESTAURANT_LATITUDE = 2.1943209
RESTAURANT_LONGITUDE = -75.6269762
OSRM_URL = os.environ.get("OSRM_URL", "https://router.project-osrm.org").rstrip("/")
