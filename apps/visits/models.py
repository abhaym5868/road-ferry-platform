"""Field visit records and private selfie evidence models."""

from __future__ import annotations

import os
import uuid
from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from apps.clients.models import Client
from apps.core.models import TimeStampedModel
from apps.leads.models import Lead
from apps.tracking.models import RiderSession


def selfie_upload_path(instance: SelfieEvidence, filename: str) -> str:
    """Randomized non-guessable upload path inside private storage."""
    ext = os.path.splitext(filename)[1].lower()
    if ext not in {".jpg", ".jpeg", ".png", ".webp"}:
        ext = ".jpg"
    now = instance.captured_at or instance.created_at
    if now is not None:
        return f"selfies/{now:%Y/%m}/{uuid.uuid4().hex}{ext}"
    return f"selfies/uploads/{uuid.uuid4().hex}{ext}"


class Visit(TimeStampedModel):
    """Customer/lead field visit logged by a Rider with Admin approval workflow."""

    class Purpose(models.TextChoices):
        SALES = "SALES", "Marketing / New Organization"
        FOLLOW_UP = "FOLLOW_UP", "Organization Follow-up"
        PICKUP_CHECK = "PICKUP_CHECK", "Industry Site Visit"
        DELIVERY_CHECK = "DELIVERY_CHECK", "Field Work Check-in"
        COLLECTION = "COLLECTION", "Commercial Meeting"
        OTHER = "OTHER", "Other Field Work"

    class Status(models.TextChoices):
        PENDING_REVIEW = "PENDING_REVIEW", "Pending Review"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"

    rider = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="visits",
    )
    client = models.ForeignKey(
        Client,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="visits",
    )
    lead = models.ForeignKey(
        Lead,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="visits",
    )
    session = models.ForeignKey(
        RiderSession,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="visits",
    )
    purpose = models.CharField(max_length=24, choices=Purpose.choices, default=Purpose.SALES)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING_REVIEW,
        db_index=True,
    )
    location_label = models.CharField(max_length=200, blank=True)
    outcome_notes = models.TextField(blank=True)
    visited_at = models.DateTimeField(db_index=True)

    # Optional GPS evidence (captured only if rider shares location)
    latitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("-90.0")), MaxValueValidator(Decimal("90.0"))],
    )
    longitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("-180.0")), MaxValueValidator(Decimal("180.0"))],
    )
    accuracy_m = models.FloatField(null=True, blank=True, validators=[MinValueValidator(0.0)])
    location_captured_at = models.DateTimeField(null=True, blank=True)

    # Admin verification fields
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_visits",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_notes = models.TextField(blank=True)

    class Meta:
        db_table = "rf_visits"
        ordering = ["-visited_at"]
        indexes = [
            models.Index(fields=["rider", "visited_at"], name="idx_visit_rider_date"),
            models.Index(fields=["status", "visited_at"], name="idx_visit_status_date"),
        ]

    def __str__(self) -> str:
        return f"Visit #{self.pk} by {self.rider.full_name} ({self.get_status_display()})"

    @property
    def has_gps_evidence(self) -> bool:
        return self.latitude is not None and self.longitude is not None

    @property
    def has_selfie(self) -> bool:
        return hasattr(self, "selfie_evidence")


class SelfieEvidence(TimeStampedModel):
    """Private selfie image evidence stored in S3 (prod) or private local storage."""

    visit = models.OneToOneField(
        Visit,
        on_delete=models.CASCADE,
        related_name="selfie_evidence",
    )
    image = models.FileField(upload_to=selfie_upload_path, max_length=255)
    original_filename = models.CharField(max_length=255, blank=True)
    content_type = models.CharField(max_length=64)
    file_size_bytes = models.PositiveIntegerField()
    sha256_hash = models.CharField(max_length=64, db_index=True)
    captured_at = models.DateTimeField()
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="uploaded_selfies",
    )

    class Meta:
        db_table = "rf_selfie_evidence"
        ordering = ["-captured_at"]

    def __str__(self) -> str:
        return f"Selfie for Visit #{self.visit_id}"
