"""Selfie evidence validation (magic bytes, MIME, size, SHA-256) and visit review."""

from __future__ import annotations

import hashlib

from django.conf import settings
from django.core.files.uploadedfile import UploadedFile
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.audit.models import Notification
from apps.audit.services import log_audit_event, notify_user

from .models import SelfieEvidence, Visit


class VisitEvidenceError(Exception):
    """Raised when selfie evidence fails validation or workflow checks."""


def _detect_image_type(header: bytes) -> str | None:
    if header.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if header[:4] == b"RIFF" and header[8:12] == b"WEBP":
        return "image/webp"
    return None


def validate_selfie_file(upload: UploadedFile) -> tuple[str, str, int]:
    """Validate uploaded selfie by size, magic bytes, and allowed image types."""
    max_bytes = getattr(settings, "MAX_SELFIE_SIZE_BYTES", 5 * 1024 * 1024)
    if upload.size <= 0:
        raise VisitEvidenceError("Uploaded selfie file is empty.")
    if upload.size > max_bytes:
        max_mb = max_bytes // (1024 * 1024)
        raise VisitEvidenceError(f"Selfie image must not exceed {max_mb} MB.")

    pos = upload.tell()
    header = upload.read(32)
    detected_type = _detect_image_type(header)
    allowed = getattr(
        settings, "ALLOWED_SELFIE_CONTENT_TYPES", ("image/jpeg", "image/png", "image/webp")
    )
    if detected_type not in allowed:
        upload.seek(pos)
        raise VisitEvidenceError("Upload a valid JPEG, PNG, or WebP image file.")

    # Compute SHA-256 integrity hash
    upload.seek(0)
    digest = hashlib.sha256()
    for chunk in upload.chunks():
        digest.update(chunk)
    upload.seek(0)
    return detected_type, digest.hexdigest(), upload.size


@transaction.atomic
def attach_selfie_evidence(
    *,
    visit: Visit,
    uploaded_file: UploadedFile,
    uploaded_by: User,
    captured_at=None,
) -> SelfieEvidence:
    content_type, sha256_hash, size_bytes = validate_selfie_file(uploaded_file)
    captured = captured_at or timezone.now()

    evidence, created = SelfieEvidence.objects.update_or_create(
        visit=visit,
        defaults={
            "image": uploaded_file,
            "original_filename": (uploaded_file.name or "")[:255],
            "content_type": content_type,
            "file_size_bytes": size_bytes,
            "sha256_hash": sha256_hash,
            "captured_at": captured,
            "uploaded_by": uploaded_by,
        },
    )
    return evidence


@transaction.atomic
def review_visit(
    *,
    visit: Visit,
    reviewer: User,
    decision: str,
    review_notes: str = "",
    request=None,
) -> Visit:
    if not reviewer.is_admin_role:
        raise VisitEvidenceError("Only administrators can approve or reject visits.")
    if decision not in (Visit.Status.APPROVED, Visit.Status.REJECTED):
        raise VisitEvidenceError("Decision must be APPROVED or REJECTED.")

    visit.status = decision
    visit.reviewed_by = reviewer
    visit.reviewed_at = timezone.now()
    visit.review_notes = review_notes.strip()
    visit.save(update_fields=["status", "reviewed_by", "reviewed_at", "review_notes", "updated_at"])

    log_audit_event(
        action=f"VISIT_{decision}",
        actor=reviewer,
        request=request,
        target_type="Visit",
        target_id=visit.pk,
        description=f"Visit #{visit.pk} marked {decision}.",
        metadata={"review_notes": visit.review_notes},
    )
    notify_user(
        recipient=visit.rider,
        title=f"Visit #{visit.pk} {visit.get_status_display()}",
        message=visit.review_notes or f"Reviewed by {reviewer.full_name}.",
        notification_type=Notification.Type.VISIT_REVIEW,
        link_url=f"/visits/{visit.pk}/",
    )
    return visit
