"""Custom User model, RiderProfile, OTP verification and organization settings."""

from __future__ import annotations

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.core.validators import RegexValidator
from django.db import models
from django.utils import timezone

from apps.core.models import TimeStampedModel

phone_validator = RegexValidator(
    regex=r"^\+?[1-9]\d{6,14}$",
    message="Enter a valid phone number in E.164 format (e.g. +919876543210).",
)


class UserManager(BaseUserManager):
    """Custom manager using email as the primary login identifier."""

    use_in_migrations = True

    def _create_user(self, email: str, password: str | None, **extra_fields):
        if not email:
            raise ValueError("An email address is required.")
        email = self.normalize_email(email).strip().lower()
        user = self.model(email=email, **extra_fields)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save(using=self._db)
        return user

    def create_user(self, email: str, password: str | None = None, **extra_fields):
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        extra_fields.setdefault("role", User.Role.RIDER)
        return self._create_user(email, password, **extra_fields)

    def create_superuser(self, email: str, password: str | None = None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_active", True)
        extra_fields.setdefault("role", User.Role.ADMIN)
        extra_fields.setdefault("phone_verified", True)
        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True.")
        return self._create_user(email, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin, TimeStampedModel):
    """Single-organization Road Ferry user supporting Admin and Rider roles."""

    class Role(models.TextChoices):
        ADMIN = "ADMIN", "Admin"
        RIDER = "RIDER", "Employee"

    email = models.EmailField(unique=True, max_length=254)
    full_name = models.CharField(max_length=150)
    phone = models.CharField(
        max_length=20,
        unique=True,
        validators=[phone_validator],
        help_text="Unique phone number in E.164 format.",
    )
    role = models.CharField(max_length=16, choices=Role.choices, default=Role.RIDER, db_index=True)
    is_active = models.BooleanField(default=True, db_index=True)
    is_staff = models.BooleanField(default=False)
    must_change_password = models.BooleanField(default=False)
    phone_verified = models.BooleanField(default=False, db_index=True)
    phone_verified_at = models.DateTimeField(null=True, blank=True)
    last_login_ip = models.GenericIPAddressField(null=True, blank=True)

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["full_name", "phone"]

    class Meta:
        db_table = "rf_users"
        ordering = ["full_name", "email"]
        indexes = [
            models.Index(fields=["role", "is_active"], name="idx_user_role_active"),
        ]

    def __str__(self) -> str:
        return f"{self.full_name} ({self.get_role_display()})"

    @property
    def is_admin_role(self) -> bool:
        return self.role == self.Role.ADMIN or self.is_superuser

    @property
    def is_rider_role(self) -> bool:
        return self.role == self.Role.RIDER

    def get_short_name(self) -> str:
        parts = self.full_name.strip().split()
        return parts[0] if parts else self.email

    def get_initials(self) -> str:
        parts = [p for p in self.full_name.strip().split() if p]
        if not parts:
            return self.email[:2].upper()
        if len(parts) == 1:
            return parts[0][:2].upper()
        return f"{parts[0][0]}{parts[-1][0]}".upper()


class RiderProfile(TimeStampedModel):
    """Operational profile linked 1:1 with Rider users."""

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="rider_profile",
    )
    employee_code = models.CharField(max_length=32, unique=True)
    department = models.CharField(max_length=100, blank=True, db_index=True)
    designation = models.CharField(max_length=100, blank=True)
    reporting_manager = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="field_employees",
    )
    vehicle_number = models.CharField(max_length=32, blank=True)
    vehicle_type = models.CharField(max_length=64, blank=True)
    license_number = models.CharField(max_length=64, blank=True)
    home_zone = models.CharField(max_length=100, blank=True, db_index=True)
    emergency_contact_name = models.CharField(max_length=120, blank=True)
    emergency_contact_phone = models.CharField(max_length=20, blank=True)
    is_online = models.BooleanField(default=False, db_index=True)
    last_seen_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        db_table = "rf_rider_profiles"
        ordering = ["employee_code"]
        indexes = [
            models.Index(fields=["is_online", "home_zone"], name="idx_rider_online_zone"),
            models.Index(fields=["department", "home_zone"], name="idx_employee_dept_zone"),
        ]

    def __str__(self) -> str:
        return f"{self.employee_code} - {self.user.full_name}"


class PhoneVerificationOTP(TimeStampedModel):
    """Hashed one-time passcode record for phone verification (never plaintext)."""

    class Purpose(models.TextChoices):
        VERIFY_PHONE = "VERIFY_PHONE", "Phone Verification"
        PASSWORD_RESET = "PASSWORD_RESET", "Password Reset"

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="otps")
    phone = models.CharField(max_length=20)
    code_hash = models.CharField(max_length=255)
    purpose = models.CharField(
        max_length=24, choices=Purpose.choices, default=Purpose.VERIFY_PHONE
    )
    expires_at = models.DateTimeField(db_index=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    max_attempts = models.PositiveSmallIntegerField(default=5)
    is_consumed = models.BooleanField(default=False, db_index=True)
    verified_at = models.DateTimeField(null=True, blank=True)
    created_ip = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        db_table = "rf_phone_otps"
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["user", "purpose", "is_consumed", "expires_at"],
                name="idx_otp_lookup",
            ),
        ]

    def __str__(self) -> str:
        return f"OTP({self.user.email}, {self.purpose}, consumed={self.is_consumed})"

    @property
    def is_expired(self) -> bool:
        return timezone.now() >= self.expires_at

    @property
    def attempts_exhausted(self) -> bool:
        return self.attempts >= self.max_attempts


class OrganizationSettings(TimeStampedModel):
    """Single-organization operational settings managed by Admins."""

    organization_name = models.CharField(max_length=150, default="Road Ferry")
    support_email = models.EmailField(default="ops@roadferry.example.com")
    support_phone = models.CharField(max_length=20, blank=True)
    default_currency = models.CharField(max_length=8, default="INR")
    gps_max_accuracy_meters = models.PositiveIntegerField(default=150)
    gps_stale_threshold_seconds = models.PositiveIntegerField(default=120)
    gps_max_speed_kmh = models.PositiveIntegerField(default=160)
    gps_min_distance_meters = models.PositiveIntegerField(default=5)
    selfie_max_size_mb = models.PositiveSmallIntegerField(default=5)
    require_gps_for_visit = models.BooleanField(default=False)

    class Meta:
        db_table = "rf_organization_settings"
        verbose_name = "Organization Settings"
        verbose_name_plural = "Organization Settings"

    def __str__(self) -> str:
        return self.organization_name

    @classmethod
    def get_solo(cls) -> OrganizationSettings:
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj
