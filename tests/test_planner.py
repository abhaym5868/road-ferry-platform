from django.test import TestCase, override_settings
from django.urls import reverse

from apps.accounts.models import User


@override_settings(OSRM_URL="", PHOTON_URL="")
class PlannerTests(TestCase):
    def test_rider_planner_without_providers(self):
        rider = User.objects.create_user(
            email="planner@example.com",
            phone="+919920000099", full_name="Planner Rider", role=User.Role.RIDER
        )
        self.client.force_login(rider)
        response = self.client.get(reverse("tracking:planner"))
        self.assertContains(response, 'id="plan-map"')
        self.assertContains(response, 'id="rf-map-config"')
        response = self.client.post(
            "/api/v1/tracking/route/",
            {"points": [[72.8, 21.1], [72.9, 21.2]]},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 503)
