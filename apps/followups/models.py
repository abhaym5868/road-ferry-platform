"""Follow-up scheduling and overdue reminder models."""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.clients.models import Client
from apps.core.models import TimeStampedModel
from apps.leads.models import Lead


class FollowUp(TimeStampedModel):
    """Scheduled follow-up linked to a lead and/or client."""

    class Channel(models.TextChoices):
        CALL = "CALL", "Phone Call"
        VISIT = "VISIT", "Field Visit"
        WHATSAPP = "WHATSAPP", "WhatsApp"
        EMAIL = "EMAIL", "Email"
        MEETING = "MEETING", "In-Person Meeting"

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        COMPLETED = "COMPLETED", "Completed"
        CANCELLED = "CANCELLED", "Cancelled"

    class Priority(models.TextChoices):
        LOW = "LOW", "Low"
        MEDIUM = "MEDIUM", "Medium"
        HIGH = "HIGH", "High"
        URGENT = "URGENT", "Urgent"

    title = models.CharField(max_length=180)
    lead = models.ForeignKey(
        Lead,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="followups",
    )
    client = models.ForeignKey(
        Client,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="followups",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_followups",
    )
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="assigned_followups",
    )
    channel = models.CharField(max_length=16, choices=Channel.choices, default=Channel.CALL)
    priority = models.CharField(
        max_length=16, choices=Priority.choices, default=Priority.MEDIUM, db_index=True
    )
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.PENDING, db_index=True
    )
    due_at = models.DateTimeField(db_index=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    reminder_sent_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        db_table = "rf_followups"
        ordering = ["due_at"]
        indexes = [
            models.Index(
                fields=["assigned_to", "status", "due_at"],
                name="idx_followup_assignee_due",
            ),
            models.Index(fields=["status", "due_at"], name="idx_followup_status_due"),
        ]

    def __str__(self) -> str:
        return f"{self.title} (due {self.due_at:%Y-%m-%d %H:%M})"

    @property
    def is_overdue(self) -> bool:
        return self.status == self.Status.PENDING and self.due_at < timezone.now()
