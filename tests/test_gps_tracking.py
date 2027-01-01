"""GPS session start/stop, active-session enforcement, noise safeguards, and route authorization."""

import json
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import RiderProfile, User
from apps.tracking.models import RiderLocation, RiderSession
from apps.tracking.services import (
    TrackingError,
    haversine_meters,
    ingest_location_ping,
    start_rider_session,
    stop_rider_session,
)


class GPSTrackingTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            email="admin@roadferry.test",
            password="StrongAdminPassword!1",
            full_name="Ops Admin",
            phone="+919920000001",
        )
        self.rider_a = User.objects.create_user(
            email="ridera@roadferry.test",
            password="StrongRiderPassword!1",
            full_name="Rider Alpha",
            phone="+919920000002",
            role=User.Role.RIDER,
        )
        self.rider_b = User.objects.create_user(
            email="riderb@roadferry.test",
            password="StrongRiderPassword!1",
            full_name="Rider Beta",
            phone="+919920000003",
            role=User.Role.RIDER,
        )
        RiderProfile.objects.create(user=self.rider_a, employee_code="RF-TA1")
        RiderProfile.objects.create(user=self.rider_b, employee_code="RF-TB1")

    def test_consent_required_to_start_session(self):
        with self.assertRaises(TrackingError):
            start_rider_session(rider=self.rider_a, consent_granted=False)

        self.client.force_login(self.rider_a)
        resp = self.client.post(
            "/api/v1/tracking/session/start/",
            data=json.dumps({"consent_granted": False}),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 400)

    def test_ping_rejected_when_no_active_session(self):
        self.client.force_login(self.rider_a)
        resp = self.client.post(
            "/api/v1/tracking/ping/",
            data=json.dumps(
                {
                    "latitude": 19.0760,
                    "longitude": 72.8777,
                    "accuracy_m": 10.0,
                    "recorded_at": timezone.now().isoformat(),
                    "client_ping_id": "offline-ping-1",
                }
            ),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 409)
        self.assertEqual(RiderLocation.objects.count(), 0)

    def test_duplicate_noise_stale_and_distance_safeguards(self):
        session = start_rider_session(rider=self.rider_a, consent_granted=True)
        now = timezone.now()
        t0 = now - timedelta(seconds=60)
        t1 = now - timedelta(seconds=30)
        t2 = now - timedelta(seconds=20)
        t3 = now - timedelta(seconds=10)

        # Point 1: accepted start
        r1 = ingest_location_ping(
            rider=self.rider_a,
            latitude=19.076000,
            longitude=72.877700,
            accuracy_m=12.0,
            recorded_at=t0,
            client_ping_id="p1",
        )
        self.assertTrue(r1.stored)
        self.assertTrue(r1.accepted)

        # Duplicate ping ignored idempotently
        r_dup = ingest_location_ping(
            rider=self.rider_a,
            latitude=19.076000,
            longitude=72.877700,
            accuracy_m=12.0,
            recorded_at=t0,
            client_ping_id="p1",
        )
        self.assertFalse(r_dup.stored)
        self.assertTrue(r_dup.duplicate)
        self.assertEqual(r_dup.filter_reason, RiderLocation.FilterReason.DUPLICATE)

        # Low accuracy rejected
        r_acc = ingest_location_ping(
            rider=self.rider_a,
            latitude=19.077000,
            longitude=72.878000,
            accuracy_m=500.0,
            recorded_at=t1,
            client_ping_id="p-low-acc",
        )
        self.assertFalse(r_acc.accepted)
        self.assertEqual(r_acc.filter_reason, RiderLocation.FilterReason.LOW_ACCURACY)

        # Stale timestamp rejected
        r_stale = ingest_location_ping(
            rider=self.rider_a,
            latitude=19.077000,
            longitude=72.878000,
            accuracy_m=10.0,
            recorded_at=now - timedelta(minutes=10),
            client_ping_id="p-stale",
        )
        self.assertFalse(r_stale.accepted)
        self.assertEqual(r_stale.filter_reason, RiderLocation.FilterReason.STALE)

        # Unrealistic teleport / speed jump rejected
        r_jump = ingest_location_ping(
            rider=self.rider_a,
            latitude=28.613900,
            longitude=77.209000,
            accuracy_m=10.0,
            recorded_at=t2,
            client_ping_id="p-jump",
        )
        self.assertFalse(r_jump.accepted)
        self.assertEqual(r_jump.filter_reason, RiderLocation.FilterReason.SPEED_JUMP)

        # Valid move (~500m in 50s => ~36 km/h) accepted and distance computed
        r2 = ingest_location_ping(
            rider=self.rider_a,
            latitude=19.080500,
            longitude=72.877700,
            accuracy_m=15.0,
            recorded_at=t3,
            client_ping_id="p2",
        )
        self.assertTrue(r2.accepted)
        expected_km = haversine_meters(19.076000, 72.877700, 19.080500, 72.877700) / 1000.0
        session.refresh_from_db()
        self.assertAlmostEqual(float(session.total_distance_km), expected_km, delta=0.01)
        self.assertEqual(session.accepted_points_count, 2)
        self.assertEqual(session.rejected_points_count, 3)

        # Stopping session prevents further collection
        stop_rider_session(rider=self.rider_a, end_reason=RiderSession.EndReason.RIDER_OFFLINE)
        with self.assertRaises(TrackingError):
            ingest_location_ping(
                rider=self.rider_a,
                latitude=19.082000,
                longitude=72.877700,
                accuracy_m=10.0,
                recorded_at=timezone.now(),
                client_ping_id="p-after-stop",
            )

    def test_route_history_authorization(self):
        session_a = start_rider_session(rider=self.rider_a, consent_granted=True)
        # Rider B cannot view Rider A's route
        self.client.force_login(self.rider_b)
        self.assertEqual(
            self.client.get(f"/api/v1/tracking/sessions/{session_a.pk}/route/").status_code, 403
        )
        self.assertEqual(self.client.get(f"/tracking/sessions/{session_a.pk}/").status_code, 403)
        # Rider A can view own route
        self.client.force_login(self.rider_a)
        self.assertEqual(
            self.client.get(f"/api/v1/tracking/sessions/{session_a.pk}/route/").status_code, 200
        )
        # Admin can view any route and live feed
        self.client.force_login(self.admin)
        self.assertEqual(
            self.client.get(f"/api/v1/tracking/sessions/{session_a.pk}/route/").status_code, 200
        )
        live = self.client.get("/api/v1/tracking/live/")
        self.assertEqual(live.status_code, 200)
        self.assertEqual(live.json()["count"], 1)

    def test_offline_replay_turn_stop_return_gap_and_access(self):
        session = start_rider_session(rider=self.rider_a, consent_granted=True)
        start = timezone.now() - timedelta(minutes=12)
        RiderSession.objects.filter(pk=session.pk).update(started_at=start)

        def ping(second, north, east):
            return ingest_location_ping(
                rider=self.rider_a,
                session_id=session.pk,
                recorded_at=start + timedelta(seconds=second),
                latitude=19.076 + north * 0.0001,
                longitude=72.877 + east * 0.0001,
                accuracy_m=5,
                speed_mps=0 if second == 21 else 4,
                heading_deg=90,
                client_ping_id=f"fix-{second}",
            )

        self.assertFalse(ping(-1, 0, 0).accepted)
        for t, x, y in [(0, 0, 0), (3, 1, 0), (6, 1, 1)]:
            self.assertTrue(ping(t, x, y).accepted)
        self.assertTrue(ping(6, 1, 1).duplicate)
        self.assertFalse(ping(21, 1, 1).accepted)
        self.assertFalse(ping(9, 1, 0).accepted)
        self.assertTrue(ping(24, 1, 0).accepted)
        self.assertTrue(ping(27, 0, 0).accepted)
        after_gap = ping(200, 12, 8)
        self.assertTrue(after_gap.accepted)
        self.assertEqual(after_gap.location.segment_distance_m, 0)
        session.refresh_from_db()
        self.assertAlmostEqual(float(session.total_distance_km), 0.043, delta=0.003)
        url = f"/api/v1/tracking/sessions/{session.pk}/route/?samples=true"
        self.client.force_login(self.rider_b)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.rider_a)
        response = self.client.get(url)
        self.assertIn("no-store", response["Cache-Control"])
        samples = response.json()["points"]
        self.assertEqual(len(samples), 7)
        self.assertFalse(samples[3]["is_accepted"])
        self.assertEqual(samples[3]["recorded_at"], (start + timedelta(seconds=21)).isoformat())
        self.assertEqual(
            self.client.get(url + "&after_id=" + str(samples[-2]["id"])).json()["points"],
            samples[-1:],
        )
        self.assertEqual(self.client.get(url + "&after_id=bad").status_code, 400)
        self.assertEqual(self.client.get("/api/v1/tracking/live/").status_code, 403)
        self.client.force_login(self.admin)
        live = self.client.get("/api/v1/tracking/live/").json()["riders"][0]
        directory = self.client.get("/api/v1/tracking/live/?directory=true").json()
        self.assertEqual(directory["offline"], [self.rider_b.full_name])
        self.assertEqual(live["heading_deg"], 90)
        self.assertTrue(live["is_stale"])
        self.assertContains(self.client.get("/tracking/sessions/?employee=Alpha"), "Rider Alpha")
        self.assertNotContains(self.client.get("/tracking/sessions/?day=2001-01-01"), "Rider Alpha")
