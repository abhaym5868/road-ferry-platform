"""Production settings for Road Ferry Platform (AWS EC2 + RDS PostgreSQL or MySQL + S3)."""

from .base import *

DEBUG = False
SECRET_KEY = env_required("DJANGO_SECRET_KEY")

ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS")
if not ALLOWED_HOSTS:
    raise ImproperlyConfigured("DJANGO_ALLOWED_HOSTS must be configured in production.")

CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS")

# Enable WhiteNoise middleware directly after SecurityMiddleware for static assets
MIDDLEWARE = [
    MIDDLEWARE[0],
    "whitenoise.middleware.WhiteNoiseMiddleware",
    *MIDDLEWARE[1:],
]

# Require encrypted database connections in production.
DB_PASSWORD = env_required("DB_PASSWORD")
DATABASES["default"]["PASSWORD"] = DB_PASSWORD
if DATABASES["default"]["ENGINE"] == "django.db.backends.mysql":
    DATABASES["default"].setdefault("OPTIONS", {}).setdefault("ssl", {"ssl_mode": "REQUIRED"})
elif DB_ENGINE == "django.db.backends.postgresql":
    configure_postgres(DATABASES["default"])
else:
    raise ImproperlyConfigured("Production requires MySQL or PostgreSQL.")

# Security hardening (Nginx terminates TLS and passes X-Forwarded-Proto)
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
USE_X_FORWARDED_HOST = False
SECURE_SSL_REDIRECT = env_bool("SECURE_SSL_REDIRECT", default=True)
SESSION_COOKIE_SECURE = env_bool("SESSION_COOKIE_SECURE", default=True)
CSRF_COOKIE_SECURE = env_bool("CSRF_COOKIE_SECURE", default=True)
SECURE_HSTS_SECONDS = env_int("SECURE_HSTS_SECONDS", 31536000)
SECURE_HSTS_INCLUDE_SUBDOMAINS = env_bool("SECURE_HSTS_INCLUDE_SUBDOMAINS", default=True)
SECURE_HSTS_PRELOAD = env_bool("SECURE_HSTS_PRELOAD", default=True)
SECURE_BROWSER_XSS_FILTER = True
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"

# Never show OTP debug codes in staging/production
OTP_DEBUG_SHOW_CODE = False

# Require private S3 storage in production unless explicitly overridden
if STORAGE_BACKEND != "s3":
    raise ImproperlyConfigured("STORAGE_BACKEND must be 's3' in production environments.")
if not os.environ.get("AWS_STORAGE_BUCKET_NAME"):
    raise ImproperlyConfigured("AWS_STORAGE_BUCKET_NAME must be set when STORAGE_BACKEND=s3.")
