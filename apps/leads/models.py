"""Leads, transport enquiries, notes, and transport job models."""

from __future__ import annotations

import uuid
from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone

from apps.clients.models import Client
from apps.core.models import TimeStampedModel


def generate_lead_code() -> str:
    return f"RF-L-{timezone.now():%Y%m%d}-{uuid.uuid4().hex[:6].upper()}"


def generate_job_code() -> str:
    return f"RF-J-{timezone.now():%Y%m%d}-{uuid.uuid4().hex[:6].upper()}"


class Lead(TimeStampedModel):
    """Organization field-work assignment created by an Admin or Employee."""

    class Status(models.TextChoices):
        NEW = "NEW", "Assigned"
        CONTACTED = "CONTACTED", "In Progress"
        QUALIFIED = "QUALIFIED", "Field Work Confirmed"
        QUOTED = "QUOTED", "Follow-up Required"
        WON = "WON", "Completed"
        LOST = "LOST", "Cancelled"

    class Priority(models.TextChoices):
        LOW = "LOW", "Low"
        MEDIUM = "MEDIUM", "Medium"
        HIGH = "HIGH", "High"
        URGENT = "URGENT", "Urgent"

    class Source(models.TextChoices):
        FIELD_VISIT = "FIELD_VISIT", "Field Visit"
        PHONE = "PHONE", "Phone Call"
        REFERRAL = "REFERRAL", "Referral"
        WEBSITE = "WEBSITE", "Website"
        WHATSAPP = "WHATSAPP", "WhatsApp"
        EMAIL = "EMAIL", "Email"
        OTHER = "OTHER", "Other"

    lead_code = models.CharField(
        max_length=32, unique=True, default=generate_lead_code, editable=False
    )
    title = models.CharField(max_length=180)
    client = models.ForeignKey(
        Client,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="leads",
    )
    contact_name = models.CharField(max_length=150, blank=True)
    contact_phone = models.CharField(max_length=20, blank=True, db_index=True)
    contact_email = models.EmailField(blank=True)
    source = models.CharField(max_length=20, choices=Source.choices, default=Source.FIELD_VISIT)
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.NEW, db_index=True
    )
    priority = models.CharField(
        max_length=16, choices=Priority.choices, default=Priority.MEDIUM, db_index=True
    )
    estimated_value = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_leads",
    )
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_leads",
    )
    destination_lat = models.DecimalField(
        "Destination latitude", max_digits=9, decimal_places=6, blank=True, null=True
    )
    destination_lng = models.DecimalField(
        "Destination longitude", max_digits=9, decimal_places=6, blank=True, null=True
    )
    arrived_at = models.DateTimeField(null=True, editable=False)
    scheduled_for = models.DateField(null=True, blank=True, db_index=True)
    notes = models.TextField(blank=True)
    lost_reason = models.TextField(blank=True)
    won_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "rf_leads"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["status", "priority"], name="idx_lead_status_priority"),
            models.Index(fields=["assigned_to", "status"], name="idx_lead_assignee_status"),
            models.Index(fields=["created_by", "created_at"], name="idx_lead_creator_created"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(estimated_value__isnull=True) | Q(estimated_value__gte=0),
                name="chk_lead_est_val_non_neg",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.lead_code} — {self.title}"

    @property
    def is_converted(self) -> bool:
        return hasattr(self, "transport_job")


class LeadNote(models.Model):
    """Chronological notes appended to a lead."""

    lead = models.ForeignKey(Lead, on_delete=models.CASCADE, related_name="activity_notes")
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="lead_notes",
    )
    content = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = "rf_lead_notes"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Note on {self.lead.lead_code} by {self.author.email}"


class TransportEnquiry(TimeStampedModel):
    """Structured freight/transport enquiry details linked 1:1 with a Lead."""

    class LoadUnit(models.TextChoices):
        KG = "KG", "Kilograms (kg)"
        TON = "TON", "Metric Tons"
        BOX = "BOX", "Boxes"
        PALLET = "PALLET", "Pallets"
        UNITS = "UNITS", "Units"
        TRIP = "TRIP", "Full Truck Load / Trip"

    class RecurringFrequency(models.TextChoices):
        NONE = "NONE", "One-Time"
        DAILY = "DAILY", "Daily"
        WEEKLY = "WEEKLY", "Weekly"
        BIWEEKLY = "BIWEEKLY", "Bi-Weekly"
        MONTHLY = "MONTHLY", "Monthly"

    lead = models.OneToOneField(
        Lead,
        on_delete=models.CASCADE,
        related_name="enquiry",
    )
    pickup_location = models.CharField(max_length=255)
    pickup_city = models.CharField(max_length=100, blank=True, db_index=True)
    destination_location = models.CharField(max_length=255)
    destination_city = models.CharField(max_length=100, blank=True, db_index=True)
    goods_type = models.CharField(max_length=150)
    vehicle_type = models.CharField(max_length=100)
    load_quantity = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    load_unit = models.CharField(max_length=16, choices=LoadUnit.choices, default=LoadUnit.TON)
    requested_date = models.DateField(db_index=True)
    is_recurring = models.BooleanField(default=False)
    recurring_frequency = models.CharField(
        max_length=16,
        choices=RecurringFrequency.choices,
        default=RecurringFrequency.NONE,
    )
    recurring_details = models.CharField(max_length=255, blank=True)
    special_instructions = models.TextField(blank=True)

    class Meta:
        db_table = "rf_transport_enquiries"
        constraints = [
            models.CheckConstraint(
                condition=Q(load_quantity__gt=0),
                name="chk_enquiry_load_qty_pos",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.pickup_location} -> {self.destination_location} ({self.goods_type})"


class TransportJob(TimeStampedModel):
    """Confirmed transportation job created when a Won Lead is converted."""

    class Status(models.TextChoices):
        SCHEDULED = "SCHEDULED", "Scheduled"
        DISPATCHED = "DISPATCHED", "Dispatched"
        IN_TRANSIT = "IN_TRANSIT", "In Transit"
        DELIVERED = "DELIVERED", "Delivered"
        CANCELLED = "CANCELLED", "Cancelled"

    job_code = models.CharField(
        max_length=32, unique=True, default=generate_job_code, editable=False
    )
    lead = models.OneToOneField(
        Lead,
        on_delete=models.PROTECT,
        related_name="transport_job",
    )
    client = models.ForeignKey(
        Client,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="transport_jobs",
    )
    assigned_rider = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_jobs",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_jobs",
    )
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.SCHEDULED, db_index=True
    )
    pickup_location = models.CharField(max_length=255)
    destination_location = models.CharField(max_length=255)
    goods_type = models.CharField(max_length=150)
    vehicle_type = models.CharField(max_length=100)
    load_quantity = models.DecimalField(max_digits=10, decimal_places=2)
    load_unit = models.CharField(max_length=16, default=TransportEnquiry.LoadUnit.TON)
    scheduled_date = models.DateField(db_index=True)
    is_recurring = models.BooleanField(default=False)
    recurring_frequency = models.CharField(
        max_length=16, default=TransportEnquiry.RecurringFrequency.NONE
    )
    special_instructions = models.TextField(blank=True)
    agreed_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "rf_transport_jobs"
        ordering = ["-scheduled_date", "-created_at"]
        indexes = [
            models.Index(fields=["status", "scheduled_date"], name="idx_job_status_date"),
            models.Index(fields=["assigned_rider", "status"], name="idx_job_rider_status"),
        ]

    def __str__(self) -> str:
        return f"{self.job_code} ({self.get_status_display()})"
