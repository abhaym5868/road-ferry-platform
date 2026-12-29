"""Health check and error view handlers."""

from __future__ import annotations

import logging

from django.db import connection
from django.http import JsonResponse
from django.shortcuts import render

logger = logging.getLogger("road_ferry.health")


def healthz(request):
    """Lightweight liveness probe (does not hit DB)."""
    return JsonResponse({"status": "ok", "service": "road-ferry-platform"})


def readyz(request):
    """Readiness probe verifying database connectivity."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except Exception:
        logger.exception("Readiness check failed: database unreachable")
        return JsonResponse(
            {"status": "error", "database": "unavailable"},
            status=503,
        )
    return JsonResponse({"status": "ready", "database": "ok"})


def custom_403(request, exception=None):
    return render(request, "errors/403.html", status=403)


def custom_404(request, exception=None):
    return render(request, "errors/404.html", status=404)


def custom_500(request):
    return render(request, "errors/500.html", status=500)
