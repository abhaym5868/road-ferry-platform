from django.urls import path

from . import api_views

urlpatterns = [
    path("", api_views.VisitListAPIView.as_view(), name="api_visits"),
    path("<int:pk>/review/", api_views.VisitReviewAPIView.as_view(), name="api_visit_review"),
]
