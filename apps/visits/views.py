from decimal import Decimal

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Sum
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.audit.services import log_audit_event
from apps.core.permissions import admin_required
from apps.tracking.services import get_active_session

from .forms import VisitCreateForm, VisitReviewForm
from .models import SelfieEvidence, Visit
from .services import VisitEvidenceError, attach_selfie_evidence, review_visit


@login_required
def visit_list_view(request):
    qs = Visit.objects.select_related("rider", "client", "lead", "selfie_evidence", "reviewed_by")
    if not request.user.is_admin_role:
        qs = qs.filter(rider=request.user)
    status_filter = request.GET.get("status", "")
    if status_filter in Visit.Status.values:
        qs = qs.filter(status=status_filter)
    photos = None
    if request.user.is_admin_role:
        photos = SelfieEvidence.objects.aggregate(
            count=Count("pk"), size=Sum("file_size_bytes", default=0)
        )
        if request.GET.get("photos"):
            qs = qs.filter(selfie_evidence__isnull=False)
    filters = request.GET.copy()
    filters.pop("page", None)
    page_obj = Paginator(qs, 25).get_page(request.GET.get("page"))
    return render(
        request,
        "visits/visit_list.html",
        {
            "page_obj": page_obj,
            "photos": photos,
            "query_string": filters.urlencode(),
            "status_filter": status_filter,
            "status_choices": Visit.Status.choices,
        },
    )


@login_required
def visit_create_view(request):
    form = VisitCreateForm(request.POST or None, request.FILES or None, user=request.user)
    if request.method == "POST" and form.is_valid():
        now = timezone.now()
        lat = form.cleaned_data.get("latitude")
        lng = form.cleaned_data.get("longitude")
        acc = form.cleaned_data.get("accuracy_m")
        has_gps = lat is not None and lng is not None and -90 <= lat <= 90 and -180 <= lng <= 180
        try:
            with transaction.atomic():
                visit = form.save(commit=False)
                visit.rider = request.user
                visit.visited_at = now
                visit.session = (
                    get_active_session(request.user) if request.user.is_rider_role else None
                )
                if has_gps:
                    visit.latitude = Decimal(f"{lat:.6f}")
                    visit.longitude = Decimal(f"{lng:.6f}")
                    visit.accuracy_m = (
                        round(float(acc), 2) if acc is not None and acc >= 0 else None
                    )
                    visit.location_captured_at = now
                visit.save()
                attach_selfie_evidence(
                    visit=visit,
                    uploaded_file=form.cleaned_data["selfie"],
                    uploaded_by=request.user,
                    captured_at=now,
                )
                log_audit_event(
                    action="VISIT_RECORDED",
                    actor=request.user,
                    request=request,
                    target_type="Visit",
                    target_id=visit.pk,
                    description=f"Recorded visit #{visit.pk} with selfie evidence.",
                    metadata={"has_gps": has_gps},
                )
        except VisitEvidenceError as exc:
            messages.error(request, str(exc))
            return render(request, "visits/visit_form.html", {"form": form})

        messages.success(request, "Visit logged and submitted for Admin verification.")
        return redirect("visits:detail", pk=visit.pk)
    return render(request, "visits/visit_form.html", {"form": form})


@login_required
def visit_detail_view(request, pk: int):
    visit = get_object_or_404(
        Visit.objects.select_related("rider", "client", "lead", "selfie_evidence", "reviewed_by"),
        pk=pk,
    )
    if not request.user.is_admin_role and visit.rider_id != request.user.pk:
        raise PermissionDenied("You do not have permission to view this visit.")
    review_form = (
        VisitReviewForm(initial={"decision": Visit.Status.APPROVED})
        if request.user.is_admin_role
        else None
    )
    return render(
        request,
        "visits/visit_detail.html",
        {"visit": visit, "review_form": review_form},
    )


@admin_required
def visit_review_view(request, pk: int):
    visit = get_object_or_404(Visit.objects.select_related("rider"), pk=pk)
    if request.method == "POST":
        form = VisitReviewForm(request.POST)
        if form.is_valid():
            try:
                review_visit(
                    visit=visit,
                    reviewer=request.user,
                    decision=form.cleaned_data["decision"],
                    review_notes=form.cleaned_data["review_notes"],
                    request=request,
                )
                messages.success(
                    request, f"Visit #{visit.pk} updated to {visit.get_status_display()}."
                )
            except VisitEvidenceError as exc:
                messages.error(request, str(exc))
    return redirect("visits:detail", pk=visit.pk)


@login_required
def selfie_media_view(request, pk: int):
    """Authorized private media endpoint for selfie evidence.
    Admins can view all selfies; Riders can view only their own.
    """
    evidence = get_object_or_404(SelfieEvidence.objects.select_related("visit"), visit_id=pk)
    if not request.user.is_admin_role and evidence.visit.rider_id != request.user.pk:
        raise PermissionDenied("You do not have permission to access this selfie evidence.")

    if not evidence.image:
        raise Http404("Selfie file missing.")

    if getattr(settings, "STORAGE_BACKEND", "local") == "s3":
        # Redirect to short-lived pre-signed private S3 URL
        return redirect(evidence.image.url)

    try:
        file_handle = evidence.image.open("rb")
    except FileNotFoundError as exc:
        raise Http404("Selfie file not found.") from exc
    response = FileResponse(file_handle, content_type=evidence.content_type or "image/jpeg")
    response["Cache-Control"] = "private, no-store, max-age=0"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@admin_required
@require_POST
def delete_selfie_view(request, pk, photo_id):
    if request.POST.get("confirm") != "delete":
        messages.warning(request, "Confirm permanent deletion first.")
        return redirect("visits:detail", pk=pk)
    try:
        with transaction.atomic():
            photo = get_object_or_404(
                SelfieEvidence.objects.select_for_update(), pk=photo_id, visit_id=pk
            )
            name, storage = photo.image.name, photo.image.storage
            if (
                not name.startswith("selfies/")
                or SelfieEvidence.objects.filter(image=name).exclude(pk=photo_id).exists()
            ):
                raise PermissionDenied
            size = photo.file_size_bytes
            photo.delete()
            log_audit_event(
                action="VISIT_PHOTO_DELETED",
                actor=request.user,
                request=request,
                target_type="Visit",
                target_id=pk,
                description=f"Deleted the photo for visit #{pk}.",
                metadata={"photo_id": photo_id, "bytes": size},
            )
            # Remove the actual upload last. Roll back the record on local I/O errors.
            storage.delete(name)
    except OSError:
        messages.error(request, "Storage unavailable. Please retry deleting the photo.")
    else:
        messages.success(request, "Photo removed. Visit details and review history retained.")
    return redirect("visits:detail", pk=pk)
