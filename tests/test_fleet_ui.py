from django.test import TestCase

from apps.accounts.models import RiderProfile, User


class FleetTests(TestCase):
    def setUp(self):
        self.rider = User.objects.create_user(
            email="r@example.test", role="RIDER", phone="+919000000001"
        )
        RiderProfile.objects.create(user=self.rider, employee_code="DEMO", vehicle_type="Tata Ace")
        self.staff = User.objects.create_user(
            email="d@example.test", role="ADMIN", phone="+919000000002"
        )

    def test_live_visibility_and_stop(self):
        self.client.force_login(self.rider)
        url = "/api/v1/tracking/"
        self.assertEqual(self.client.get(url + "live/").status_code, 403)
        self.assertEqual(self.client.get("/tracking/live-map/").status_code, 403)
        for invalid in ("false", None, False):
            self.assertEqual(
                self.client.post(
                    url + "session/start/",
                    {"consent_granted": invalid},
                    content_type="application/json",
                ).status_code,
                400,
            )
        self.assertEqual(
            self.client.post(
                url + "session/start/", {"consent_granted": True}, content_type="application/json"
            ).status_code,
            201,
        )
        self.client.force_login(self.staff)
        response = self.client.get(url + "live/")
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(response.json()["riders"][0]["vehicle_type"], "Tata Ace")
        self.assertTrue(response.json()["riders"][0]["is_stale"])
        self.client.force_login(self.rider)
        self.client.post(url + "session/stop/", {}, content_type="application/json")
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(url + "live/").json()["count"], 0)
