"""Audit trail and user notification models."""

from __future__ import annotations

from django.conf import settings
from django.db import models


class AuditEvent(models.Model):
    """Immutable-by-convention audit log of sensitive operations."""

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_events",
    )
    actor_email = models.CharField(max_length=254, blank=True)
    action = models.CharField(max_length=80, db_index=True)
    target_type = models.CharField(max_length=64, blank=True, db_index=True)
    target_id = models.CharField(max_length=64, blank=True)
    description = models.TextField(blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=255, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = "rf_audit_events"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["action", "created_at"], name="idx_audit_action_created"),
            models.Index(fields=["target_type", "target_id"], name="idx_audit_target"),
            models.Index(fields=["actor", "created_at"], name="idx_audit_actor_created"),
        ]

    def __str__(self) -> str:
        return (
            f"{self.action} by {self.actor_email or 'system'} at {self.created_at:%Y-%m-%d %H:%M}"
        )


class Notification(models.Model):
    """In-app operational notification for Admins and Riders."""

    class Type(models.TextChoices):
        LEAD_ASSIGNED = "LEAD_ASSIGNED", "Lead Assigned"
        LEAD_STATUS = "LEAD_STATUS", "Lead Status Updated"
        FOLLOWUP_DUE = "FOLLOWUP_DUE", "Follow-up Due"
        VISIT_REVIEW = "VISIT_REVIEW", "Visit Evidence Review"
        JOB_CREATED = "JOB_CREATED", "Transport Job Created"
        SYSTEM = "SYSTEM", "System Notice"

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    notification_type = models.CharField(max_length=24, choices=Type.choices, default=Type.SYSTEM)
    title = models.CharField(max_length=150)
    message = models.TextField(blank=True)
    link_url = models.CharField(max_length=255, blank=True)
    is_read = models.BooleanField(default=False, db_index=True)
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = "rf_notifications"
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["recipient", "is_read", "created_at"],
                name="idx_notif_recipient_read",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.title} -> {self.recipient.email}"
