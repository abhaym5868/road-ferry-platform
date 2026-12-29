from django.urls import path

from . import api_views

urlpatterns = [
    path("", api_views.LeadListCreateAPIView.as_view(), name="api_leads"),
    path("<int:pk>/", api_views.LeadDetailAPIView.as_view(), name="api_lead_detail"),
    path("<int:pk>/convert/", api_views.LeadConvertAPIView.as_view(), name="api_lead_convert"),
]
