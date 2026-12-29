"""Versioned REST API routing (/api/v1/)."""

from django.urls import include, path

app_name = "api_v1"

urlpatterns = [
    path("auth/", include("apps.accounts.api_urls")),
    path("clients/", include("apps.clients.api_urls")),
    path("leads/", include("apps.leads.api_urls")),
    path("tracking/", include("apps.tracking.api_urls")),
    path("visits/", include("apps.visits.api_urls")),
    path("followups/", include("apps.followups.api_urls")),
    path("notifications/", include("apps.audit.api_urls")),
]
