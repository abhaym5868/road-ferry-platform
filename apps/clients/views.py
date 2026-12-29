from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render

from apps.audit.services import log_audit_event

from .forms import ClientForm
from .models import Client


def _scoped_clients(user):
    qs = Client.objects.select_related("assigned_rider", "created_by")
    if user.is_admin_role:
        return qs
    return qs.filter(Q(assigned_rider=user) | Q(created_by=user))


@login_required
def client_list_view(request):
    qs = _scoped_clients(request.user)
    query = (request.GET.get("q") or "").strip()
    client_type = request.GET.get("type", "")
    if query:
        qs = qs.filter(
            Q(company_name__icontains=query)
            | Q(contact_person__icontains=query)
            | Q(phone__icontains=query)
            | Q(city__icontains=query)
        )
    if client_type in Client.ClientType.values:
        qs = qs.filter(client_type=client_type)

    page_obj = Paginator(qs, 25).get_page(request.GET.get("page"))
    return render(
        request,
        "clients/client_list.html",
        {"page_obj": page_obj, "query": query, "client_type": client_type},
    )


@login_required
def client_create_view(request):
    form = ClientForm(request.POST or None, user=request.user)
    if request.method == "POST" and form.is_valid():
        client = form.save(commit=False)
        client.created_by = request.user
        if not request.user.is_admin_role:
            client.assigned_rider = request.user
        client.save()
        log_audit_event(
            action="CLIENT_CREATED",
            actor=request.user,
            request=request,
            target_type="Client",
            target_id=client.pk,
            description=f"Created client '{client.company_name}'.",
        )
        messages.success(request, f"Client '{client.company_name}' created.")
        return redirect("clients:detail", pk=client.pk)
    return render(request, "clients/client_form.html", {"form": form, "is_edit": False})


@login_required
def client_detail_view(request, pk: int):
    client = get_object_or_404(_scoped_clients(request.user), pk=pk)
    leads = client.leads.select_related("assigned_to")[:20]
    visits = client.visits.select_related("rider")[:15]
    followups = client.followups.select_related("assigned_to")[:15]
    jobs = client.transport_jobs.select_related("assigned_rider")[:15]
    return render(
        request,
        "clients/client_detail.html",
        {
            "client": client,
            "leads": leads,
            "visits": visits,
            "followups": followups,
            "jobs": jobs,
        },
    )


@login_required
def client_edit_view(request, pk: int):
    client = get_object_or_404(Client, pk=pk)
    if not request.user.is_admin_role and client.assigned_rider_id != request.user.pk and client.created_by_id != request.user.pk:
        raise PermissionDenied("You do not have permission to edit this client.")
    form = ClientForm(request.POST or None, instance=client, user=request.user)
    if request.method == "POST" and form.is_valid():
        client = form.save()
        log_audit_event(
            action="CLIENT_UPDATED",
            actor=request.user,
            request=request,
            target_type="Client",
            target_id=client.pk,
            description=f"Updated client '{client.company_name}'.",
        )
        messages.success(request, "Client details updated.")
        return redirect("clients:detail", pk=client.pk)
    return render(request, "clients/client_form.html", {"form": form, "is_edit": True, "client": client})
