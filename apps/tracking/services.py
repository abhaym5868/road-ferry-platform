"""GPS session management, noise filtering, deduplication and Haversine distance services."""

from __future__ import annotations

import math
import uuid
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts.models import RiderProfile, User
from apps.audit.services import log_audit_event
from apps.core.rate_limit import get_client_ip

from .models import RiderLocation, RiderSession

EARTH_RADIUS_METERS = 6371000.0


class TrackingError(Exception):
    """Raised on invalid tracking session or GPS operations."""


def haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance between two WGS84 coordinates in meters."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = math.sin(d_phi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return EARTH_RADIUS_METERS * c


def get_active_session(rider: User) -> RiderSession | None:
    return (
        RiderSession.objects.filter(rider=rider, status=RiderSession.Status.ACTIVE)
        .order_by("-started_at")
        .first()
    )


def _sync_rider_online_flag(rider: User, is_online: bool) -> None:
    RiderProfile.objects.filter(user=rider).update(
        is_online=is_online,
        last_seen_at=timezone.now(),
    )


@transaction.atomic
def start_rider_session(*, rider: User, consent_granted: bool, request=None) -> RiderSession:
    if not consent_granted:
        raise TrackingError("Explicit GPS tracking consent is required to go online.")
    existing = (
        RiderSession.objects.select_for_update()
        .filter(rider=rider, status=RiderSession.Status.ACTIVE)
        .first()
    )
    if existing:
        _sync_rider_online_flag(rider, True)
        return existing

    now = timezone.now()
    ip_addr = None
    user_agent = ""
    if request is not None:
        raw_ip = get_client_ip(request)
        ip_addr = raw_ip if raw_ip != "unknown" else None
        user_agent = (request.META.get("HTTP_USER_AGENT") or "")[:255]

    session = RiderSession.objects.create(
        rider=rider,
        status=RiderSession.Status.ACTIVE,
        started_at=now,
        consent_granted=True,
        consent_timestamp=now,
        start_ip=ip_addr,
        user_agent=user_agent,
    )
    _sync_rider_online_flag(rider, True)
    log_audit_event(
        action="SESSION_STARTED",
        actor=rider,
        request=request,
        target_type="RiderSession",
        target_id=session.pk,
        description=f"Rider {rider.email} went online with explicit GPS consent.",
    )
    return session


@transaction.atomic
def stop_rider_session(
    *,
    rider: User,
    end_reason: str = RiderSession.EndReason.RIDER_OFFLINE,
    actor: User | None = None,
    session_id: int | None = None,
    request=None,
) -> RiderSession | None:
    qs = RiderSession.objects.select_for_update().filter(
        rider=rider, status=RiderSession.Status.ACTIVE
    )
    if session_id is not None:
        qs = qs.filter(pk=session_id)
    session = qs.first()
    if session is None:
        _sync_rider_online_flag(rider, False)
        return None

    now = timezone.now()
    session.status = (
        RiderSession.Status.FORCE_CLOSED
        if end_reason == RiderSession.EndReason.ADMIN_CLOSED
        else RiderSession.Status.COMPLETED
    )
    session.ended_at = now
    session.end_reason = end_reason
    session.save(update_fields=["status", "ended_at", "end_reason", "updated_at"])
    _sync_rider_online_flag(rider, False)

    log_audit_event(
        action="SESSION_STOPPED",
        actor=actor or rider,
        request=request,
        target_type="RiderSession",
        target_id=session.pk,
        description=f"Session #{session.pk} stopped ({end_reason}). Distance: {session.total_distance_km} km.",
        metadata={
            "end_reason": end_reason,
            "total_distance_km": str(session.total_distance_km),
            "accepted_points": session.accepted_points_count,
            "rejected_points": session.rejected_points_count,
        },
    )
    return session


@dataclass
class PingResult:
    stored: bool
    duplicate: bool
    accepted: bool
    filter_reason: str
    location: RiderLocation | None
    session: RiderSession


@transaction.atomic
def ingest_location_ping(
    *,
    rider: User,
    latitude: float,
    longitude: float,
    accuracy_m: float,
    recorded_at: datetime,
    client_ping_id: str | None = None,
    speed_mps: float | None = None,
    heading_deg: float | None = None,
    session_id: int | None = None,
) -> PingResult:
    """Validate, deduplicate, noise-filter, and store a GPS point strictly during an active session."""
    qs = RiderSession.objects.select_for_update().filter(
        rider=rider, status=RiderSession.Status.ACTIVE
    )
    if session_id is not None:
        qs = qs.filter(pk=session_id)
    session = qs.first()
    if session is None:
        raise TrackingError("No active online session. Location collection is disabled.")

    ping_id = (client_ping_id or "").strip()[:64] or uuid.uuid4().hex

    # Duplicate check (idempotency)
    existing = RiderLocation.objects.filter(session=session, client_ping_id=ping_id).first()
    if existing is not None:
        return PingResult(
            stored=False,
            duplicate=True,
            accepted=existing.is_accepted,
            filter_reason=RiderLocation.FilterReason.DUPLICATE,
            location=existing,
            session=session,
        )

    # Coordinate sanity check
    if not (-90.0 <= latitude <= 90.0 and -180.0 <= longitude <= 180.0):
        raise TrackingError("Coordinates out of valid WGS84 bounds.")
    if accuracy_m < 0:
        raise TrackingError("Accuracy must be non-negative.")

    now = timezone.now()
    max_accuracy = float(getattr(settings, "GPS_MAX_ACCURACY_METERS", 150))
    stale_seconds = float(getattr(settings, "GPS_STALE_THRESHOLD_SECONDS", 120))
    max_speed_kmh = float(getattr(settings, "GPS_MAX_SPEED_KMH", 160))
    min_dist_m = float(getattr(settings, "GPS_MIN_DISTANCE_METERS", 5))
    max_jump_km = float(getattr(settings, "GPS_MAX_DISTANCE_JUMP_KM", 10))

    # Safeguards against stale, low-accuracy, and noisy/teleporting pings
    is_accepted = True
    filter_reason = RiderLocation.FilterReason.NONE
    segment_distance_m = 0.0

    # Replays must belong to the current session and still pass ordering checks.
    age_seconds = (now - recorded_at).total_seconds()
    before_session = session_id is not None and recorded_at < session.started_at
    expired = age_seconds > stale_seconds and session_id is None
    if age_seconds < -5 or before_session or expired:
        is_accepted = False
        filter_reason = RiderLocation.FilterReason.STALE
    elif not 0 < accuracy_m <= max_accuracy:
        is_accepted = False
        filter_reason = RiderLocation.FilterReason.LOW_ACCURACY
    else:
        prev = (
            RiderLocation.objects.filter(session=session, is_accepted=True)
            .order_by("-recorded_at", "-id")
            .first()
        )
        if prev is not None:
            dt = (recorded_at - prev.recorded_at).total_seconds()
            dist_m = haversine_meters(
                float(prev.latitude), float(prev.longitude), latitude, longitude
            )
            # A stationary observation confirms continuity without adding mileage.
            heartbeat = (
                session.locations.filter(
                    filter_reason=RiderLocation.FilterReason.TINY_MOVE,
                    recorded_at__gt=prev.recorded_at,
                )
                .order_by("-recorded_at")
                .first()
            )
            if heartbeat:
                dt = (recorded_at - heartbeat.recorded_at).total_seconds()
            if dt <= 0:
                is_accepted = False
                filter_reason = RiderLocation.FilterReason.STALE
            elif dt <= 60 and dist_m < max(min_dist_m, min(accuracy_m, prev.accuracy_m) * 0.5):
                is_accepted = False
                filter_reason = RiderLocation.FilterReason.TINY_MOVE
            else:
                speed_kmh = dist_m * 3.6 / dt
                if speed_kmh > max_speed_kmh or (dt <= 60 and dist_m / 1000.0 > max_jump_km):
                    is_accepted = False
                    filter_reason = RiderLocation.FilterReason.SPEED_JUMP
                elif dt <= 60:
                    segment_distance_m = dist_m

    lat_dec = Decimal(f"{latitude:.6f}")
    lng_dec = Decimal(f"{longitude:.6f}")
    try:
        loc = RiderLocation.objects.create(
            session=session,
            rider=rider,
            client_ping_id=ping_id,
            latitude=lat_dec,
            longitude=lng_dec,
            accuracy_m=round(float(accuracy_m), 2),
            speed_mps=round(float(speed_mps), 2) if speed_mps is not None else None,
            heading_deg=round(float(heading_deg), 2) if heading_deg is not None else None,
            recorded_at=recorded_at,
            is_accepted=is_accepted,
            filter_reason=filter_reason,
            segment_distance_m=round(segment_distance_m, 2),
        )
    except IntegrityError:
        dup = RiderLocation.objects.filter(session=session, client_ping_id=ping_id).first()
        return PingResult(
            stored=False,
            duplicate=True,
            accepted=dup.is_accepted if dup else False,
            filter_reason=RiderLocation.FilterReason.DUPLICATE,
            location=dup,
            session=session,
        )

    if is_accepted:
        session.accepted_points_count += 1
        session.total_distance_km = (
            session.total_distance_km + Decimal(str(round(segment_distance_m / 1000.0, 4)))
        ).quantize(Decimal("0.001"))
        session.last_latitude = lat_dec
        session.last_longitude = lng_dec
        session.last_accuracy_m = round(float(accuracy_m), 2)
        session.last_recorded_at = recorded_at
    else:
        session.rejected_points_count += 1

    session.save(
        update_fields=[
            "accepted_points_count",
            "rejected_points_count",
            "total_distance_km",
            "last_latitude",
            "last_longitude",
            "last_accuracy_m",
            "last_recorded_at",
            "updated_at",
        ]
    )
    _sync_rider_online_flag(rider, True)
    if is_accepted or filter_reason == RiderLocation.FilterReason.TINY_MOVE:
        from .arrivals import record_arrivals

        record_arrivals(loc)

    return PingResult(
        stored=True,
        duplicate=False,
        accepted=is_accepted,
        filter_reason=filter_reason,
        location=loc,
        session=session,
    )
