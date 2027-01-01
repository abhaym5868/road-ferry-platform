from django.contrib import admin

from .models import Lead, LeadNote, TransportEnquiry, TransportJob


class TransportEnquiryInline(admin.StackedInline):
    model = TransportEnquiry
    extra = 0


class LeadNoteInline(admin.TabularInline):
    model = LeadNote
    extra = 0
    readonly_fields = ("created_at",)


@admin.register(Lead)
class LeadAdmin(admin.ModelAdmin):
    list_display = (
        "lead_code",
        "title",
        "status",
        "priority",
        "source",
        "created_by",
        "assigned_to",
        "created_at",
    )
    list_filter = ("status", "priority", "source")
    search_fields = ("lead_code", "title", "contact_name", "contact_phone")
    inlines = [TransportEnquiryInline, LeadNoteInline]


@admin.register(TransportJob)
class TransportJobAdmin(admin.ModelAdmin):
    list_display = (
        "job_code",
        "lead",
        "client",
        "status",
        "scheduled_date",
        "assigned_rider",
        "agreed_amount",
    )
    list_filter = ("status", "is_recurring")
    search_fields = ("job_code", "pickup_location", "destination_location", "goods_type")
