"""Helpers to record audit events and dispatch in-app notifications."""

from __future__ import annotations

from apps.core.rate_limit import get_client_ip

from .models import AuditEvent, Notification


def log_audit_event(
    *,
    action: str,
    actor=None,
    request=None,
    target_type: str = "",
    target_id: str | int = "",
    description: str = "",
    metadata: dict | None = None,
) -> AuditEvent:
    ip_address = None
    user_agent = ""
    if request is not None:
        raw_ip = get_client_ip(request)
        if raw_ip and raw_ip != "unknown":
            ip_address = raw_ip
        user_agent = (request.META.get("HTTP_USER_AGENT") or "")[:255]
        if actor is None and getattr(request, "user", None) and request.user.is_authenticated:
            actor = request.user

    actor_email = getattr(actor, "email", "") if actor is not None else ""
    return AuditEvent.objects.create(
        actor=actor if getattr(actor, "is_authenticated", False) else None,
        actor_email=actor_email,
        action=action,
        target_type=target_type,
        target_id=str(target_id) if target_id not in ("", None) else "",
        description=description,
        ip_address=ip_address,
        user_agent=user_agent,
        metadata=metadata or {},
    )


def notify_user(
    *,
    recipient,
    title: str,
    message: str = "",
    notification_type: str = Notification.Type.SYSTEM,
    link_url: str = "",
) -> Notification:
    return Notification.objects.create(
        recipient=recipient,
        notification_type=notification_type,
        title=title[:150],
        message=message,
        link_url=link_url[:255],
    )
