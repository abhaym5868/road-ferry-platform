"""Template context processor exposing safe operational indicators."""

from __future__ import annotations

from django.utils import timezone


def app_context(request):
    user = getattr(request, "user", None)
    context: dict = {
        "APP_NAME": "Road Ferry",
        "APP_TAGLINE": "Transportation Operations",
        "active_rider_session": None,
        "unread_notifications_count": 0,
        "overdue_followups_count": 0,
        "pending_visits_count": 0,
        "is_admin_user": False,
        "is_rider_user": False,
    }
    if not user or not user.is_authenticated:
        return context

    is_admin_user = user.role == "ADMIN" or user.is_superuser
    is_rider_user = user.role == "RIDER"
    context["is_admin_user"] = is_admin_user
    context["is_rider_user"] = is_rider_user

    from apps.audit.models import Notification
    from apps.followups.models import FollowUp

    context["unread_notifications_count"] = Notification.objects.filter(
        recipient=user, is_read=False
    ).count()

    now = timezone.now()
    if is_admin_user:
        from apps.visits.models import Visit

        context["overdue_followups_count"] = FollowUp.objects.filter(
            status=FollowUp.Status.PENDING, due_at__lt=now
        ).count()
        context["pending_visits_count"] = Visit.objects.filter(
            status=Visit.Status.PENDING_REVIEW
        ).count()
    elif is_rider_user:
        from apps.tracking.models import RiderSession

        context["active_rider_session"] = (
            RiderSession.objects.filter(rider=user, status=RiderSession.Status.ACTIVE)
            .only(
                "id", "started_at", "total_distance_km", "last_recorded_at", "accepted_points_count"
            )
            .first()
        )
        context["overdue_followups_count"] = FollowUp.objects.filter(
            assigned_to=user, status=FollowUp.Status.PENDING, due_at__lt=now
        ).count()

    return context
