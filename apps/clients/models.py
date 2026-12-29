"""Client directory models for existing and prospective transportation customers."""

from __future__ import annotations

from django.conf import settings
from django.db import models

from apps.core.models import TimeStampedModel


class Client(TimeStampedModel):
    """Existing or prospective Road Ferry transportation client."""

    class ClientType(models.TextChoices):
        EXISTING = "EXISTING", "Existing Client"
        PROSPECTIVE = "PROSPECTIVE", "Prospective Client"

    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        INACTIVE = "INACTIVE", "Inactive"

    company_name = models.CharField(max_length=180, db_index=True)
    contact_person = models.CharField(max_length=150)
    phone = models.CharField(max_length=20, db_index=True)
    email = models.EmailField(blank=True)
    address = models.TextField(blank=True)
    city = models.CharField(max_length=100, blank=True, db_index=True)
    state = models.CharField(max_length=100, blank=True)
    postal_code = models.CharField(max_length=20, blank=True)
    gst_number = models.CharField(max_length=32, blank=True)
    client_type = models.CharField(
        max_length=20,
        choices=ClientType.choices,
        default=ClientType.PROSPECTIVE,
        db_index=True,
    )
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.ACTIVE,
        db_index=True,
    )
    assigned_rider = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_clients",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_clients",
    )
    notes = models.TextField(blank=True)

    class Meta:
        db_table = "rf_clients"
        ordering = ["company_name"]
        indexes = [
            models.Index(fields=["client_type", "status"], name="idx_client_type_status"),
            models.Index(fields=["assigned_rider", "status"], name="idx_client_rider_status"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["company_name", "phone"],
                name="uniq_client_company_phone",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.company_name} ({self.get_client_type_display()})"
