"""Role-based access control decorators and DRF permissions."""

from __future__ import annotations

from collections.abc import Callable
from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.http import HttpRequest, HttpResponse
from rest_framework.permissions import BasePermission


def is_admin(user) -> bool:
    return bool(user and user.is_authenticated and (user.role == "ADMIN" or user.is_superuser))


def is_rider(user) -> bool:
    return bool(user and user.is_authenticated and user.role == "RIDER")


def admin_required(view_func: Callable[..., HttpResponse]):
    """Restrict a Django view to authenticated Admin users."""

    @wraps(view_func)
    def _wrapped(request: HttpRequest, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        if not is_admin(request.user):
            raise PermissionDenied("Administrator access is required for this section.")
        return view_func(request, *args, **kwargs)

    return _wrapped


def rider_required(view_func: Callable[..., HttpResponse]):
    """Restrict a Django view to authenticated Rider users."""

    @wraps(view_func)
    def _wrapped(request: HttpRequest, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        if not is_rider(request.user):
            raise PermissionDenied("Rider access is required for this screen.")
        return view_func(request, *args, **kwargs)

    return _wrapped


class IsAdminRole(BasePermission):
    message = "Administrator role required."

    def has_permission(self, request, view) -> bool:
        return is_admin(request.user)


class IsRiderRole(BasePermission):
    message = "Rider role required."

    def has_permission(self, request, view) -> bool:
        return is_rider(request.user)


class IsAdminOrRider(BasePermission):
    message = "Valid Road Ferry role required."

    def has_permission(self, request, view) -> bool:
        return is_admin(request.user) or is_rider(request.user)
