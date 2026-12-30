from django import forms

from apps.accounts.forms import StyledFormMixin
from apps.accounts.models import User
from apps.clients.models import Client

from .models import Lead, LeadNote, TransportEnquiry, TransportJob


class LeadForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Lead
        fields = [
            "title",
            "client",
            "contact_name",
            "contact_phone",
            "contact_email",
            "scheduled_for",
            "source",
            "status",
            "priority",
            "assigned_to",
            "notes",
        ]

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["title"].label = "Assignment title"
        self.fields["client"].label = "Organization"
        self.fields["contact_name"].required = False
        self.fields["contact_phone"].required = False
        self.fields["contact_name"].label = "Organization contact"
        self.fields["contact_phone"].label = "Contact phone"
        self.fields["scheduled_for"].label = "Scheduled field date"
        self.fields["scheduled_for"].widget = forms.DateInput(attrs={"type": "date"})
        self.fields["source"].label = "Assignment source"
        self.fields["status"].label = "Assignment status"
        self.fields["priority"].label = "Priority"
        self.fields["assigned_to"].label = "Assigned employee"
        self.fields["notes"].label = "Assignment details and notes"
        if user and user.is_admin_role:
            self.fields["assigned_to"].queryset = User.objects.filter(
                role=User.Role.RIDER, is_active=True
            )
            self.fields["assigned_to"].required = False
            self.fields["client"].queryset = Client.objects.all()
        else:
            self.fields.pop("assigned_to", None)
            if user:
                from django.db.models import Q

                self.fields["client"].queryset = Client.objects.filter(
                    Q(assigned_rider=user) | Q(created_by=user)
                )
        self.fields["client"].required = False
        self._apply_bootstrap()


class TransportEnquiryForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = TransportEnquiry
        fields = [
            "pickup_location",
            "pickup_city",
            "destination_location",
            "destination_city",
            "goods_type",
            "vehicle_type",
            "load_quantity",
            "load_unit",
            "requested_date",
            "is_recurring",
            "recurring_frequency",
            "recurring_details",
            "special_instructions",
        ]
        widgets = {
            "requested_date": forms.DateInput(attrs={"type": "date"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap()


class LeadNoteForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = LeadNote
        fields = ["content"]
        widgets = {
            "content": forms.Textarea(attrs={"rows": 2, "placeholder": "Add an activity note..."}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap()


class ConvertJobForm(StyledFormMixin, forms.Form):
    scheduled_date = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))
    agreed_amount = forms.DecimalField(max_digits=12, decimal_places=2, required=False, min_value=0)
    assigned_rider = forms.ModelChoiceField(queryset=User.objects.none(), required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["assigned_rider"].queryset = User.objects.filter(
            role=User.Role.RIDER, is_active=True
        )
        self._apply_bootstrap()


class TransportJobStatusForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = TransportJob
        fields = ["status", "assigned_rider", "agreed_amount"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["assigned_rider"].queryset = User.objects.filter(
            role=User.Role.RIDER, is_active=True
        )
        self._apply_bootstrap()
