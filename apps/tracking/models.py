"""Normalized rider online sessions and GPS breadcrumb models (no JSON GPS blobs)."""

from __future__ import annotations

from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q

from apps.core.models import TimeStampedModel


class RiderSession(TimeStampedModel):
    """Explicit online tracking session owned by a Rider."""

    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active (Online)"
        COMPLETED = "COMPLETED", "Completed"
        FORCE_CLOSED = "FORCE_CLOSED", "Closed by Admin"

    class EndReason(models.TextChoices):
        RIDER_OFFLINE = "RIDER_OFFLINE", "Rider went offline"
        LOGOUT = "LOGOUT", "User logged out"
        ADMIN_CLOSED = "ADMIN_CLOSED", "Closed by administrator"
        TIMEOUT = "TIMEOUT", "Session timed out"

    rider = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="tracking_sessions",
    )
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.ACTIVE, db_index=True
    )
    started_at = models.DateTimeField(db_index=True)
    ended_at = models.DateTimeField(null=True, blank=True, db_index=True)
    end_reason = models.CharField(max_length=24, choices=EndReason.choices, blank=True)
    consent_granted = models.BooleanField(default=False)
    consent_timestamp = models.DateTimeField(null=True, blank=True)
    total_distance_km = models.DecimalField(
        max_digits=10, decimal_places=3, default=Decimal("0.000")
    )
    accepted_points_count = models.PositiveIntegerField(default=0)
    rejected_points_count = models.PositiveIntegerField(default=0)
    last_latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    last_longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    last_accuracy_m = models.FloatField(null=True, blank=True)
    last_recorded_at = models.DateTimeField(null=True, blank=True)
    start_ip = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=255, blank=True)

    class Meta:
        db_table = "rf_rider_sessions"
        ordering = ["-started_at"]
        indexes = [
            models.Index(fields=["rider", "status"], name="idx_session_rider_status"),
            models.Index(fields=["status", "last_recorded_at"], name="idx_session_status_last"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(total_distance_km__gte=0),
                name="chk_session_dist_non_neg",
            ),
        ]

    def __str__(self) -> str:
        return f"Session #{self.pk} - {self.rider.full_name} ({self.get_status_display()})"

    @property
    def duration_seconds(self) -> int:
        from django.utils import timezone

        end = self.ended_at or timezone.now()
        return max(0, int((end - self.started_at).total_seconds()))


class RiderLocation(models.Model):
    """Structured GPS point linked strictly to an active RiderSession."""

    class FilterReason(models.TextChoices):
        NONE = "", "Accepted"
        INVALID_COORD = "INVALID_COORD", "Invalid Coordinates"
        LOW_ACCURACY = "LOW_ACCURACY", "Low GPS Accuracy"
        STALE = "STALE", "Stale Timestamp"
        DUPLICATE = "DUPLICATE", "Duplicate Ping"
        SPEED_JUMP = "SPEED_JUMP", "Unrealistic Speed Jump"
        TINY_MOVE = "TINY_MOVE", "Below Noise Threshold"

    session = models.ForeignKey(
        RiderSession,
        on_delete=models.CASCADE,
        related_name="locations",
    )
    rider = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="locations",
    )
    client_ping_id = models.CharField(
        max_length=64,
        help_text="Client-generated idempotency key to prevent duplicate pings.",
    )
    latitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        validators=[MinValueValidator(Decimal("-90.0")), MaxValueValidator(Decimal("90.0"))],
    )
    longitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        validators=[MinValueValidator(Decimal("-180.0")), MaxValueValidator(Decimal("180.0"))],
    )
    accuracy_m = models.FloatField(validators=[MinValueValidator(0.0)])
    speed_mps = models.FloatField(null=True, blank=True, validators=[MinValueValidator(0.0)])
    heading_deg = models.FloatField(
        null=True,
        blank=True,
        validators=[MinValueValidator(0.0), MaxValueValidator(360.0)],
    )
    recorded_at = models.DateTimeField(db_index=True)
    received_at = models.DateTimeField(auto_now_add=True)
    is_accepted = models.BooleanField(default=True, db_index=True)
    filter_reason = models.CharField(
        max_length=24, choices=FilterReason.choices, default=FilterReason.NONE
    )
    segment_distance_m = models.FloatField(default=0.0)

    class Meta:
        db_table = "rf_rider_locations"
        ordering = ["recorded_at", "id"]
        indexes = [
            models.Index(fields=["session", "recorded_at"], name="idx_loc_session_recorded"),
            models.Index(fields=["rider", "recorded_at"], name="idx_loc_rider_recorded"),
            models.Index(
                fields=["session", "is_accepted", "recorded_at"], name="idx_loc_sess_acc_rec"
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["session", "client_ping_id"],
                name="uniq_location_session_ping",
            ),
            models.CheckConstraint(
                condition=Q(latitude__gte=-90) & Q(latitude__lte=90),
                name="chk_loc_lat_range",
            ),
            models.CheckConstraint(
                condition=Q(longitude__gte=-180) & Q(longitude__lte=180),
                name="chk_loc_lng_range",
            ),
            models.CheckConstraint(
                condition=Q(accuracy_m__gte=0),
                name="chk_loc_accuracy_non_neg",
            ),
        ]

    def __str__(self) -> str:
        return (
            f"Loc({self.rider_id}, {self.latitude}, {self.longitude} @ {self.recorded_at:%H:%M:%S})"
        )
