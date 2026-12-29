from django.urls import path

from . import api_views

urlpatterns = [
    path("me/", api_views.MeAPIView.as_view(), name="api_me"),
    path("otp/request/", api_views.RequestPhoneOTPAPIView.as_view(), name="api_otp_request"),
    path("otp/verify/", api_views.VerifyPhoneOTPAPIView.as_view(), name="api_otp_verify"),
]
