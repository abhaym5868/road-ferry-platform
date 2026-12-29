from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.core.rate_limit import get_client_ip

from .models import PhoneVerificationOTP
from .services import OTPError, issue_phone_otp, verify_phone_otp


class MeAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        user = request.user
        profile = getattr(user, "rider_profile", None)
        return Response(
            {
                "id": user.pk,
                "email": user.email,
                "full_name": user.full_name,
                "phone": user.phone,
                "role": user.role,
                "phone_verified": user.phone_verified,
                "rider_profile": (
                    {
                        "employee_code": profile.employee_code,
                        "vehicle_number": profile.vehicle_number,
                        "vehicle_type": profile.vehicle_type,
                        "home_zone": profile.home_zone,
                        "is_online": profile.is_online,
                    }
                    if profile
                    else None
                ),
            }
        )


class RequestPhoneOTPAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "otp"

    def post(self, request):
        try:
            otp, raw_code = issue_phone_otp(
                user=request.user,
                purpose=PhoneVerificationOTP.Purpose.VERIFY_PHONE,
                request=request,
                created_ip=get_client_ip(request),
            )
        except OTPError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        payload = {"detail": "Verification code sent.", "expires_at": otp.expires_at.isoformat()}
        from django.conf import settings

        if settings.DEBUG and getattr(settings, "OTP_DEBUG_SHOW_CODE", False):
            payload["debug_code"] = raw_code
        return Response(payload, status=status.HTTP_200_OK)


class VerifyPhoneOTPAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"

    def post(self, request):
        code = request.data.get("code", "")
        try:
            verify_phone_otp(
                user=request.user,
                raw_code=str(code),
                purpose=PhoneVerificationOTP.Purpose.VERIFY_PHONE,
                request=request,
            )
        except OTPError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"detail": "Phone number verified successfully.", "phone_verified": True})
