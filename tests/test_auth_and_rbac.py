"""Authentication, phone OTP, rate limiting, RBAC, and logout-stops-GPS tests."""

from datetime import timedelta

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
        self.assertTrue(AuditEvent.objects.filter(action="LOGIN_SUCCESS", actor=self.admin).exists())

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

    def test_phone_otp_hashed_verified_and_expiry_enforced(self):
        otp, raw_code = issue_phone_otp(user=self.rider)
        self.assertNotEqual(otp.code_hash, raw_code)
        self.assertFalse(self.rider.phone_verified)

        # Wrong code fails
        with self.assertRaises(OTPError):
            verify_phone_otp(user=self.rider, raw_code="000000")

        # Valid code succeeds
        self.assertTrue(verify_phone_otp(user=self.rider, raw_code=raw_code))
        self.rider.refresh_from_db()
        self.assertTrue(self.rider.phone_verified)

        # Expired OTP rejected
        expired_otp, exp_code = issue_phone_otp(user=self.admin)
        PhoneVerificationOTP.objects.filter(pk=expired_otp.pk).update(
            expires_at=timezone.now() - timedelta(minutes=1)
        )
        with self.assertRaises(OTPError):
            verify_phone_otp(user=self.admin, raw_code=exp_code)

    def test_password_reset_page_accessible(self):
        resp = self.client.get(reverse("accounts:password_reset"))
        self.assertEqual(resp.status_code, 200)
        resp_post = self.client.post(
            reverse("accounts:password_reset"),
            {"email": "rider1@roadferry.test"},
            follow=True,
        )
        self.assertEqual(resp_post.status_code, 200)

    def test_login_page_shows_signup_link_and_signup_creates_rider_only(self):
        login_resp = self.client.get(reverse("accounts:login"))
        self.assertContains(login_resp, reverse("accounts:signup"))
        self.assertContains(login_resp, "Sign up")

        signup_get = self.client.get(reverse("accounts:signup"))
        self.assertEqual(signup_get.status_code, 200)

        # Even if a client attempts to inject admin/staff flags, self-signup MUST stay RIDER
        resp = self.client.post(
            reverse("accounts:signup"),
            {
                "full_name": "New Field Rider",
                "email": "newrider@roadferry.test",
                "phone": "+919900000099",
                "vehicle_type": "Tata Ace",
                "vehicle_number": "gj05ab1234",
                "password1": "StrongSignupPass!2026",
                "password2": "StrongSignupPass!2026",
                "role": "ADMIN",
                "is_staff": "true",
                "is_superuser": "true",
            },
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        new_user = User.objects.get(email="newrider@roadferry.test")
        self.assertEqual(new_user.role, User.Role.RIDER)
        self.assertFalse(new_user.is_staff)
        self.assertFalse(new_user.is_superuser)
        self.assertFalse(new_user.phone_verified)
        self.assertTrue(RiderProfile.objects.filter(user=new_user, vehicle_number="GJ05AB1234").exists())
        self.assertTrue(AuditEvent.objects.filter(action="SIGNUP_SUCCESS", actor=new_user).exists())

    def test_signup_rejects_duplicate_email_and_mismatched_passwords(self):
        dup = self.client.post(
            reverse("accounts:signup"),
            {
                "full_name": "Dup Rider",
                "email": "rider1@roadferry.test",
                "phone": "+919900000088",
                "password1": "StrongSignupPass!2026",
                "password2": "MismatchPass!2026",
            },
        )
        self.assertEqual(dup.status_code, 200)
        self.assertContains(dup, "already exists")
        self.assertContains(dup, "do not match")
