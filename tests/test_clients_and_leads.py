"""Client directory, lead creation by both roles, visibility, and job conversion tests."""

from datetime import date
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import RiderProfile, User
from apps.clients.models import Client
from apps.leads.models import Lead, TransportEnquiry, TransportJob
from apps.leads.services import LeadError, convert_lead_to_job


class ClientsAndLeadsTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            email="admin@roadferry.test",
            password="StrongAdminPassword!1",
            full_name="Ops Admin",
            phone="+919910000001",
        )
        self.rider_a = User.objects.create_user(
            email="ridera@roadferry.test",
            password="StrongRiderPassword!1",
            full_name="Rider Alpha",
            phone="+919910000002",
            role=User.Role.RIDER,
        )
        self.rider_b = User.objects.create_user(
            email="riderb@roadferry.test",
            password="StrongRiderPassword!1",
            full_name="Rider Beta",
            phone="+919910000003",
            role=User.Role.RIDER,
        )
        RiderProfile.objects.create(user=self.rider_a, employee_code="RF-A01")
        RiderProfile.objects.create(user=self.rider_b, employee_code="RF-B01")

        self.client_a = Client.objects.create(
            company_name="Alpha Steel",
            contact_person="Ravi",
            phone="+919800000001",
            client_type=Client.ClientType.EXISTING,
            assigned_rider=self.rider_a,
            created_by=self.admin,
        )
        self.client_b = Client.objects.create(
            company_name="Beta Textiles",
            contact_person="Sita",
            phone="+919800000002",
            client_type=Client.ClientType.PROSPECTIVE,
            assigned_rider=self.rider_b,
            created_by=self.admin,
        )

    def test_rider_sees_only_permitted_clients(self):
        self.client.force_login(self.rider_a)
        resp = self.client.get(reverse("clients:list"))
        self.assertContains(resp, "Alpha Steel")
        self.assertNotContains(resp, "Beta Textiles")
        # Direct edit denied for unassigned client
        edit_resp = self.client.get(reverse("clients:edit", args=[self.client_b.pk]))
        self.assertEqual(edit_resp.status_code, 403)

    def test_both_admin_and_rider_can_create_leads_with_enquiry(self):
        # Rider creates lead
        self.client.force_login(self.rider_a)
        resp_r = self.client.post(
            reverse("leads:create"),
            {
                "lead-title": "Mumbai to Pune Steel Run",
                "lead-client": self.client_a.pk,
                "lead-contact_name": "Ravi",
                "lead-contact_phone": "+919800000001",
                "lead-source": Lead.Source.FIELD_VISIT,
                "lead-status": Lead.Status.NEW,
                "lead-priority": Lead.Priority.HIGH,
                "enq-pickup_location": "Thane Yard",
                "enq-destination_location": "Pune MIDC",
                "enq-goods_type": "Steel Coils",
                "enq-vehicle_type": "20ft Open Truck",
                "enq-load_quantity": "12.5",
                "enq-load_unit": TransportEnquiry.LoadUnit.TON,
                "enq-requested_date": date.today().isoformat(),
                "enq-recurring_frequency": TransportEnquiry.RecurringFrequency.WEEKLY,
                "enq-is_recurring": "on",
            },
        )
        self.assertEqual(resp_r.status_code, 302)
        rider_lead = Lead.objects.get(title="Mumbai to Pune Steel Run")
        self.assertEqual(rider_lead.created_by, self.rider_a)
        self.assertEqual(rider_lead.assigned_to, self.rider_a)
        self.assertEqual(rider_lead.enquiry.goods_type, "Steel Coils")

        # Admin creates lead assigned to Rider B
        self.client.force_login(self.admin)
        resp_a = self.client.post(
            reverse("leads:create"),
            {
                "lead-title": "Delhi Cold Chain",
                "lead-contact_name": "Aman",
                "lead-contact_phone": "+919800000099",
                "lead-source": Lead.Source.WEBSITE,
                "lead-status": Lead.Status.WON,
                "lead-priority": Lead.Priority.URGENT,
                "lead-assigned_to": self.rider_b.pk,
                "enq-pickup_location": "Noida Hub",
                "enq-destination_location": "Jaipur Depot",
                "enq-goods_type": "Frozen Foods",
                "enq-vehicle_type": "Reefer Van",
                "enq-load_quantity": "4",
                "enq-load_unit": TransportEnquiry.LoadUnit.TON,
                "enq-requested_date": date.today().isoformat(),
                "enq-recurring_frequency": TransportEnquiry.RecurringFrequency.NONE,
            },
        )
        self.assertEqual(resp_a.status_code, 302)
        admin_lead = Lead.objects.get(title="Delhi Cold Chain")
        self.assertEqual(admin_lead.created_by, self.admin)
        self.assertEqual(admin_lead.assigned_to, self.rider_b)

        # Rider A cannot view Rider B's lead
        self.client.force_login(self.rider_a)
        self.assertEqual(
            self.client.get(reverse("leads:detail", args=[admin_lead.pk])).status_code, 404
        )
        # Admin can view both
        self.client.force_login(self.admin)
        list_resp = self.client.get(reverse("leads:list"))
        self.assertContains(list_resp, "Mumbai to Pune Steel Run")
        self.assertContains(list_resp, "Delhi Cold Chain")

    def test_convert_won_lead_to_transport_job(self):
        lead = Lead.objects.create(
            title="Port Container Haul",
            client=self.client_a,
            contact_name="Ravi",
            contact_phone="+919800000001",
            status=Lead.Status.NEW,
            created_by=self.rider_a,
            assigned_to=self.rider_a,
            estimated_value=Decimal("45000.00"),
        )
        # Cannot convert if not WON
        with self.assertRaises(LeadError):
            convert_lead_to_job(lead=lead, actor=self.admin)

        lead.status = Lead.Status.WON
        lead.save()
        # Cannot convert without enquiry
        with self.assertRaises(LeadError):
            convert_lead_to_job(lead=lead, actor=self.admin)

        TransportEnquiry.objects.create(
            lead=lead,
            pickup_location="JNPT Port",
            destination_location="Bhiwandi Warehouse",
            goods_type="Electronics",
            vehicle_type="32ft Container",
            load_quantity=Decimal("10.00"),
            requested_date=date.today(),
        )
        # Rider cannot convert
        with self.assertRaises(LeadError):
            convert_lead_to_job(lead=lead, actor=self.rider_a)

        # Admin converts cleanly
        job = convert_lead_to_job(lead=lead, actor=self.admin)
        self.assertIsInstance(job, TransportJob)
        self.assertEqual(job.pickup_location, "JNPT Port")
        self.assertEqual(job.agreed_amount, Decimal("45000.00"))

        # Duplicate conversion rejected
        with self.assertRaises(LeadError):
            convert_lead_to_job(lead=lead, actor=self.admin)
