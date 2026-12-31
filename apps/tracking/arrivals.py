"""Lead arrival events are independent of sales status and only use live sessions."""

from django.conf import settings
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.audit.services import log_audit_event, notify_user
from apps.leads.models import Lead

from .models import RiderSession
from .services import haversine_meters

RADIUS_M = 100
MAX_ACCURACY_M = 50


def open_stops():
    return Lead.objects.filter(
        destination_lat__isnull=False,
        destination_lng__isnull=False,
        assigned_to__is_active=True,
    ).exclude(status__in=[Lead.Status.WON, Lead.Status.LOST])


def record_arrivals(location):
    """Called in the ping transaction. A conditional write prevents duplicate alerts."""
    rider = location.rider
    when = location.recorded_at
    if not 0 < location.accuracy_m <= MAX_ACCURACY_M or when < location.session.started_at:
        return
    if not -5 <= (timezone.now() - when).total_seconds() <= 60:
        return
    candidates = open_stops().filter(
        Q(scheduled_for=None) | Q(scheduled_for__lte=timezone.localdate(when)),
        assigned_to=rider,
        arrived_at=None,
        updated_at__lte=when,
    )
    for lead in candidates:
        distance = haversine_meters(
            float(location.latitude),
            float(location.longitude),
            float(lead.destination_lat),
            float(lead.destination_lng),
        )
        if distance > RADIUS_M:
            continue
        if not candidates.filter(pk=lead.pk, updated_at=lead.updated_at).update(arrived_at=when):
            continue
        log_audit_event(
            action="LEAD_ARRIVED",
            actor=rider,
            target_type="Lead",
            target_id=lead.pk,
            metadata={
                "location_id": location.pk,
                "distance_m": round(distance),
                "accuracy_m": location.accuracy_m,
            },
        )
        recipients = User.objects.filter(
            Q(pk=rider.pk) | Q(role=User.Role.ADMIN) | Q(is_superuser=True), is_active=True
        )
        for recipient in recipients:
            who = "You" if recipient.pk == rider.pk else rider.full_name
            notify_user(
                recipient=recipient,
                title=f"Destination reached · {lead.lead_code}",
                message=f"{who} reached {lead.title} at {timezone.localtime(when):%H:%M}.",
                link_url=reverse("leads:detail", args=[lead.pk]),
            )


def destination_feed(user):
    stops = open_stops().select_related("assigned_to")
    if not user.is_admin_role:
        stops = stops.filter(assigned_to=user)
    sessions = RiderSession.objects.filter(status=RiderSession.Status.ACTIVE)
    if not user.is_admin_role:
        sessions = sessions.filter(rider=user)
    active = {s.rider_id: s for s in sessions}
    now = timezone.now()
    rows = []
    for lead in stops.order_by("arrived_at", "scheduled_for", "pk"):
        s = active.get(lead.assigned_to_id)
        lat, lng = float(lead.destination_lat), float(lead.destination_lng)
        state = "Offline"
        distance = None
        if s:
            state = "Waiting for GPS"
            if s.last_recorded_at and s.last_latitude is not None and s.last_longitude is not None:
                if (
                    now - s.last_recorded_at
                ).total_seconds() > settings.GPS_STALE_THRESHOLD_SECONDS:
                    state = "GPS delayed"
                elif not 0 < (s.last_accuracy_m or 0) <= MAX_ACCURACY_M:
                    state = "Low GPS accuracy"
                else:
                    distance = round(
                        haversine_meters(float(s.last_latitude), float(s.last_longitude), lat, lng)
                    )
                    state = "Awaiting arrival"
        if lead.arrived_at:
            state = timezone.localtime(lead.arrived_at).strftime("Reached · %d %b %H:%M")
        elif lead.scheduled_for and lead.scheduled_for > timezone.localdate():
            state = lead.scheduled_for.strftime("Scheduled · %d %b")
        rows.append(
            {
                "id": lead.pk,
                "title": lead.title,
                "lat": lat,
                "lng": lng,
                "employee": lead.assigned_to.full_name,
                "rider": lead.assigned_to_id,
                "status": state,
                "distance": distance,
                "reached": bool(lead.arrived_at),
                "url": reverse("leads:detail", args=[lead.pk]),
            }
        )
    return rows
