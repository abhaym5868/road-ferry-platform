"""Visit selfie evidence, privacy authorization, approval workflow, follow-ups, and health checks."""

from datetime import timedelta
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import RiderProfile, User
from apps.audit.models import Notification
from apps.followups.models import FollowUp
from apps.visits.models import Visit
from apps.visits.services import VisitEvidenceError, validate_selfie_file

VALID_JPEG_BYTES = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x01\x00H\x00H\x00\x00\xff\xd9"


class VisitsFollowupsAndHealthTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            email="admin@roadferry.test",
            password="StrongAdminPassword!1",
            full_name="Ops Admin",
            phone="+919930000001",
        )
        self.rider_a = User.objects.create_user(
            email="ridera@roadferry.test",
            password="StrongRiderPassword!1",
            full_name="Rider Alpha",
            phone="+919930000002",
            role=User.Role.RIDER,
        )
        self.rider_b = User.objects.create_user(
            email="riderb@roadferry.test",
            password="StrongRiderPassword!1",
            full_name="Rider Beta",
            phone="+919930000003",
            role=User.Role.RIDER,
        )
        RiderProfile.objects.create(user=self.rider_a, employee_code="RF-VA1")
        RiderProfile.objects.create(user=self.rider_b, employee_code="RF-VB1")

    def test_selfie_validation_rejects_non_image(self):
        fake = SimpleUploadedFile("fake.jpg", b"not actually an image", content_type="image/jpeg")
        with self.assertRaises(VisitEvidenceError):
            validate_selfie_file(fake)

        good = SimpleUploadedFile("selfie.jpg", VALID_JPEG_BYTES, content_type="image/jpeg")
        ctype, sha, size = validate_selfie_file(good)
        self.assertEqual(ctype, "image/jpeg")
        self.assertEqual(len(sha), 64)
        self.assertEqual(size, len(VALID_JPEG_BYTES))

    def test_visit_upload_private_media_auth_and_admin_approval(self):
        self.client.force_login(self.rider_a)
        upload = SimpleUploadedFile("check_in.jpg", VALID_JPEG_BYTES, content_type="image/jpeg")
        resp = self.client.post(
            reverse("visits:create"),
            {
                "purpose": Visit.Purpose.SALES,
                "location_label": "Kalyan Hub",
                "outcome_notes": "Met warehouse manager.",
                "selfie": upload,
                "latitude": "19.2403",
                "longitude": "73.1305",
                "accuracy_m": "18",
            },
        )
        self.assertEqual(resp.status_code, 302)
        visit = Visit.objects.get(rider=self.rider_a)
        self.assertTrue(visit.has_selfie)
        self.assertTrue(visit.has_gps_evidence)
        self.assertEqual(visit.status, Visit.Status.PENDING_REVIEW)

        # Rider A can read own selfie
        self.assertEqual(
            self.client.get(reverse("visits:selfie_media", args=[visit.pk])).status_code, 200
        )

        # Rider B is denied access to Rider A's selfie and visit detail
        self.client.force_login(self.rider_b)
        self.assertEqual(
            self.client.get(reverse("visits:selfie_media", args=[visit.pk])).status_code, 403
        )
        self.assertEqual(
            self.client.get(reverse("visits:detail", args=[visit.pk])).status_code, 403
        )

        # Admin can view selfie and approve
        self.client.force_login(self.admin)
        detail_resp = self.client.get(reverse("visits:detail", args=[visit.pk]))
        self.assertEqual(detail_resp.status_code, 200)
        self.assertContains(detail_resp, 'data-lat="19.240300"')
        self.assertContains(detail_resp, 'data-lng="73.130500"')
        self.assertContains(detail_resp, "Open in Google Maps")
        audit_resp = self.client.get(reverse("audit:list"))
        self.assertContains(audit_resp, "View map")
        self.assertContains(audit_resp, reverse("visits:detail", args=[visit.pk]))
        self.assertEqual(
            self.client.get(reverse("visits:selfie_media", args=[visit.pk])).status_code, 200
        )
        review_resp = self.client.post(
            reverse("visits:review", args=[visit.pk]),
            {"decision": Visit.Status.APPROVED, "review_notes": "Verified selfie & location."},
        )
        self.assertEqual(review_resp.status_code, 302)
        visit.refresh_from_db()
        self.assertEqual(visit.status, Visit.Status.APPROVED)
        self.assertEqual(visit.reviewed_by, self.admin)
        self.assertTrue(
            Notification.objects.filter(
                recipient=self.rider_a, notification_type=Notification.Type.VISIT_REVIEW
            ).exists()
        )

        photo = visit.selfie_evidence
        file = photo.image
        url = reverse("visits:delete_selfie", args=[visit.pk, photo.pk])
        confirm = {"confirm": "delete"}
        self.assertContains(detail_resp, url)
        self.assertContains(self.client.get(reverse("visits:list")), "1 photo")
        self.client.force_login(self.rider_a)
        self.assertNotContains(self.client.get(reverse("visits:detail", args=[visit.pk])), url)
        self.assertEqual(self.client.post(url, confirm).status_code, 403)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(url).status_code, 405)
        self.client.post(url)
        with patch.object(file.storage, "delete", side_effect=OSError):
            self.client.post(url, confirm)
        visit.refresh_from_db()
        self.assertTrue(visit.has_selfie)
        self.assertTrue(file.storage.exists(file.name))
        self.assertEqual(self.client.post(url, confirm).status_code, 302)
        visit.refresh_from_db()
        self.assertFalse(visit.has_selfie)
        self.assertFalse(file.storage.exists(file.name))
        self.assertTrue(visit.has_gps_evidence)
        self.assertEqual(visit.status, Visit.Status.APPROVED)
        self.assertEqual(
            self.client.get(reverse("visits:selfie_media", args=[visit.pk])).status_code, 404
        )
        self.assertEqual(self.client.post(url, confirm).status_code, 404)

    def test_overdue_followup_reminder_command(self):
        followup = FollowUp.objects.create(
            title="Call prospect for rate quote",
            created_by=self.admin,
            assigned_to=self.rider_a,
            channel=FollowUp.Channel.CALL,
            due_at=timezone.now() - timedelta(hours=2),
        )
        self.assertTrue(followup.is_overdue)
        call_command("send_overdue_reminders")
        followup.refresh_from_db()
        self.assertIsNotNone(followup.reminder_sent_at)
        self.assertTrue(
            Notification.objects.filter(
                recipient=self.rider_a, notification_type=Notification.Type.FOLLOWUP_DUE
            ).exists()
        )

    def test_health_and_readiness_endpoints(self):
        self.assertEqual(self.client.get("/healthz/").status_code, 200)
        self.assertEqual(self.client.get("/readyz/").status_code, 200)
