"""Follow-up overdue reminder and scoping helpers."""

from __future__ import annotations

from django.db.models import QuerySet
from django.utils import timezone

from apps.accounts.models import User
from apps.audit.models import Notification
from apps.audit.services import notify_user

from .models import FollowUp


def scoped_followups_queryset(user: User) -> QuerySet[FollowUp]:
    qs = FollowUp.objects.select_related("lead", "client", "assigned_to", "created_by")
    if user.is_admin_role:
        return qs
    return qs.filter(assigned_to=user)


def dispatch_overdue_reminders() -> int:
    """Create in-app notifications for overdue pending follow-ups not yet reminded."""
    now = timezone.now()
    overdue = FollowUp.objects.select_related("assigned_to").filter(
        status=FollowUp.Status.PENDING,
        due_at__lt=now,
        reminder_sent_at__isnull=True,
    )
    count = 0
    for item in overdue:
        notify_user(
            recipient=item.assigned_to,
            title=f"Overdue Follow-up: {item.title}",
            message=f"Was due at {item.due_at:%Y-%m-%d %H:%M}. Please update status.",
            notification_type=Notification.Type.FOLLOWUP_DUE,
            link_url=f"/followups/{item.pk}/",
        )
        item.reminder_sent_at = now
        item.save(update_fields=["reminder_sent_at", "updated_at"])
        count += 1
    return count
