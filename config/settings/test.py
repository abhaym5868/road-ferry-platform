"""Test settings — uses MySQL when DB_ENGINE is explicitly set to mysql (CI),
or fast isolated SQLite when running local unit tests without MySQL.
"""

import secrets
import tempfile
from pathlib import Path

from .base import *

DEBUG = False
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY") or secrets.token_urlsafe(50)
ALLOWED_HOSTS = ["testserver", "localhost", "127.0.0.1"]

# Use fast hasher for test performance only
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
SMS_BACKEND = "console"
OTP_DEBUG_SHOW_CODE = True

STORAGE_BACKEND = "local"
_TEST_MEDIA_DIR = Path(tempfile.mkdtemp(prefix="road_ferry_test_media_"))
PRIVATE_MEDIA_ROOT = _TEST_MEDIA_DIR
MEDIA_ROOT = _TEST_MEDIA_DIR
STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
        "OPTIONS": {"location": str(_TEST_MEDIA_DIR), "base_url": "/private-media/"},
    },
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
    },
}

if os.environ.get("DB_ENGINE", "") != "django.db.backends.mysql":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": ":memory:",
        }
    }
elif os.environ.get("USE_CI_MYSQL_DATABASE") == "1":
    # Only reuse the disposable schema from the loopback CI service.
    db = DATABASES["default"]
    if db["HOST"] != "127.0.0.1" or db["NAME"] != "road_ferry_test":
        raise RuntimeError("Expected the isolated CI MySQL database.")
    db["TEST"] = {"NAME": "road_ferry_test"}

# Disable global DRF throttling only where tests opt out; keep endpoint throttles testable
REST_FRAMEWORK = {
    **REST_FRAMEWORK,
    "DEFAULT_THROTTLE_RATES": {
        "user": "1000/minute",
        "anon": "1000/minute",
        "auth": "10/minute",
        "otp": "5/hour",
        "gps_ping": "120/minute",
        "planner": "40/minute",
    },
}

LOGGING["root"]["level"] = "WARNING"
LOGGING["loggers"]["road_ferry"]["level"] = "WARNING"
