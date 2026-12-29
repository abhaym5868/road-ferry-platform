import secrets

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme

from apps.audit.models import Notification
from apps.audit.services import log_audit_event, notify_user
from apps.core.permissions import admin_required
from apps.core.rate_limit import get_client_ip, is_rate_limited
from apps.tracking.models import RiderSession
from apps.tracking.services import stop_rider_session

from .forms import (
    EmailLoginForm,
    OrganizationSettingsForm,
    OTPVerifyForm,
    RiderCreateForm,
    RiderEditForm,
    RiderSignupForm,
)
from .models import OrganizationSettings, PhoneVerificationOTP, RiderProfile, User
from .services import OTPError, issue_phone_otp, verify_phone_otp


def login_view(request):
    if request.user.is_authenticated:
        return redirect("dashboard:home")

    form = EmailLoginForm(request=request, data=request.POST or None)
    if request.method == "POST":
        client_ip = get_client_ip(request)
        rate_limit = getattr(settings, "AUTH_RATE_LIMIT_PER_MINUTE", 10)
        if is_rate_limited(f"login:{client_ip}", limit=rate_limit, window_seconds=60):
            messages.error(request, "Too many login attempts. Please wait a minute and try again.")
            log_audit_event(
                action="LOGIN_RATE_LIMITED",
                request=request,
                description=f"Rate-limited login attempts from {client_ip}.",
            )
            return render(request, "accounts/login.html", {"form": form}, status=429)

        if form.is_valid():
            user = form.user_cache
            login(request, user)
            user.last_login_ip = client_ip if client_ip != "unknown" else None
            user.save(update_fields=["last_login_ip", "updated_at"])
            log_audit_event(
                action="LOGIN_SUCCESS",
                actor=user,
                request=request,
                target_type="User",
                target_id=user.pk,
                description=f"{user.email} signed in.",
            )
            next_url = request.GET.get("next") or request.POST.get("next")
            if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
                return redirect(next_url)
            return redirect("dashboard:home")
        else:
            email_attempt = (request.POST.get("email") or "").strip().lower()
            log_audit_event(
                action="LOGIN_FAILED",
                request=request,
                description=f"Failed login attempt for email '{email_attempt}'.",
            )

    return render(request, "accounts/login.html", {"form": form})


def _generate_rider_employee_code() -> str:
    for _ in range(10):
        code = f"RF-R-{secrets.token_hex(3).upper()}"
        if not RiderProfile.objects.filter(employee_code=code).exists():
            return code
    return f"RF-R-{secrets.token_hex(5).upper()}"


def signup_view(request):
    """Public self-registration strictly creating RIDER accounts (never ADMIN)."""
    if request.user.is_authenticated:
        return redirect("dashboard:home")

    form = RiderSignupForm(request.POST or None)
    if request.method == "POST":
        client_ip = get_client_ip(request)
        rate_limit = getattr(settings, "AUTH_RATE_LIMIT_PER_MINUTE", 10)
        if is_rate_limited(f"signup:{client_ip}", limit=rate_limit, window_seconds=60):
            messages.error(request, "Too many sign-up attempts. Please wait a minute and try again.")
            log_audit_event(
                action="SIGNUP_RATE_LIMITED",
                request=request,
                description=f"Rate-limited sign-up attempts from {client_ip}.",
            )
            return render(request, "accounts/signup.html", {"form": form}, status=429)

        if form.is_valid():
            d = form.cleaned_data
            with transaction.atomic():
                # Strictly enforce least-privilege RIDER role regardless of POST payload
                user = User.objects.create_user(
                    email=d["email"],
                    password=d["password1"],
                    full_name=d["full_name"],
                    phone=d["phone"],
                    role=User.Role.RIDER,
                    is_staff=False,
                    is_superuser=False,
                )
                emp_code = _generate_rider_employee_code()
                RiderProfile.objects.create(
                    user=user,
                    employee_code=emp_code,
                    vehicle_type=(d.get("vehicle_type") or "").strip(),
                    vehicle_number=(d.get("vehicle_number") or "").strip().upper(),
                )
                user.last_login_ip = client_ip if client_ip != "unknown" else None
                user.save(update_fields=["last_login_ip", "updated_at"])
                log_audit_event(
                    action="SIGNUP_SUCCESS",
                    actor=user,
                    request=request,
                    target_type="User",
                    target_id=user.pk,
                    description=f"New rider self-registered: {user.email} ({emp_code}).",
                )
                for admin_user in User.objects.filter(role=User.Role.ADMIN, is_active=True):
                    notify_user(
                        recipient=admin_user,
                        title=f"New Rider Signed Up: {user.full_name}",
                        message=f"{user.email} ({emp_code}) created a rider account.",
                        notification_type=Notification.Type.SYSTEM,
                        link_url=f"/accounts/riders/{user.pk}/edit/",
                    )
            login(request, user)
            messages.success(
                request,
                "Welcome to Road Ferry! Your rider account is ready. Please verify your phone number from your profile.",
            )
            return redirect("dashboard:home")

    return render(request, "accounts/signup.html", {"form": form})


@login_required
def logout_view(request):
    if request.method == "POST":
        user = request.user
        # Privacy & compliance requirement: ALWAYS stop GPS tracking session on logout
        if user.is_rider_role:
            stop_rider_session(
                rider=user,
                end_reason=RiderSession.EndReason.LOGOUT,
                actor=user,
                request=request,
            )
        log_audit_event(
            action="LOGOUT",
            actor=user,
            request=request,
            target_type="User",
            target_id=user.pk,
            description=f"{user.email} signed out.",
        )
        logout(request)
        messages.success(request, "You have been signed out safely. Location sharing is stopped.")
        return redirect("accounts:login")
    return redirect("dashboard:home")


@login_required
def verify_phone_view(request):
    user = request.user
    form = OTPVerifyForm(request.POST or None)
    debug_code = None

    if request.method == "POST":
        action = request.POST.get("action", "verify")
        if action == "send":
            otp_limit = getattr(settings, "OTP_RATE_LIMIT_PER_HOUR", 5)
            if is_rate_limited(f"otp:{user.pk}", limit=otp_limit, window_seconds=3600):
                messages.error(request, "Too many OTP requests. Please try again later.")
            else:
                try:
                    _, raw_code = issue_phone_otp(
                        user=user,
                        purpose=PhoneVerificationOTP.Purpose.VERIFY_PHONE,
                        request=request,
                        created_ip=get_client_ip(request),
                    )
                    messages.success(request, f"Verification code sent to {user.phone}.")
                    if settings.DEBUG and getattr(settings, "OTP_DEBUG_SHOW_CODE", False):
                        debug_code = raw_code
                except OTPError as exc:
                    messages.warning(request, str(exc))
        elif form.is_valid():
            try:
                verify_phone_otp(
                    user=user,
                    raw_code=form.cleaned_data["code"],
                    purpose=PhoneVerificationOTP.Purpose.VERIFY_PHONE,
                    request=request,
                )
                messages.success(request, "Phone number verified.")
                return redirect("accounts:profile")
            except OTPError as exc:
                messages.error(request, str(exc))

    return render(
        request,
        "accounts/verify_phone.html",
        {"form": form, "debug_code": debug_code},
    )


@login_required
def profile_view(request):
    profile = getattr(request.user, "rider_profile", None)
    return render(request, "accounts/profile.html", {"profile": profile})


@admin_required
def rider_list_view(request):
    riders = (
        User.objects.filter(role=User.Role.RIDER)
        .select_related("rider_profile")
        .order_by("full_name")
    )
    query = (request.GET.get("q") or "").strip()
    status_filter = request.GET.get("status", "")
    if query:
        riders = riders.filter(full_name__icontains=query) | riders.filter(email__icontains=query)
    if status_filter == "online":
        riders = riders.filter(rider_profile__is_online=True)
    elif status_filter == "offline":
        riders = riders.filter(rider_profile__is_online=False)
    elif status_filter == "inactive":
        riders = riders.filter(is_active=False)

    return render(
        request,
        "accounts/rider_list.html",
        {"riders": riders, "query": query, "status_filter": status_filter},
    )


@admin_required
def rider_create_view(request):
    form = RiderCreateForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        with transaction.atomic():
            user = User.objects.create_user(
                email=d["email"],
                password=d["password"],
                full_name=d["full_name"],
                phone=d["phone"],
                role=User.Role.RIDER,
            )
            RiderProfile.objects.create(
                user=user,
                employee_code=d["employee_code"],
                vehicle_number=d["vehicle_number"],
                vehicle_type=d["vehicle_type"],
                license_number=d["license_number"],
                home_zone=d["home_zone"],
                emergency_contact_name=d["emergency_contact_name"],
                emergency_contact_phone=d["emergency_contact_phone"],
            )
            log_audit_event(
                action="RIDER_CREATED",
                actor=request.user,
                request=request,
                target_type="User",
                target_id=user.pk,
                description=f"Created rider {user.full_name} ({d['employee_code']}).",
            )
        messages.success(request, f"Rider '{user.full_name}' added successfully.")
        return redirect("accounts:rider_list")
    return render(request, "accounts/rider_form.html", {"form": form, "is_edit": False})


@admin_required
def rider_edit_view(request, pk: int):
    rider_user = get_object_or_404(User, pk=pk, role=User.Role.RIDER)
    profile, _ = RiderProfile.objects.get_or_create(
        user=rider_user,
        defaults={"employee_code": f"RF-{rider_user.pk:04d}"},
    )
    form = RiderEditForm(request.POST or None, instance=profile)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            profile = form.save()
            rider_user.full_name = form.cleaned_data["full_name"]
            rider_user.phone = form.cleaned_data["phone"]
            rider_user.is_active = form.cleaned_data["is_active"]
            rider_user.save(update_fields=["full_name", "phone", "is_active", "updated_at"])
            if not rider_user.is_active:
                stop_rider_session(
                    rider=rider_user,
                    end_reason=RiderSession.EndReason.ADMIN_CLOSED,
                    actor=request.user,
                    request=request,
                )
            log_audit_event(
                action="RIDER_UPDATED",
                actor=request.user,
                request=request,
                target_type="User",
                target_id=rider_user.pk,
                description=f"Updated rider {rider_user.email} (active={rider_user.is_active}).",
            )
        messages.success(request, "Rider profile updated.")
        return redirect("accounts:rider_list")
    return render(
        request,
        "accounts/rider_form.html",
        {"form": form, "is_edit": True, "rider_user": rider_user},
    )


@admin_required
def settings_view(request):
    org_settings = OrganizationSettings.get_solo()
    form = OrganizationSettingsForm(request.POST or None, instance=org_settings)
    if request.method == "POST" and form.is_valid():
        form.save()
        log_audit_event(
            action="SETTINGS_UPDATED",
            actor=request.user,
            request=request,
            target_type="OrganizationSettings",
            target_id=org_settings.pk,
            description="Updated organization operational settings.",
        )
        messages.success(request, "Organization settings saved.")
        return redirect("accounts:settings")
    return render(request, "accounts/settings.html", {"form": form, "org_settings": org_settings})
