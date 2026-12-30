"""Authentication, phone OTP, rate limiting, RBAC, and logout-stops-GPS tests."""

from datetime import timedelta
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import PhoneVerificationOTP, RiderProfile, User
from apps.accounts.services import OTPError, issue_phone_otp, verify_phone_otp
from apps.audit.models import AuditEvent
from apps.tracking.models import RiderSession
from apps.tracking.services import start_rider_session


class AuthAndRBACTests(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = User.objects.create_superuser(
            email="admin@roadferry.test",
            password="StrongAdminPassword!1",
            full_name="Ops Admin",
            phone="+919900000001",
        )
        self.rider = User.objects.create_user(
            email="rider1@roadferry.test",
            password="StrongRiderPassword!1",
            full_name="Field Rider One",
            phone="+919900000002",
            role=User.Role.RIDER,
        )
        RiderProfile.objects.create(user=self.rider, employee_code="RF-001")

    def test_admin_login_and_dashboard(self):
        resp = self.client.post(
            reverse("accounts:login"),
            {"email": "admin@roadferry.test", "password": "StrongAdminPassword!1"},
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Operations Dashboard")
        self.assertTrue(
            AuditEvent.objects.filter(action="LOGIN_SUCCESS", actor=self.admin).exists()
        )

    def test_invalid_login_logs_audit_event(self):
        resp = self.client.post(
            reverse("accounts:login"),
            {"email": "rider1@roadferry.test", "password": "WrongPassword!"},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Invalid email or password")
        self.assertTrue(AuditEvent.objects.filter(action="LOGIN_FAILED").exists())

    @override_settings(AUTH_RATE_LIMIT_PER_MINUTE=2)
    def test_login_rate_limiting(self):
        url = reverse("accounts:login")
        for _ in range(2):
            self.client.post(url, {"email": "rider1@roadferry.test", "password": "wrong"})
        resp = self.client.post(url, {"email": "rider1@roadferry.test", "password": "wrong"})
        self.assertEqual(resp.status_code, 429)

    def test_logout_automatically_stops_active_rider_session(self):
        self.client.force_login(self.rider)
        session = start_rider_session(rider=self.rider, consent_granted=True)
        self.assertEqual(session.status, RiderSession.Status.ACTIVE)

        resp = self.client.post(reverse("accounts:logout"))
        self.assertRedirects(resp, reverse("accounts:login"))

        session.refresh_from_db()
        self.assertEqual(session.status, RiderSession.Status.COMPLETED)
        self.assertEqual(session.end_reason, RiderSession.EndReason.LOGOUT)
        self.assertIsNotNone(session.ended_at)
        self.rider.rider_profile.refresh_from_db()
        self.assertFalse(self.rider.rider_profile.is_online)

    def test_rider_blocked_from_admin_only_views_and_apis(self):
        self.client.force_login(self.rider)
        for url_name in (
            "accounts:rider_list",
            "accounts:settings",
            "tracking:live_map",
            "dashboard:reports",
            "audit:list",
        ):
            resp = self.client.get(reverse(url_name))
            self.assertEqual(resp.status_code, 403, f"Expected 403 for rider on {url_name}")

        api_resp = self.client.get("/api/v1/tracking/live/")
        self.assertEqual(api_resp.status_code, 403)

    def test_admin_blocked_from_rider_only_gps_console(self):
        self.client.force_login(self.admin)
        resp = self.client.get(reverse("tracking:rider_console"))
        self.assertEqual(resp.status_code, 403)

    @patch("apps.accounts.services.dispatch_sms")
    def test_phone_otp_hashed_verified_and_expiry_enforced(self, mock_dispatch_sms):
        otp, raw_code = issue_phone_otp(user=self.rider)
        self.assertNotEqual(otp.code_hash, raw_code)
        self.assertFalse(self.rider.phone_verified)
        self.assertEqual(mock_dispatch_sms.call_count, 1)

        # Wrong code fails
        with self.assertRaises(OTPError):
            verify_phone_otp(user=self.rider, raw_code="000000")

        # Valid code succeeds
        self.assertTrue(verify_phone_otp(user=self.rider, raw_code=raw_code))
        self.rider.refresh_from_db()
        self.assertTrue(self.rider.phone_verified)

        # Expired OTP rejected
        expired_otp, exp_code = issue_phone_otp(user=self.admin)
        self.assertEqual(mock_dispatch_sms.call_count, 2)
        PhoneVerificationOTP.objects.filter(pk=expired_otp.pk).update(
            expires_at=timezone.now() - timedelta(minutes=1)
        )
        with self.assertRaises(OTPError):
            verify_phone_otp(user=self.admin, raw_code=exp_code)

    @override_settings(DEBUG=False, SMS_BACKEND="console")
    def test_phone_otp_fails_closed_with_console_sms_when_debug_false(self):
        with (
            self.assertNoLogs("road_ferry.accounts", level="INFO"),
            self.assertRaises(OTPError),
        ):
            issue_phone_otp(user=self.rider)
        self.assertFalse(PhoneVerificationOTP.objects.filter(user=self.rider).exists())
        self.assertFalse(AuditEvent.objects.filter(action="OTP_ISSUED", actor=self.rider).exists())

    def test_password_reset_page_accessible(self):
        resp = self.client.get(reverse("accounts:password_reset"))
        self.assertEqual(resp.status_code, 200)
        resp_post = self.client.post(
            reverse("accounts:password_reset"),
            {"email": "rider1@roadferry.test"},
            follow=True,
        )
        self.assertEqual(resp_post.status_code, 200)

    def test_public_signup_is_disabled(self):
        login_resp = self.client.get(reverse("accounts:login"))
        resp = self.client.post(
            reverse("accounts:signup"),
            {
                "full_name": "New Field Rider",
                "email": "newrider@roadferry.test",
                "phone": "+919900000099",
                "role": "ADMIN",
                "is_staff": "true",
                "is_superuser": "true",
            },
            follow=True,
        )
        self.assertNotContains(login_resp, "Sign up")
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Employee accounts are created by an administrator")
        self.assertFalse(User.objects.filter(email="newrider@roadferry.test").exists())

    def test_admin_provisions_employee_and_forces_temporary_password_change(self):
        self.client.force_login(self.admin)
        create_response = self.client.post(
            reverse("accounts:rider_create"),
            {
                "full_name": "New Field Employee",
                "email": "newemployee@roadferry.test",
                "phone": "+919900000099",
                "department": "Marketing",
                "designation": "Field Executive",
                "reporting_manager": str(self.admin.pk),
                "home_zone": "Ahmedabad",
            },
        )
        self.assertRedirects(
            create_response,
            reverse("accounts:employee_created"),
            fetch_redirect_response=False,
        )

        credentials_response = self.client.get(reverse("accounts:employee_created"))
        self.assertEqual(credentials_response.status_code, 200)
        self.assertIn("no-store", credentials_response["Cache-Control"])
        credentials = credentials_response.context["credentials"]
        self.assertRegex(credentials["employee_code"], r"^RF-EMP-[A-F0-9]+$")
        self.assertContains(credentials_response, credentials["temporary_password"])

        employee = User.objects.get(email="newemployee@roadferry.test")
        profile = employee.rider_profile
        self.assertEqual(employee.role, User.Role.RIDER)
        self.assertFalse(employee.is_staff)
        self.assertTrue(employee.must_change_password)
        self.assertTrue(employee.check_password(credentials["temporary_password"]))
        self.assertNotEqual(employee.password, credentials["temporary_password"])
        self.assertEqual(profile.department, "Marketing")
        self.assertEqual(profile.designation, "Field Executive")
        self.assertEqual(profile.reporting_manager, self.admin)
        self.assertTrue(
            AuditEvent.objects.filter(action="EMPLOYEE_CREATED", actor=self.admin).exists()
        )

        expired_credentials_response = self.client.get(reverse("accounts:employee_created"))
        self.assertRedirects(expired_credentials_response, reverse("accounts:rider_list"))
        self.assertNotIn("employee_credentials_once", self.client.session)

        self.client.logout()
        login_response = self.client.post(
            reverse("accounts:login"),
            {"email": employee.email, "password": credentials["temporary_password"]},
        )
        self.assertRedirects(
            login_response,
            reverse("accounts:change_temporary_password"),
            fetch_redirect_response=False,
        )
        blocked_dashboard = self.client.get(reverse("dashboard:home"))
        self.assertRedirects(
            blocked_dashboard,
            reverse("accounts:change_temporary_password"),
            fetch_redirect_response=False,
        )
        blocked_api = self.client.get("/api/v1/tracking/live/")
        self.assertEqual(blocked_api.status_code, 403)
        self.assertEqual(blocked_api.json()["code"], "PASSWORD_CHANGE_REQUIRED")

        change_response = self.client.post(
            reverse("accounts:change_temporary_password"),
            {
                "new_password1": "DifferentEmployeePassword!2026",
                "new_password2": "DifferentEmployeePassword!2026",
            },
            follow=True,
        )
        self.assertEqual(change_response.status_code, 200)
        self.assertEqual(
            change_response.redirect_chain,
            [(reverse("dashboard:home"), 302)],
        )
        employee.refresh_from_db()
        self.assertFalse(employee.must_change_password)
        self.assertTrue(employee.check_password("DifferentEmployeePassword!2026"))
