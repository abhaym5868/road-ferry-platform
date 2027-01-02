from django.urls import path

from . import api_views

urlpatterns = [
    path("", api_views.NotificationListAPIView.as_view(), name="api_notifications"),
    path(
        "read-all/",
        api_views.NotificationMarkReadAPIView.as_view(),
        name="api_notifications_read_all",
    ),
    path(
        "<int:pk>/read/",
        api_views.NotificationMarkReadAPIView.as_view(),
        name="api_notification_read",
    ),
]
