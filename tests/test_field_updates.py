from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import RiderProfile, User
from apps.audit.models import AuditEvent, Notification
from apps.clients.models import Client
from apps.leads.models import Lead
from apps.tracking.services import get_active_session, ingest_location_ping, start_rider_session


class FieldUpdateTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            email="manager@example.test", full_name="Manager", phone="+911111111111"
        )
        self.person = User.objects.create_user(
            email="sales@example.test",
            full_name="Sales",
            phone="+912222222222",
            phone_verified=True,
        )
        self.other = User.objects.create_user(
            email="field@example.test", full_name="Field", phone="+913333333333"
        )
        RiderProfile.objects.create(user=self.person, employee_code="E01")
        self.data = {
            "lead-title": "Plant gate",
            "lead-source": "FIELD_VISIT",
            "lead-status": "NEW",
            "lead-priority": "HIGH",
            "lead-assigned_to": self.person.pk,
            "lead-destination_lat": "21.170000",
            "lead-destination_lng": "72.830000",
        }
        self.client.force_login(self.admin)

    def create_lead(self):
        response = self.client.post(reverse("leads:create"), self.data)
        self.assertEqual(response.status_code, 302)
        return Lead.objects.get(title="Plant gate")

    def test_permissions_profile_and_client(self):
        org = Client.objects.create(
            company_name="Plant", created_by=self.person, assigned_rider=self.person
        )
        path = reverse("clients:edit", args=[org.pk])
        self.assertEqual(self.client.get(path).status_code, 200)
        self.client.force_login(self.person)
        self.assertEqual(self.client.post(path, {}).status_code, 403)
        for page in [reverse("clients:list"), reverse("clients:detail", args=[org.pk])]:
            self.assertNotContains(self.client.get(page), path)
        response = self.client.post(
            reverse("accounts:profile"),
            {
                "full_name": "New Name",
                "phone": "+914444444444",
                "role": "ADMIN",
                "email": self.admin.email,
            },
        )
        self.assertEqual(response.status_code, 302)
        self.person.refresh_from_db()
        self.assertEqual(self.person.full_name, "New Name")
        self.assertFalse(self.person.phone_verified)
        self.assertFalse(self.person.is_admin_role)
        self.assertNotEqual(self.person.email, self.admin.email)

    def test_reset(self):
        start_rider_session(rider=self.person, consent_granted=True)
        path = reverse("accounts:employee_password", args=[self.person.pk])
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(path, {}).status_code, 403)
        self.client.force_login(self.admin)
        self.assertEqual(
            self.client.get(
                reverse("accounts:employee_password", args=[self.admin.pk])
            ).status_code,
            404,
        )
        self.assertContains(self.client.get(path), "Set temporary password")
        self.assertEqual(
            self.client.post(path, {"new_password1": "bad", "new_password2": "bad"}).status_code,
            200,
        )
        password = "Rain!844OrangeBirch"
        self.assertEqual(
            self.client.post(
                path, {"new_password1": password, "new_password2": password}
            ).status_code,
            302,
        )
        self.person.refresh_from_db()
        self.assertTrue(self.person.check_password(password))
        self.assertTrue(self.person.must_change_password)
        self.assertIsNone(get_active_session(self.person))
        self.assertTrue(
            AuditEvent.objects.filter(action="EMPLOYEE_PASSWORD_RESET", actor=self.admin).exists()
        )

    def test_pins_and_access(self):
        url = reverse("leads:create")
        self.assertContains(self.client.get(url), 'id="pin-map"')
        for lat in ["100", ""]:
            self.assertEqual(
                self.client.post(url, {**self.data, "lead-destination_lat": lat}).status_code, 200
            )
        lead = self.create_lead()
        self.assertContains(self.client.get(reverse("tracking:live_map")), "Lead destinations")
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(reverse("tracking:destinations")).json()["stops"], [])
        self.client.force_login(self.person)
        self.assertNotContains(self.client.get(url), 'id="pin-map"')
        self.assertContains(
            self.client.get(reverse("leads:detail", args=[lead.pk])), "Directions to pin"
        )
        self.assertEqual(
            self.client.post(
                reverse("leads:edit", args=[lead.pk]), {**self.data, "lead-destination_lat": "10"}
            ).status_code,
            302,
        )
        lead.refresh_from_db()
        self.assertEqual(float(lead.destination_lat), 21.17)
        self.assertEqual(
            self.client.post(
                "/api/v1/leads/",
                {"title": "Other", "destination_lat": "20", "destination_lng": "21"},
            ).status_code,
            400,
        )

    def ping(self, latitude=21.17, accuracy=10, delta=0):
        return ingest_location_ping(
            rider=self.person,
            latitude=latitude,
            longitude=72.83,
            accuracy_m=accuracy,
            recorded_at=timezone.now() + timedelta(seconds=delta),
        )

    def test_arrival_once_and_reassignment(self):
        lead = self.create_lead()
        start_rider_session(rider=self.person, consent_granted=True)
        self.ping()
        self.ping(21.1702, delta=2)
        lead.refresh_from_db()
        self.assertIsNotNone(lead.arrived_at)
        alerts = Notification.objects.filter(title__startswith="Destination reached")
        self.assertCountEqual(
            alerts.values_list("recipient_id", flat=True), [self.person.pk, self.admin.pk]
        )
        self.assertTrue(
            self.client.get(reverse("tracking:destinations")).json()["stops"][0]["reached"]
        )
        self.client.post(
            reverse("leads:edit", args=[lead.pk]), {**self.data, "lead-assigned_to": self.other.pk}
        )
        lead.refresh_from_db()
        self.assertIsNone(lead.arrived_at)

    def test_filters(self):
        lead = self.create_lead()
        start_rider_session(rider=self.person, consent_granted=True)
        self.ping(delta=-300)
        self.ping(accuracy=180)
        self.ping(21.18)
        self.ping(delta=2)
        lead.refresh_from_db()
        self.assertIsNone(lead.arrived_at)

    def test_scheduled_and_closed(self):
        lead = self.create_lead()
        Lead.objects.update(scheduled_for=timezone.localdate() + timedelta(days=1))
        start_rider_session(rider=self.person, consent_granted=True)
        self.ping()
        Lead.objects.update(scheduled_for=None, status="WON")
        self.ping(21.1702, delta=2)
        lead.refresh_from_db()
        self.assertIsNone(lead.arrived_at)
