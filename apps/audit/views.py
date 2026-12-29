from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import redirect, render
from django.utils import timezone

from apps.core.permissions import admin_required

from .models import AuditEvent, Notification


@admin_required
def audit_log_view(request):
    qs = AuditEvent.objects.select_related("actor")
    action_filter = (request.GET.get("action") or "").strip()
    query = (request.GET.get("q") or "").strip()
    if action_filter:
        qs = qs.filter(action=action_filter)
    if query:
        qs = qs.filter(description__icontains=query) | qs.filter(actor_email__icontains=query)
    actions = AuditEvent.objects.values_list("action", flat=True).distinct().order_by("action")
    page_obj = Paginator(qs, 40).get_page(request.GET.get("page"))
    return render(
        request,
        "audit/audit_log.html",
        {
            "page_obj": page_obj,
            "actions": actions,
            "action_filter": action_filter,
            "query": query,
        },
    )


@login_required
def notifications_view(request):
    if request.method == "POST":
        Notification.objects.filter(recipient=request.user, is_read=False).update(
            is_read=True, read_at=timezone.now()
        )
        return redirect("audit:notifications")
    notifications = Notification.objects.filter(recipient=request.user)[:60]
    return render(request, "audit/notifications.html", {"notifications": notifications})
