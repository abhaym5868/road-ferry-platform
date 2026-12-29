from django.urls import path

from . import views

app_name = "leads"

urlpatterns = [
    path("", views.lead_list_view, name="list"),
    path("add/", views.lead_create_view, name="create"),
    path("<int:pk>/", views.lead_detail_view, name="detail"),
    path("<int:pk>/edit/", views.lead_edit_view, name="edit"),
    path("<int:pk>/convert/", views.lead_convert_view, name="convert"),
    path("jobs/", views.job_list_view, name="job_list"),
    path("jobs/<int:pk>/", views.job_detail_view, name="job_detail"),
]
