import secrets

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters

from apps.audit.services import log_audit_event
from apps.core.permissions import admin_required
from apps.core.rate_limit import get_client_ip, is_rate_limited
from apps.tracking.models import RiderSession
from apps.tracking.services import stop_rider_session

from .forms import (
    EmailLoginForm,
    FirstLoginPasswordForm,
    OrganizationSettingsForm,
    OTPVerifyForm,
    ProfileForm,
    RiderCreateForm,
    RiderEditForm,
)
from .models import OrganizationSettings, PhoneVerificationOTP, RiderProfile, User
from .services import OTPError, issue_phone_otp, verify_phone_otp


def login_view(request):
    if request.user.is_authenticated:
        if request.user.must_change_password:
            return redirect("accounts:change_temporary_password")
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
            if user.must_change_password:
                return redirect("accounts:change_temporary_password")
            next_url = request.GET.get("next") or request.POST.get("next")
            if next_url and url_has_allowed_host_and_scheme(
                next_url, allowed_hosts={request.get_host()}
            ):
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
        code = f"RF-EMP-{secrets.token_hex(3).upper()}"
        if not RiderProfile.objects.filter(employee_code=code).exists():
            return code
    return f"RF-EMP-{secrets.token_hex(5).upper()}"


def signup_view(request):
    """Keep the legacy URL but direct account requests to an administrator."""
    messages.info(request, "Employee accounts are created by an administrator.")
    return redirect("accounts:login")


@login_required
@sensitive_post_parameters("new_password1", "new_password2")
def change_temporary_password_view(request):
    if not request.user.must_change_password:
        return redirect("dashboard:home")

    form = FirstLoginPasswordForm(
        request.POST or None,
        user=request.user,
    )
    if request.method == "POST" and form.is_valid():
        request.user.set_password(form.cleaned_data["new_password1"])
        request.user.must_change_password = False
        request.user.save(update_fields=["password", "must_change_password", "updated_at"])
        update_session_auth_hash(request, request.user)
        log_audit_event(
            action="TEMPORARY_PASSWORD_CHANGED",
            actor=request.user,
            request=request,
            target_type="User",
            target_id=request.user.pk,
            description="Employee changed their temporary password.",
        )
        messages.success(request, "Your password has been updated.")
        return redirect("dashboard:home")

    return render(request, "accounts/change_temporary_password.html", {"form": form})


@admin_required
def employee_created_view(request):
    credentials = request.session.pop("employee_credentials_once", None)
    if not credentials:
        return redirect("accounts:rider_list")

    response = render(
        request,
        "accounts/employee_created.html",
        {"credentials": credentials},
    )
    response["Cache-Control"] = "no-store, private"
    return response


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
    user = request.user
    form = ProfileForm(request.POST if request.method == "POST" else None, instance=user)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            if "phone" in form.changed_data:
                user.phone_verified = False
                user.phone_verified_at = None
                user.otps.filter(is_consumed=False).update(is_consumed=True)
            user.save(
                update_fields=[
                    "full_name",
                    "phone",
                    "phone_verified",
                    "phone_verified_at",
                    "updated_at",
                ]
            )
            log_audit_event(
                action="PROFILE_UPDATED", request=request, target_type="User", target_id=user.pk
            )
        messages.success(request, "Your profile has been updated.")
        return redirect("accounts:profile")
    return render(
        request,
        "accounts/profile.html",
        {
            "profile": getattr(user, "rider_profile", None),
            "form": form,
        },
    )


@admin_required
@never_cache
@sensitive_post_parameters("new_password1", "new_password2")
def employee_password(request, pk):
    employee = get_object_or_404(
        User, pk=pk, role=User.Role.RIDER, is_superuser=False, is_staff=False
    )
    form = FirstLoginPasswordForm(request.POST if request.method == "POST" else None, user=employee)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            stop_rider_session(
                rider=employee,
                actor=request.user,
                request=request,
                end_reason=RiderSession.EndReason.ADMIN_CLOSED,
            )
            employee.set_password(form.cleaned_data["new_password1"])
            employee.must_change_password = True
            employee.save(update_fields=["password", "must_change_password", "updated_at"])
            log_audit_event(
                action="EMPLOYEE_PASSWORD_RESET",
                request=request,
                target_type="User",
                target_id=employee.pk,
            )
        messages.success(
            request, "Temporary password saved. The employee must change it at sign-in."
        )
        return redirect("accounts:rider_list")
    return render(request, "accounts/employee_password.html", {"employee": employee, "form": form})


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
        employee_code = d["employee_code"] or _generate_rider_employee_code()
        temporary_password = secrets.token_urlsafe(18)
        with transaction.atomic():
            user = User.objects.create_user(
                email=d["email"],
                password=temporary_password,
                full_name=d["full_name"],
                phone=d["phone"],
                role=User.Role.RIDER,
                must_change_password=True,
            )
            RiderProfile.objects.create(
                user=user,
                employee_code=employee_code,
                department=d["department"],
                designation=d["designation"],
                reporting_manager=d["reporting_manager"],
                home_zone=d["home_zone"],
                notes=d["notes"],
            )
            log_audit_event(
                action="EMPLOYEE_CREATED",
                actor=request.user,
                request=request,
                target_type="User",
                target_id=user.pk,
                description=f"Created employee {user.full_name} ({employee_code}).",
            )
        request.session["employee_credentials_once"] = {
            "full_name": user.full_name,
            "email": user.email,
            "employee_code": employee_code,
            "temporary_password": temporary_password,
        }
        return redirect("accounts:employee_created")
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
            if rider_user.phone != form.cleaned_data["phone"]:
                rider_user.phone_verified = False
                rider_user.phone_verified_at = None
                rider_user.otps.filter(is_consumed=False).update(is_consumed=True)
            rider_user.phone = form.cleaned_data["phone"]
            rider_user.is_active = form.cleaned_data["is_active"]
            rider_user.save(
                update_fields=[
                    "full_name",
                    "phone",
                    "phone_verified",
                    "phone_verified_at",
                    "is_active",
                    "updated_at",
                ]
            )
            if not rider_user.is_active:
                stop_rider_session(
                    rider=rider_user,
                    end_reason=RiderSession.EndReason.ADMIN_CLOSED,
                    actor=request.user,
                    request=request,
                )
            log_audit_event(
                action="EMPLOYEE_UPDATED",
                actor=request.user,
                request=request,
                target_type="User",
                target_id=rider_user.pk,
                description=f"Updated rider {rider_user.email} (active={rider_user.is_active}).",
            )
        messages.success(request, "Employee profile updated.")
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
