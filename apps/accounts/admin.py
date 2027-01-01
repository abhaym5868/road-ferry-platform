from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import OrganizationSettings, PhoneVerificationOTP, RiderProfile, User


class RiderProfileInline(admin.StackedInline):
    model = RiderProfile
    fk_name = "user"
    can_delete = False
    extra = 0


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = (
        "email",
        "full_name",
        "phone",
        "role",
        "phone_verified",
        "is_active",
        "created_at",
    )
    list_filter = ("role", "is_active", "phone_verified", "is_staff")
    search_fields = ("email", "full_name", "phone")
    ordering = ("email",)
    inlines = [RiderProfileInline]
    fieldsets = (
        (None, {"fields": ("email", "password")}),
        (
            "Profile",
            {"fields": ("full_name", "phone", "role", "phone_verified", "phone_verified_at")},
        ),
        (
            "Permissions",
            {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")},
        ),
        ("Audit", {"fields": ("last_login", "last_login_ip", "created_at", "updated_at")}),
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("email", "full_name", "phone", "role", "password1", "password2"),
            },
        ),
    )
    readonly_fields = ("last_login", "last_login_ip", "created_at", "updated_at")


@admin.register(RiderProfile)
class RiderProfileAdmin(admin.ModelAdmin):
    list_display = (
        "employee_code",
        "user",
        "vehicle_number",
        "home_zone",
        "is_online",
        "last_seen_at",
    )
    list_filter = ("is_online", "home_zone")
    search_fields = ("employee_code", "user__full_name", "user__email", "vehicle_number")


@admin.register(PhoneVerificationOTP)
class PhoneVerificationOTPAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "phone",
        "purpose",
        "attempts",
        "is_consumed",
        "expires_at",
        "created_at",
    )
    list_filter = ("purpose", "is_consumed")
    search_fields = ("user__email", "phone")
    readonly_fields = ("code_hash", "created_at", "updated_at")


@admin.register(OrganizationSettings)
class OrganizationSettingsAdmin(admin.ModelAdmin):
    list_display = (
        "organization_name",
        "support_email",
        "default_currency",
        "gps_max_accuracy_meters",
    )
