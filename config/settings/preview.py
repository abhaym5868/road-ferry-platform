"""HTTPS mobile UI preview settings with optional external database and S3.

Keeps config.settings.production strict while allowing a non-production HTTPS
preview with DEBUG=False, WhiteNoise static serving, fail-closed SMS, and
ephemeral SQLite + private local media by default.
"""

from __future__ import annotations

from pathlib import Path

from .base import *

DEBUG = False
SECRET_KEY = env_required("DJANGO_SECRET_KEY")

# Hosts and CSRF origins (automatically includes Render's assigned hostname)
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS")
_render_hostname = os.environ.get("RENDER_EXTERNAL_HOSTNAME", "").strip()
if _render_hostname and _render_hostname not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(_render_hostname)
for _local_host in ("localhost", "127.0.0.1"):
    if _local_host not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append(_local_host)
if not ALLOWED_HOSTS:
    raise ImproperlyConfigured("DJANGO_ALLOWED_HOSTS or RENDER_EXTERNAL_HOSTNAME must be set.")

CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS")
if _render_hostname:
    _render_origin = f"https://{_render_hostname}"
    if _render_origin not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(_render_origin)
    APP_BASE_URL = os.environ.get("APP_BASE_URL", _render_origin).rstrip("/")

# Enable WhiteNoise directly after SecurityMiddleware for static assets
MIDDLEWARE = [
    MIDDLEWARE[0],
    "whitenoise.middleware.WhiteNoiseMiddleware",
    *MIDDLEWARE[1:],
]

# Never silently create an empty SQLite database when an external engine is misspelled.
if DB_ENGINE == "django.db.backends.mysql":
    DATABASES["default"]["PASSWORD"] = env_required("DB_PASSWORD")
    DATABASES["default"].setdefault("OPTIONS", {}).setdefault("ssl", {"ssl_mode": "REQUIRED"})
elif DB_ENGINE == "django.db.backends.postgresql":
    configure_postgres(DATABASES["default"])
elif DB_ENGINE == "django.db.backends.sqlite3":
    _preview_db_path = Path(
        os.environ.get("PREVIEW_DB_PATH", str(BASE_DIR / "preview_data" / "db.sqlite3"))
    )
    _preview_db_path.parent.mkdir(parents=True, exist_ok=True)
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": str(_preview_db_path),
        }
    }

else:
    raise ImproperlyConfigured("Unsupported DB_ENGINE for preview.")

if STORAGE_BACKEND == "s3":
    env_required("AWS_STORAGE_BUCKET_NAME")
elif STORAGE_BACKEND == "local":
    PRIVATE_MEDIA_ROOT.mkdir(parents=True, exist_ok=True)
    STORAGES = {
        "default": {
            "BACKEND": "django.core.files.storage.FileSystemStorage",
            "OPTIONS": {
                "location": str(PRIVATE_MEDIA_ROOT),
                "base_url": "/private-media/",
            },
        },
        "staticfiles": {
            "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
        },
    }

else:
    raise ImproperlyConfigured("STORAGE_BACKEND must be local or s3.")

# HTTPS & cookie hardening (exempt health probes from HTTP->HTTPS redirect for platform checks)
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
USE_X_FORWARDED_HOST = True
SECURE_SSL_REDIRECT = env_bool("SECURE_SSL_REDIRECT", default=True)
SECURE_REDIRECT_EXEMPT = [r"^healthz/$", r"^readyz/$"]
SESSION_COOKIE_SECURE = env_bool("SESSION_COOKIE_SECURE", default=True)
CSRF_COOKIE_SECURE = env_bool("CSRF_COOKIE_SECURE", default=True)
SECURE_HSTS_SECONDS = env_int("SECURE_HSTS_SECONDS", 3600)
SECURE_HSTS_INCLUDE_SUBDOMAINS = False
SECURE_HSTS_PRELOAD = False
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"

# Preview-safe defaults: no SMTP required, SMS fails closed, OTP debug codes never shown
EMAIL_BACKEND = os.environ.get("EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend")
SMS_BACKEND = os.environ.get("SMS_BACKEND", "disabled")
OTP_DEBUG_SHOW_CODE = False
