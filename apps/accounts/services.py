"""Phone OTP generation, hashing, rate-limited verification, and SMS abstraction."""

from __future__ import annotations

import logging
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.db import transaction
from django.utils import timezone

from apps.audit.services import log_audit_event

from .models import PhoneVerificationOTP, User

logger = logging.getLogger("road_ferry.accounts")


class OTPError(Exception):
    """Raised when OTP issuance or verification fails validation."""


def generate_otp_code() -> str:
    return f"{secrets.randbelow(900000) + 100000}"


def dispatch_sms(phone: str, message: str) -> None:
    """Pluggable SMS transport. Fails closed when DEBUG is False without a real provider."""
    backend = getattr(settings, "SMS_BACKEND", "console").lower()
    if backend == "console":
        if not settings.DEBUG:
            raise OTPError("SMS delivery is not configured for this environment.")
        logger.info("[SMS-CONSOLE] to=%s body=%s", phone, message)
        return
    if not settings.DEBUG:
        raise OTPError(f"SMS backend '{backend}' is not configured.")
    logger.warning("SMS backend '%s' not configured; message to %s skipped.", backend, phone)


@transaction.atomic
def issue_phone_otp(
    *,
    user: User,
    purpose: str = PhoneVerificationOTP.Purpose.VERIFY_PHONE,
    request=None,
    created_ip: str | None = None,
) -> tuple[PhoneVerificationOTP, str]:
    now = timezone.now()
    cooldown = getattr(settings, "OTP_RESEND_COOLDOWN_SECONDS", 60)
    latest = (
        PhoneVerificationOTP.objects.filter(user=user, purpose=purpose, is_consumed=False)
        .order_by("-created_at")
        .first()
    )
    if latest and (now - latest.created_at).total_seconds() < cooldown:
        remaining = int(cooldown - (now - latest.created_at).total_seconds())
        raise OTPError(f"Please wait {remaining} seconds before requesting another code.")

    # Invalidate older unconsumed codes for this purpose
    PhoneVerificationOTP.objects.filter(user=user, purpose=purpose, is_consumed=False).update(
        is_consumed=True
    )

    raw_code = generate_otp_code()
    expires_at = now + timedelta(minutes=getattr(settings, "OTP_EXPIRY_MINUTES", 10))
    otp = PhoneVerificationOTP.objects.create(
        user=user,
        phone=user.phone,
        code_hash=make_password(raw_code),
        purpose=purpose,
        expires_at=expires_at,
        max_attempts=getattr(settings, "OTP_MAX_ATTEMPTS", 5),
        created_ip=created_ip,
    )
    dispatch_sms(
        user.phone,
        f"Your Road Ferry verification code is {raw_code}. Expires in {settings.OTP_EXPIRY_MINUTES} minutes.",
    )
    log_audit_event(
        action="OTP_ISSUED",
        actor=user,
        request=request,
        target_type="User",
        target_id=user.pk,
        description=f"Issued {purpose} OTP for {user.phone}.",
    )
    return otp, raw_code


@transaction.atomic
def verify_phone_otp(
    *,
    user: User,
    raw_code: str,
    purpose: str = PhoneVerificationOTP.Purpose.VERIFY_PHONE,
    request=None,
) -> bool:
    code = (raw_code or "").strip()
    if not code.isdigit() or len(code) != 6:
        raise OTPError("Enter a valid 6-digit verification code.")

    otp = (
        PhoneVerificationOTP.objects.select_for_update()
        .filter(user=user, purpose=purpose, is_consumed=False)
        .order_by("-created_at")
        .first()
    )
    if otp is None:
        raise OTPError("No active verification code found. Please request a new code.")
    if otp.is_expired:
        otp.is_consumed = True
        otp.save(update_fields=["is_consumed", "updated_at"])
        raise OTPError("Verification code has expired. Please request a new code.")
    if otp.attempts_exhausted:
        otp.is_consumed = True
        otp.save(update_fields=["is_consumed", "updated_at"])
        raise OTPError("Maximum verification attempts reached. Please request a new code.")

    otp.attempts += 1
    if not check_password(code, otp.code_hash):
        if otp.attempts >= otp.max_attempts:
            otp.is_consumed = True
        otp.save(update_fields=["attempts", "is_consumed", "updated_at"])
        log_audit_event(
            action="OTP_FAILED",
            actor=user,
            request=request,
            target_type="User",
            target_id=user.pk,
            description=f"Failed {purpose} OTP attempt ({otp.attempts}/{otp.max_attempts}).",
        )
        raise OTPError("Invalid verification code.")

    now = timezone.now()
    otp.is_consumed = True
    otp.verified_at = now
    otp.save(update_fields=["attempts", "is_consumed", "verified_at", "updated_at"])

    if purpose == PhoneVerificationOTP.Purpose.VERIFY_PHONE:
        user.phone_verified = True
        user.phone_verified_at = now
        user.save(update_fields=["phone_verified", "phone_verified_at", "updated_at"])

    log_audit_event(
        action="OTP_VERIFIED",
        actor=user,
        request=request,
        target_type="User",
        target_id=user.pk,
        description=f"Verified {purpose} OTP for {user.phone}.",
    )
    return True
