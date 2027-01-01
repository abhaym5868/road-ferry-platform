from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render

from apps.core.permissions import admin_required, rider_required

from .models import RiderSession
from .services import get_active_session, stop_rider_session


@rider_required
def rider_tracking_view(request):
    active_session = get_active_session(request.user)
    recent_sessions = RiderSession.objects.filter(rider=request.user).order_by("-started_at")[:15]
    return render(
        request,
        "tracking/rider_console.html",
        {"active_session": active_session, "recent_sessions": recent_sessions},
    )


@admin_required
def live_map_view(request):
    active_sessions = RiderSession.objects.select_related("rider", "rider__rider_profile").filter(
        status=RiderSession.Status.ACTIVE
    )
    return render(
        request,
        "tracking/live_map.html",
        {"active_sessions": active_sessions},
    )


@login_required
def session_list_view(request):
    qs = RiderSession.objects.select_related("rider", "rider__rider_profile")
    if not request.user.is_admin_role:
        qs = qs.filter(rider=request.user)
    from datetime import date

    day = request.GET.get("day", "")
    employee = request.GET.get("employee", "").strip()
    if employee:
        qs = qs.filter(rider__full_name__icontains=employee)
    if day:
        try:
            qs = qs.filter(started_at__date=date.fromisoformat(day))
        except ValueError:
            day = ""
    status_filter = request.GET.get("status", "")
    if status_filter in RiderSession.Status.values:
        qs = qs.filter(status=status_filter)
    page_obj = Paginator(qs, 25).get_page(request.GET.get("page"))
    return render(
        request,
        "tracking/session_list.html",
        {
            "day": day,
            "employee": employee,
            "page_obj": page_obj,
            "status_filter": status_filter,
            "status_choices": RiderSession.Status.choices,
        },
    )


@login_required
def session_playback_view(request, session_id: int):
    session = get_object_or_404(
        RiderSession.objects.select_related("rider", "rider__rider_profile"), pk=session_id
    )
    if not request.user.is_admin_role and session.rider_id != request.user.pk:
        raise PermissionDenied("You do not have permission to view this route history.")
    return render(request, "tracking/route_playback.html", {"session": session})


@admin_required
def force_stop_session_view(request, session_id: int):
    if request.method == "POST":
        session = get_object_or_404(RiderSession.objects.select_related("rider"), pk=session_id)
        stop_rider_session(
            rider=session.rider,
            session_id=session.pk,
            end_reason=RiderSession.EndReason.ADMIN_CLOSED,
            actor=request.user,
            request=request,
        )
        messages.success(request, f"Session #{session.pk} closed.")
    return redirect("tracking:live_map")


@login_required
def destinations(request):
    from django.http import JsonResponse

    from .arrivals import destination_feed

    return JsonResponse(
        {"stops": destination_feed(request.user)}, headers={"Cache-Control": "private, no-store"}
    )


@login_required
def planner_view(request):
    from django.conf import settings

    if not (request.user.is_admin_role or request.user.is_rider_role):
        raise PermissionDenied
    config = {
        "archive": settings.PMTILES_URL,
        "style": settings.MAP_STYLE_URL,
        "search": bool(settings.PHOTON_URL),
        "route": bool(settings.OSRM_URL),
    }
    return render(request, "tracking/plan.html", {"map_config": config})
