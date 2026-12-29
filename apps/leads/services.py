"""Lead lifecycle, visibility scoping, and Won-Lead-to-TransportJob conversion."""

from __future__ import annotations

from decimal import Decimal

from django.db import transaction
from django.db.models import Q, QuerySet
from django.utils import timezone

from apps.accounts.models import User
from apps.audit.models import Notification
from apps.audit.services import log_audit_event, notify_user

from .models import Lead, TransportEnquiry, TransportJob


class LeadError(Exception):
    """Raised when a lead business rule is violated."""


def scoped_leads_queryset(user: User) -> QuerySet[Lead]:
    """Admins see all leads; Riders see leads they created or are assigned to."""
    qs = Lead.objects.select_related("client", "created_by", "assigned_to", "enquiry")
    if user.is_admin_role:
        return qs
    return qs.filter(Q(created_by=user) | Q(assigned_to=user))


def can_view_lead(user: User, lead: Lead) -> bool:
    if user.is_admin_role:
        return True
    return lead.created_by_id == user.pk or lead.assigned_to_id == user.pk


def can_edit_lead(user: User, lead: Lead) -> bool:
    if user.is_admin_role:
        return True
    return lead.created_by_id == user.pk or lead.assigned_to_id == user.pk


@transaction.atomic
def convert_lead_to_job(
    *,
    lead: Lead,
    actor: User,
    agreed_amount: Decimal | None = None,
    scheduled_date=None,
    assigned_rider: User | None = None,
    request=None,
) -> TransportJob:
    """Convert a WON lead with a transport enquiry into a TransportJob."""
    if not actor.is_admin_role:
        raise LeadError("Only administrators can convert a won lead into a transport job.")
    if hasattr(lead, "transport_job"):
        raise LeadError("This lead has already been converted into a transport job.")
    if lead.status != Lead.Status.WON:
        raise LeadError("Only leads marked as WON can be converted into a transport job.")

    enquiry: TransportEnquiry | None = getattr(lead, "enquiry", None)
    if enquiry is None:
        raise LeadError("Add transport enquiry details before converting this lead to a job.")

    job = TransportJob.objects.create(
        lead=lead,
        client=lead.client,
        assigned_rider=assigned_rider or lead.assigned_to,
        created_by=actor,
        status=TransportJob.Status.SCHEDULED,
        pickup_location=enquiry.pickup_location,
        destination_location=enquiry.destination_location,
        goods_type=enquiry.goods_type,
        vehicle_type=enquiry.vehicle_type,
        load_quantity=enquiry.load_quantity,
        load_unit=enquiry.load_unit,
        scheduled_date=scheduled_date or enquiry.requested_date,
        is_recurring=enquiry.is_recurring,
        recurring_frequency=enquiry.recurring_frequency,
        special_instructions=enquiry.special_instructions,
        agreed_amount=agreed_amount if agreed_amount is not None else lead.estimated_value,
    )
    if lead.won_at is None:
        lead.won_at = timezone.now()
        lead.save(update_fields=["won_at", "updated_at"])

    log_audit_event(
        action="LEAD_CONVERTED_TO_JOB",
        actor=actor,
        request=request,
        target_type="TransportJob",
        target_id=job.pk,
        description=f"Converted lead {lead.lead_code} into job {job.job_code}.",
        metadata={"lead_id": lead.pk, "lead_code": lead.lead_code},
    )
    if job.assigned_rider:
        notify_user(
            recipient=job.assigned_rider,
            title=f"New Transport Job {job.job_code}",
            message=f"{job.pickup_location} → {job.destination_location} ({job.goods_type}).",
            notification_type=Notification.Type.JOB_CREATED,
            link_url=f"/leads/jobs/{job.pk}/",
        )
    return job
