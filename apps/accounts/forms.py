from django import forms
from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password

from .models import OrganizationSettings, RiderProfile, User, phone_validator


class StyledFormMixin:
    def _apply_bootstrap(self):
        for name, field in self.fields.items():
            widget = field.widget
            if isinstance(widget, forms.CheckboxInput):
                widget.attrs.setdefault("class", "form-check-input")
            elif isinstance(widget, forms.Select):
                widget.attrs.setdefault("class", "form-select")
            elif isinstance(widget, forms.Textarea):
                widget.attrs.setdefault("class", "form-control")
                widget.attrs.setdefault("rows", 3)
            else:
                widget.attrs.setdefault("class", "form-control")


class EmailLoginForm(StyledFormMixin, forms.Form):
    email = forms.EmailField(widget=forms.EmailInput(attrs={"placeholder": "you@roadferry.com", "autocomplete": "email"}))
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={"placeholder": "Enter password", "autocomplete": "current-password"})
    )

    def __init__(self, *args, **kwargs):
        self.request = kwargs.pop("request", None)
        super().__init__(*args, **kwargs)
        self._apply_bootstrap()
        self.user_cache = None

    def clean(self):
        cleaned = super().clean()
        email = (cleaned.get("email") or "").strip().lower()
        password = cleaned.get("password") or ""
        if email and password:
            user = authenticate(self.request, username=email, password=password)
            if user is None:
                raise forms.ValidationError("Invalid email or password.")
            if not user.is_active:
                raise forms.ValidationError("This account has been deactivated.")
            self.user_cache = user
        return cleaned


class RiderSignupForm(StyledFormMixin, forms.Form):
    """Self-registration form for Riders only (never accepts role/privilege fields)."""

    full_name = forms.CharField(
        max_length=150,
        widget=forms.TextInput(attrs={"placeholder": "Full name", "autocomplete": "name"}),
    )
    email = forms.EmailField(
        widget=forms.EmailInput(attrs={"placeholder": "you@example.com", "autocomplete": "email"}),
    )
    phone = forms.CharField(
        max_length=20,
        validators=[phone_validator],
        help_text="Format: +919876543210",
        widget=forms.TextInput(attrs={"placeholder": "+919876543210", "autocomplete": "tel"}),
    )
    vehicle_type = forms.CharField(
        max_length=64,
        required=False,
        widget=forms.TextInput(attrs={"placeholder": "e.g. Bike, Tata Ace, Bolero Pickup"}),
    )
    vehicle_number = forms.CharField(
        max_length=32,
        required=False,
        widget=forms.TextInput(attrs={"placeholder": "e.g. GJ05AB1234"}),
    )
    password1 = forms.CharField(
        label="Password",
        help_text="Minimum 10 characters.",
        widget=forms.PasswordInput(attrs={"placeholder": "Create a strong password", "autocomplete": "new-password"}),
    )
    password2 = forms.CharField(
        label="Confirm Password",
        widget=forms.PasswordInput(attrs={"placeholder": "Re-enter password", "autocomplete": "new-password"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap()

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email

    def clean_phone(self):
        phone = self.cleaned_data["phone"].strip()
        if User.objects.filter(phone=phone).exists():
            raise forms.ValidationError("An account with this phone number already exists.")
        return phone

    def clean(self):
        cleaned = super().clean()
        p1 = cleaned.get("password1")
        p2 = cleaned.get("password2")
        if p1 and p2:
            if p1 != p2:
                self.add_error("password2", "Passwords do not match.")
            else:
                validate_password(p1)
        return cleaned


class OTPVerifyForm(StyledFormMixin, forms.Form):
    code = forms.CharField(
        min_length=6,
        max_length=6,
        widget=forms.TextInput(
            attrs={
                "placeholder": "6-digit code",
                "inputmode": "numeric",
                "autocomplete": "one-time-code",
                "maxlength": "6",
            }
        ),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap()


class RiderCreateForm(StyledFormMixin, forms.Form):
    full_name = forms.CharField(max_length=150)
    email = forms.EmailField()
    phone = forms.CharField(max_length=20, help_text="E.g. +919876543210")
    password = forms.CharField(widget=forms.PasswordInput, help_text="Minimum 10 characters.")
    employee_code = forms.CharField(max_length=32)
    vehicle_number = forms.CharField(max_length=32, required=False)
    vehicle_type = forms.CharField(max_length=64, required=False)
    license_number = forms.CharField(max_length=64, required=False)
    home_zone = forms.CharField(max_length=100, required=False)
    emergency_contact_name = forms.CharField(max_length=120, required=False)
    emergency_contact_phone = forms.CharField(max_length=20, required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap()

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email=email).exists():
            raise forms.ValidationError("A user with this email already exists.")
        return email

    def clean_phone(self):
        phone = self.cleaned_data["phone"].strip()
        if User.objects.filter(phone=phone).exists():
            raise forms.ValidationError("A user with this phone number already exists.")
        return phone

    def clean_employee_code(self):
        code = self.cleaned_data["employee_code"].strip().upper()
        if RiderProfile.objects.filter(employee_code=code).exists():
            raise forms.ValidationError("This employee code is already assigned.")
        return code

    def clean_password(self):
        password = self.cleaned_data["password"]
        validate_password(password)
        return password


class RiderEditForm(StyledFormMixin, forms.ModelForm):
    full_name = forms.CharField(max_length=150)
    phone = forms.CharField(max_length=20)
    is_active = forms.BooleanField(required=False)

    class Meta:
        model = RiderProfile
        fields = [
            "employee_code",
            "vehicle_number",
            "vehicle_type",
            "license_number",
            "home_zone",
            "emergency_contact_name",
            "emergency_contact_phone",
            "notes",
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk:
            self.fields["full_name"].initial = self.instance.user.full_name
            self.fields["phone"].initial = self.instance.user.phone
            self.fields["is_active"].initial = self.instance.user.is_active
        self._apply_bootstrap()


class OrganizationSettingsForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = OrganizationSettings
        fields = [
            "organization_name",
            "support_email",
            "support_phone",
            "default_currency",
            "gps_max_accuracy_meters",
            "gps_stale_threshold_seconds",
            "gps_max_speed_kmh",
            "gps_min_distance_meters",
            "selfie_max_size_mb",
            "require_gps_for_visit",
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap()
