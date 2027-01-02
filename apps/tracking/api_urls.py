from django.conf import settings
from django.urls import path

from . import api_views

urlpatterns = [
    path("session/active/", api_views.ActiveSessionAPIView.as_view(), name="api_session_active"),
    path("session/start/", api_views.StartSessionAPIView.as_view(), name="api_session_start"),
    path("session/stop/", api_views.StopSessionAPIView.as_view(), name="api_session_stop"),
    path("ping/", api_views.LocationPingAPIView.as_view(), name="api_location_ping"),
    path("live/", api_views.LiveRidersAPIView.as_view(), name="api_live_riders"),
    path(
        "sessions/<int:session_id>/route/",
        api_views.SessionRouteAPIView.as_view(),
        name="api_session_route",
    ),
]

if settings.OSRM_URL:
    from .planning import PlannerAPIView

    urlpatterns += [
        path("places/", PlannerAPIView.as_view(lookup=True), name="api_places"),
        path("route/", PlannerAPIView.as_view(), name="api_directions"),
    ]
