from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from apps.audit.models import Notification
from apps.audit.services import log_audit_event, notify_user
from apps.core.permissions import admin_required

from .forms import ConvertJobForm, LeadForm, LeadNoteForm, TransportEnquiryForm, TransportJobStatusForm
from .models import Lead, TransportJob
from .services import LeadError, can_edit_lead, convert_lead_to_job, scoped_leads_queryset


@login_required
def lead_list_view(request):
    qs = scoped_leads_queryset(request.user)
    query = (request.GET.get("q") or "").strip()
    status_filter = request.GET.get("status", "")
    priority_filter = request.GET.get("priority", "")

    if query:
        qs = qs.filter(
            Q(lead_code__icontains=query)
            | Q(title__icontains=query)
            | Q(contact_name__icontains=query)
            | Q(contact_phone__icontains=query)
        )
    if status_filter in Lead.Status.values:
        qs = qs.filter(status=status_filter)
    if priority_filter in Lead.Priority.values:
        qs = qs.filter(priority=priority_filter)

    page_obj = Paginator(qs, 25).get_page(request.GET.get("page"))
    return render(
        request,
        "leads/lead_list.html",
        {
            "page_obj": page_obj,
            "query": query,
            "status_filter": status_filter,
            "priority_filter": priority_filter,
            "status_choices": Lead.Status.choices,
            "priority_choices": Lead.Priority.choices,
        },
    )


@login_required
def lead_create_view(request):
    lead_form = LeadForm(request.POST or None, user=request.user, prefix="lead")
    enquiry_form = TransportEnquiryForm(request.POST or None, prefix="enq")
    if request.method == "POST" and lead_form.is_valid():
        include_enquiry = any(
            (request.POST.get(f"enq-{field}") or "").strip()
            for field in ("pickup_location", "destination_location", "goods_type")
        )
        if include_enquiry and not enquiry_form.is_valid():
            messages.error(request, "Please fix the errors in the transport enquiry details.")
        else:
            with transaction.atomic():
                lead = lead_form.save(commit=False)
                lead.created_by = request.user
                if not request.user.is_admin_role:
                    lead.assigned_to = request.user
                if lead.status == Lead.Status.WON and lead.won_at is None:
                    lead.won_at = timezone.now()
                lead.save()
                if include_enquiry:
                    enquiry = enquiry_form.save(commit=False)
                    enquiry.lead = lead
                    enquiry.save()
                log_audit_event(
                    action="LEAD_CREATED",
                    actor=request.user,
                    request=request,
                    target_type="Lead",
                    target_id=lead.pk,
                    description=f"Created lead {lead.lead_code}: {lead.title}",
                )
                if lead.assigned_to and lead.assigned_to_id != request.user.pk:
                    notify_user(
                        recipient=lead.assigned_to,
                        title=f"Lead Assigned: {lead.lead_code}",
                        message=lead.title,
                        notification_type=Notification.Type.LEAD_ASSIGNED,
                        link_url=f"/leads/{lead.pk}/",
                    )
            messages.success(request, f"Lead {lead.lead_code} created.")
            return redirect("leads:detail", pk=lead.pk)

    return render(
        request,
        "leads/lead_form.html",
        {"lead_form": lead_form, "enquiry_form": enquiry_form, "is_edit": False},
    )


@login_required
def lead_detail_view(request, pk: int):
    lead = get_object_or_404(scoped_leads_queryset(request.user), pk=pk)
    note_form = LeadNoteForm(request.POST or None)
    if request.method == "POST" and note_form.is_valid():
        note = note_form.save(commit=False)
        note.lead = lead
        note.author = request.user
        note.save()
        log_audit_event(
            action="LEAD_NOTE_ADDED",
            actor=request.user,
            request=request,
            target_type="Lead",
            target_id=lead.pk,
            description=f"Added note on lead {lead.lead_code}.",
        )
        messages.success(request, "Activity note added.")
        return redirect("leads:detail", pk=lead.pk)

    enquiry = getattr(lead, "enquiry", None)
    job = getattr(lead, "transport_job", None)
    notes = lead.activity_notes.select_related("author")
    followups = lead.followups.select_related("assigned_to")
    visits = lead.visits.select_related("rider")
    convert_form = None
    if request.user.is_admin_role and lead.status == Lead.Status.WON and job is None and enquiry:
        convert_form = ConvertJobForm(
            initial={
                "scheduled_date": enquiry.requested_date,
                "agreed_amount": lead.estimated_value,
                "assigned_rider": lead.assigned_to,
            }
        )
    return render(
        request,
        "leads/lead_detail.html",
        {
            "lead": lead,
            "enquiry": enquiry,
            "job": job,
            "notes": notes,
            "followups": followups,
            "visits": visits,
            "note_form": note_form,
            "convert_form": convert_form,
        },
    )


@login_required
def lead_edit_view(request, pk: int):
    lead = get_object_or_404(Lead, pk=pk)
    if not can_edit_lead(request.user, lead):
        raise PermissionDenied("You do not have permission to edit this lead.")
    enquiry_instance = getattr(lead, "enquiry", None)
    lead_form = LeadForm(request.POST or None, instance=lead, user=request.user, prefix="lead")
    enquiry_form = TransportEnquiryForm(
        request.POST or None, instance=enquiry_instance, prefix="enq"
    )
    if request.method == "POST" and lead_form.is_valid():
        include_enquiry = enquiry_instance is not None or any(
            (request.POST.get(f"enq-{field}") or "").strip()
            for field in ("pickup_location", "destination_location", "goods_type")
        )
        if include_enquiry and not enquiry_form.is_valid():
            messages.error(request, "Please correct the transport enquiry details.")
        else:
            prev_assignee_id = lead.assigned_to_id
            prev_status = lead.status
            with transaction.atomic():
                lead = lead_form.save(commit=False)
                if lead.status == Lead.Status.WON and lead.won_at is None:
                    lead.won_at = timezone.now()
                lead.save()
                if include_enquiry:
                    enq = enquiry_form.save(commit=False)
                    enq.lead = lead
                    enq.save()
                log_audit_event(
                    action="LEAD_UPDATED",
                    actor=request.user,
                    request=request,
                    target_type="Lead",
                    target_id=lead.pk,
                    description=f"Updated lead {lead.lead_code} ({prev_status} -> {lead.status}).",
                )
                if lead.assigned_to and lead.assigned_to_id != prev_assignee_id:
                    notify_user(
                        recipient=lead.assigned_to,
                        title=f"Lead Assigned: {lead.lead_code}",
                        message=lead.title,
                        notification_type=Notification.Type.LEAD_ASSIGNED,
                        link_url=f"/leads/{lead.pk}/",
                    )
            messages.success(request, f"Lead {lead.lead_code} updated.")
            return redirect("leads:detail", pk=lead.pk)

    return render(
        request,
        "leads/lead_form.html",
        {"lead_form": lead_form, "enquiry_form": enquiry_form, "is_edit": True, "lead": lead},
    )


@admin_required
def lead_convert_view(request, pk: int):
    lead = get_object_or_404(Lead.objects.select_related("enquiry", "client", "assigned_to"), pk=pk)
    if request.method == "POST":
        form = ConvertJobForm(request.POST)
        if form.is_valid():
            try:
                job = convert_lead_to_job(
                    lead=lead,
                    actor=request.user,
                    scheduled_date=form.cleaned_data["scheduled_date"],
                    agreed_amount=form.cleaned_data["agreed_amount"],
                    assigned_rider=form.cleaned_data["assigned_rider"],
                    request=request,
                )
                messages.success(request, f"Converted to Transport Job {job.job_code}.")
                return redirect("leads:job_detail", pk=job.pk)
            except LeadError as exc:
                messages.error(request, str(exc))
        else:
            messages.error(request, "Invalid job conversion parameters.")
    return redirect("leads:detail", pk=lead.pk)


@login_required
def job_list_view(request):
    qs = TransportJob.objects.select_related("lead", "client", "assigned_rider")
    if not request.user.is_admin_role:
        qs = qs.filter(assigned_rider=request.user)
    status_filter = request.GET.get("status", "")
    if status_filter in TransportJob.Status.values:
        qs = qs.filter(status=status_filter)
    page_obj = Paginator(qs, 25).get_page(request.GET.get("page"))
    return render(
        request,
        "leads/job_list.html",
        {
            "page_obj": page_obj,
            "status_filter": status_filter,
            "status_choices": TransportJob.Status.choices,
        },
    )


@login_required
def job_detail_view(request, pk: int):
    job = get_object_or_404(
        TransportJob.objects.select_related("lead", "client", "assigned_rider", "created_by"), pk=pk
    )
    if not request.user.is_admin_role and job.assigned_rider_id != request.user.pk:
        raise PermissionDenied("You do not have access to this transport job.")

    form = None
    if request.user.is_admin_role:
        form = TransportJobStatusForm(request.POST or None, instance=job)
        if request.method == "POST" and form.is_valid():
            job = form.save(commit=False)
            if job.status == TransportJob.Status.DELIVERED and job.completed_at is None:
                job.completed_at = timezone.now()
            job.save()
            log_audit_event(
                action="JOB_UPDATED",
                actor=request.user,
                request=request,
                target_type="TransportJob",
                target_id=job.pk,
                description=f"Job {job.job_code} updated to {job.status}.",
            )
            messages.success(request, "Transport job updated.")
            return redirect("leads:job_detail", pk=job.pk)

    return render(request, "leads/job_detail.html", {"job": job, "form": form})
