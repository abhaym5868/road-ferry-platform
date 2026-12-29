from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from apps.audit.services import log_audit_event

from .forms import FollowUpForm
from .models import FollowUp
from .services import scoped_followups_queryset


@login_required
def followup_list_view(request):
    qs = scoped_followups_queryset(request.user)
    view_mode = request.GET.get("filter", "pending")
    now = timezone.now()
    if view_mode == "overdue":
        qs = qs.filter(status=FollowUp.Status.PENDING, due_at__lt=now)
    elif view_mode == "completed":
        qs = qs.filter(status=FollowUp.Status.COMPLETED)
    elif view_mode == "pending":
        qs = qs.filter(status=FollowUp.Status.PENDING)
    page_obj = Paginator(qs, 25).get_page(request.GET.get("page"))
    return render(
        request,
        "followups/followup_list.html",
        {"page_obj": page_obj, "view_mode": view_mode, "now": now},
    )


@login_required
def followup_create_view(request):
    form = FollowUpForm(request.POST or None, user=request.user)
    if request.method == "POST" and form.is_valid():
        followup = form.save(commit=False)
        followup.created_by = request.user
        if not request.user.is_admin_role:
            followup.assigned_to = request.user
        followup.save()
        log_audit_event(
            action="FOLLOWUP_CREATED",
            actor=request.user,
            request=request,
            target_type="FollowUp",
            target_id=followup.pk,
            description=f"Scheduled follow-up '{followup.title}'.",
        )
        messages.success(request, "Follow-up scheduled.")
        return redirect("followups:list")
    return render(request, "followups/followup_form.html", {"form": form})


@login_required
def followup_complete_view(request, pk: int):
    followup = get_object_or_404(FollowUp, pk=pk)
    if not request.user.is_admin_role and followup.assigned_to_id != request.user.pk:
        raise PermissionDenied("You cannot update this follow-up.")
    if request.method == "POST":
        action = request.POST.get("action", "complete")
        if action == "cancel":
            followup.status = FollowUp.Status.CANCELLED
        else:
            followup.status = FollowUp.Status.COMPLETED
            followup.completed_at = timezone.now()
        followup.save(update_fields=["status", "completed_at", "updated_at"])
        log_audit_event(
            action=f"FOLLOWUP_{followup.status}",
            actor=request.user,
            request=request,
            target_type="FollowUp",
            target_id=followup.pk,
            description=f"Follow-up '{followup.title}' marked {followup.status}.",
        )
        messages.success(request, f"Follow-up marked {followup.get_status_display()}.")
    return redirect("followups:list")
