from django import forms

from apps.accounts.forms import StyledFormMixin
from apps.accounts.models import User

from .models import Client


class ClientForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Client
        fields = [
            "company_name",
            "contact_person",
            "phone",
            "email",
            "address",
            "city",
            "state",
            "postal_code",
            "gst_number",
            "client_type",
            "status",
            "assigned_rider",
            "notes",
        ]

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["company_name"].label = "Organization name"
        self.fields["contact_person"].label = "Primary contact"
        self.fields["assigned_rider"].label = "Account owner"
        self.fields["notes"].label = "Organization notes"
        if user and user.is_admin_role:
            self.fields["assigned_rider"].queryset = User.objects.filter(
                role=User.Role.RIDER, is_active=True
            )
            self.fields["assigned_rider"].required = False
        else:
            self.fields.pop("assigned_rider", None)
        self._apply_bootstrap()
