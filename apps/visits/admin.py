from django.contrib import admin

from .models import SelfieEvidence, Visit


class SelfieEvidenceInline(admin.StackedInline):
    model = SelfieEvidence
    extra = 0
    readonly_fields = ("sha256_hash", "file_size_bytes", "content_type", "captured_at")


@admin.register(Visit)
class VisitAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "rider",
        "client",
        "lead",
        "purpose",
        "status",
        "visited_at",
        "reviewed_by",
    )
    list_filter = ("status", "purpose")
    search_fields = ("rider__email", "rider__full_name", "location_label")
    inlines = [SelfieEvidenceInline]
