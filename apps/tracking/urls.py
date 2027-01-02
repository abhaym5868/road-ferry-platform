from django.conf import settings
from django.urls import path

from . import views

app_name = "tracking"

urlpatterns = [
    path("destinations/", views.destinations, name="destinations"),
    path("console/", views.rider_tracking_view, name="rider_console"),
    path("live-map/", views.live_map_view, name="live_map"),
    path("sessions/", views.session_list_view, name="session_list"),
    path("sessions/<int:session_id>/", views.session_playback_view, name="route_playback"),
    path("sessions/<int:session_id>/force-stop/", views.force_stop_session_view, name="force_stop"),
]

if settings.OSRM_URL:
    urlpatterns += [
        path("plan/", views.planner_view, name="planner"),
    ]
