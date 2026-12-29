"""URL configuration for Road Ferry Platform."""

from django.contrib import admin
from django.urls import include, path

admin.site.site_header = "Road Ferry Administration"
admin.site.site_title = "Road Ferry Admin"
admin.site.index_title = "Operations & Platform Management"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("apps.core.urls")),
    path("accounts/", include("apps.accounts.urls")),
    path("", include("apps.dashboard.urls")),
    path("clients/", include("apps.clients.urls")),
    path("leads/", include("apps.leads.urls")),
    path("tracking/", include("apps.tracking.urls")),
    path("visits/", include("apps.visits.urls")),
    path("followups/", include("apps.followups.urls")),
    path("audit/", include("apps.audit.urls")),
    path("api/v1/", include("apps.core.api_urls")),
]

handler403 = "apps.core.views.custom_403"
handler404 = "apps.core.views.custom_404"
handler500 = "apps.core.views.custom_500"
