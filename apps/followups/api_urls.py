from django.urls import path

from . import api_views

urlpatterns = [
    path("", api_views.FollowUpListAPIView.as_view(), name="api_followups"),
]
