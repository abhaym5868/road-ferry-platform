from django.urls import path

from . import views

app_name = "followups"

urlpatterns = [
    path("", views.followup_list_view, name="list"),
    path("add/", views.followup_create_view, name="create"),
    path("<int:pk>/update/", views.followup_complete_view, name="update"),
]
