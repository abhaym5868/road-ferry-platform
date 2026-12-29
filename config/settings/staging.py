"""Staging settings (hardened, behind HTTPS/Nginx)."""

from .production import *

# Staging may override allowed hosts / debug flags via env while keeping security controls on.
SECURE_HSTS_SECONDS = env_int("SECURE_HSTS_SECONDS", 3600)
SECURE_HSTS_PRELOAD = False
