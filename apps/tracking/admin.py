from django.contrib import admin

from .models import RiderLocation, RiderSession


@admin.register(RiderSession)
class RiderSessionAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "rider",
        "status",
        "started_at",
        "ended_at",
        "total_distance_km",
        "accepted_points_count",
        "rejected_points_count",
    )
    list_filter = ("status", "end_reason", "consent_granted")
    search_fields = ("rider__email", "rider__full_name")


@admin.register(RiderLocation)
class RiderLocationAdmin(admin.ModelAdmin):
    list_display = (
        "session",
        "rider",
        "latitude",
        "longitude",
        "accuracy_m",
        "is_accepted",
        "filter_reason",
        "recorded_at",
    )
    list_filter = ("is_accepted", "filter_reason")
    search_fields = ("rider__email", "client_ping_id")
