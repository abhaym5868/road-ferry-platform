from django import forms
from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password

from .models import OrganizationSettings, RiderProfile, User, phone_validator


class StyledFormMixin:
    def _apply_bootstrap(self):
        for field in self.fields.values():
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
    email = forms.EmailField(
        widget=forms.EmailInput(attrs={"placeholder": "you@roadferry.com", "autocomplete": "email"})
    )
    password = forms.CharField(
        strip=False,
        widget=forms.PasswordInput(
            attrs={"placeholder": "Enter password", "autocomplete": "current-password"}
        ),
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
    phone = forms.CharField(
        max_length=20,
        validators=[phone_validator],
        help_text="E.g. +919876543210",
    )
    employee_code = forms.CharField(max_length=32, required=False)
    department = forms.CharField(max_length=100, required=False)
    designation = forms.CharField(max_length=100, required=False)
    reporting_manager = forms.ModelChoiceField(queryset=User.objects.none(), required=False)
    home_zone = forms.CharField(max_length=100, required=False)
    notes = forms.CharField(widget=forms.Textarea, required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["employee_code"].label = "Employee ID"
        self.fields["employee_code"].help_text = "Leave blank to generate an employee ID."
        self.fields["reporting_manager"].queryset = User.objects.filter(
            role=User.Role.ADMIN, is_active=True
        )
        self.fields["home_zone"].label = "Field territory"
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
        code = (self.cleaned_data["employee_code"] or "").strip().upper()
        if code and RiderProfile.objects.filter(employee_code=code).exists():
            raise forms.ValidationError("This employee code is already assigned.")
        return code


class RiderEditForm(StyledFormMixin, forms.ModelForm):
    full_name = forms.CharField(max_length=150)
    phone = forms.CharField(max_length=20, validators=[phone_validator])
    is_active = forms.BooleanField(required=False)

    class Meta:
        model = RiderProfile
        fields = [
            "employee_code",
            "department",
            "designation",
            "reporting_manager",
            "home_zone",
            "notes",
        ]

    def clean_phone(self):
        phone = self.cleaned_data["phone"]
        if User.objects.exclude(pk=self.instance.user_id).filter(phone=phone).exists():
            raise forms.ValidationError("This phone number is already in use.")
        return phone

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk:
            self.fields["full_name"].initial = self.instance.user.full_name
            self.fields["phone"].initial = self.instance.user.phone
            self.fields["is_active"].initial = self.instance.user.is_active
        self.fields["employee_code"].label = "Employee ID"
        self.fields["reporting_manager"].queryset = User.objects.filter(
            role=User.Role.ADMIN, is_active=True
        )
        self.fields["home_zone"].label = "Field territory"
        self._apply_bootstrap()


class FirstLoginPasswordForm(StyledFormMixin, forms.Form):
    new_password1 = forms.CharField(
        label="New password",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )
    new_password2 = forms.CharField(
        label="Confirm new password",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    def __init__(self, *args, user: User, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)
        self._apply_bootstrap()

    def clean_new_password1(self):
        password = self.cleaned_data["new_password1"]
        validate_password(password, self.user)
        if self.user.check_password(password):
            raise forms.ValidationError("Choose a password different from your temporary password.")
        return password

    def clean(self):
        cleaned = super().clean()
        password = cleaned.get("new_password1")
        confirmation = cleaned.get("new_password2")
        if password and confirmation and password != confirmation:
            self.add_error("new_password2", "Passwords do not match.")
        return cleaned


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


class ProfileForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = User
        fields = ["full_name", "phone"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap()
