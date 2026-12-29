from django import forms
from django.db.models import Q

from apps.accounts.forms import StyledFormMixin
from apps.clients.models import Client
from apps.leads.models import Lead

from .models import Visit


class VisitCreateForm(StyledFormMixin, forms.ModelForm):
    selfie = forms.FileField(
        required=True,
        help_text="Upload or capture a selfie (JPEG, PNG, or WebP, max 5 MB).",
        widget=forms.ClearableFileInput(
            attrs={"accept": "image/jpeg,image/png,image/webp", "capture": "user"}
        ),
    )
    latitude = forms.FloatField(required=False, widget=forms.HiddenInput())
    longitude = forms.FloatField(required=False, widget=forms.HiddenInput())
    accuracy_m = forms.FloatField(required=False, widget=forms.HiddenInput())

    class Meta:
        model = Visit
        fields = ["purpose", "client", "lead", "location_label", "outcome_notes"]

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if user and not user.is_admin_role:
            self.fields["client"].queryset = Client.objects.filter(
                Q(assigned_rider=user) | Q(created_by=user)
            )
            self.fields["lead"].queryset = Lead.objects.filter(
                Q(assigned_to=user) | Q(created_by=user)
            )
        self.fields["client"].required = False
        self.fields["lead"].required = False
        self._apply_bootstrap()


class VisitReviewForm(StyledFormMixin, forms.Form):
    decision = forms.ChoiceField(
        choices=[
            (Visit.Status.APPROVED, "Approve Visit"),
            (Visit.Status.REJECTED, "Reject Visit"),
        ]
    )
    review_notes = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"rows": 2, "placeholder": "Optional verification notes..."}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap()
