from django import forms
from django.db.models import Q

from apps.accounts.forms import StyledFormMixin
from apps.accounts.models import User
from apps.clients.models import Client
from apps.leads.models import Lead

from .models import FollowUp


class FollowUpForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = FollowUp
        fields = [
            "title",
            "lead",
            "client",
            "assigned_to",
            "channel",
            "priority",
            "due_at",
            "notes",
        ]
        widgets = {
            "due_at": forms.DateTimeInput(attrs={"type": "datetime-local"}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if user and user.is_admin_role:
            self.fields["assigned_to"].queryset = User.objects.filter(is_active=True)
        else:
            self.fields.pop("assigned_to", None)
            if user:
                self.fields["client"].queryset = Client.objects.filter(
                    Q(assigned_rider=user) | Q(created_by=user)
                )
                self.fields["lead"].queryset = Lead.objects.filter(
                    Q(assigned_to=user) | Q(created_by=user)
                )
        self.fields["lead"].required = False
        self.fields["client"].required = False
        self._apply_bootstrap()
