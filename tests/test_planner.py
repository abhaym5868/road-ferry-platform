from django.test import SimpleTestCase, override_settings
from django.urls import Resolver404, resolve, reverse


@override_settings(OSRM_URL="", PHOTON_URL="")
class PlannerTests(SimpleTestCase):
    def test_planner_disabled_without_osrm(self):
        for path in ["/tracking/plan/", "/api/v1/tracking/places/", "/api/v1/tracking/route/"]:
            with self.subTest(path=path), self.assertRaises(Resolver404):
                resolve(path)
        self.assertEqual(reverse("tracking:live_map"), "/tracking/live-map/")
        self.assertEqual(reverse("tracking:route_playback", args=[1]), "/tracking/sessions/1/")
