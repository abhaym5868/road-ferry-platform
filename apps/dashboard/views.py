from datetime import timedelta

from django.contrib.auth.decorators import login_required
from django.db.models import Count, Sum
from django.shortcuts import render
from django.utils import timezone

from apps.accounts.models import User
from apps.audit.models import AuditEvent
from apps.clients.models import Client
from apps.core.permissions import admin_required
from apps.followups.models import FollowUp
from apps.leads.models import Lead, TransportJob
from apps.leads.services import scoped_leads_queryset
from apps.tracking.models import RiderSession
from apps.tracking.services import get_active_session
from apps.visits.models import Visit


@login_required
def home_view(request):
    if request.user.is_admin_role:
        return _admin_dashboard(request)
    return _rider_dashboard(request)


def _admin_dashboard(request):
    now = timezone.now()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    week_ago = now - timedelta(days=7)

    total_riders = User.objects.filter(role=User.Role.RIDER, is_active=True).count()
    online_riders = RiderSession.objects.filter(status=RiderSession.Status.ACTIVE).count()
    total_clients = Client.objects.filter(status=Client.Status.ACTIVE).count()
    open_leads = Lead.objects.exclude(status__in=[Lead.Status.WON, Lead.Status.LOST]).count()
    won_leads = Lead.objects.filter(status=Lead.Status.WON).count()
    active_jobs = TransportJob.objects.exclude(
        status__in=[TransportJob.Status.DELIVERED, TransportJob.Status.CANCELLED]
    ).count()
    pending_visits = Visit.objects.filter(status=Visit.Status.PENDING_REVIEW).count()
    overdue_followups = FollowUp.objects.filter(
        status=FollowUp.Status.PENDING, due_at__lt=now
    ).count()
    today_distance = (
        RiderSession.objects.filter(started_at__gte=today_start).aggregate(
            total=Sum("total_distance_km")
        )["total"]
        or 0
    )

    lead_breakdown = (
        Lead.objects.values("status").annotate(total=Count("id")).order_by("status")
    )
    active_sessions = (
        RiderSession.objects.select_related("rider", "rider__rider_profile")
        .filter(status=RiderSession.Status.ACTIVE)
        .order_by("-last_recorded_at")[:8]
    )
    recent_leads = Lead.objects.select_related("assigned_to", "created_by")[:6]
    recent_audit = AuditEvent.objects.select_related("actor")[:8]
    recent_visits = Visit.objects.select_related("rider", "client").filter(
        status=Visit.Status.PENDING_REVIEW
    )[:5]
    leads_7d = Lead.objects.filter(created_at__gte=week_ago).count()

    return render(
        request,
        "dashboard/admin_home.html",
        {
            "kpis": {
                "total_riders": total_riders,
                "online_riders": online_riders,
                "total_clients": total_clients,
                "open_leads": open_leads,
                "won_leads": won_leads,
                "active_jobs": active_jobs,
                "pending_visits": pending_visits,
                "overdue_followups": overdue_followups,
                "today_distance_km": today_distance,
                "leads_7d": leads_7d,
            },
            "lead_breakdown": lead_breakdown,
            "active_sessions": active_sessions,
            "recent_leads": recent_leads,
            "recent_audit": recent_audit,
            "recent_visits": recent_visits,
        },
    )


def _rider_dashboard(request):
    now = timezone.now()
    user = request.user
    active_session = get_active_session(user)
    my_leads = scoped_leads_queryset(user)
    my_followups = FollowUp.objects.filter(assigned_to=user, status=FollowUp.Status.PENDING)
    overdue_followups = my_followups.filter(due_at__lt=now).count()
    my_visits = Visit.objects.filter(rider=user)[:5]
    my_jobs = TransportJob.objects.filter(assigned_rider=user).exclude(
        status__in=[TransportJob.Status.DELIVERED, TransportJob.Status.CANCELLED]
    )[:5]
    return render(
        request,
        "dashboard/rider_home.html",
        {
            "active_session": active_session,
            "my_leads_count": my_leads.count(),
            "my_open_leads": my_leads.exclude(status__in=[Lead.Status.WON, Lead.Status.LOST])[:5],
            "pending_followups_count": my_followups.count(),
            "overdue_followups": overdue_followups,
            "upcoming_followups": my_followups.order_by("due_at")[:5],
            "my_visits": my_visits,
            "my_jobs": my_jobs,
        },
    )


@admin_required
def reports_view(request):
    now = timezone.now()
    thirty_days_ago = now - timedelta(days=30)
    leads_by_status = Lead.objects.values("status").annotate(total=Count("id")).order_by("status")
    leads_by_source = Lead.objects.values("source").annotate(total=Count("id")).order_by("-total")
    rider_stats = (
        User.objects.filter(role=User.Role.RIDER)
        .annotate(
            leads_created=Count("created_leads", distinct=True),
            visits_count=Count("visits", distinct=True),
            sessions_count=Count("tracking_sessions", distinct=True),
        )
        .select_related("rider_profile")
    )
    total_distance_30d = (
        RiderSession.objects.filter(started_at__gte=thirty_days_ago).aggregate(
            total=Sum("total_distance_km")
        )["total"]
        or 0
    )
    total_jobs = TransportJob.objects.count()
    delivered_jobs = TransportJob.objects.filter(status=TransportJob.Status.DELIVERED).count()
    return render(
        request,
        "dashboard/reports.html",
        {
            "leads_by_status": leads_by_status,
            "leads_by_source": leads_by_source,
            "rider_stats": rider_stats,
            "total_distance_30d": total_distance_30d,
            "total_jobs": total_jobs,
            "delivered_jobs": delivered_jobs,
        },
    )
