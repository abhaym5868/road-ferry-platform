from django.urls import path

from . import views

app_name = "visits"

urlpatterns = [
    path("", views.visit_list_view, name="list"),
    path("add/", views.visit_create_view, name="create"),
    path("<int:pk>/", views.visit_detail_view, name="detail"),
    path("<int:pk>/review/", views.visit_review_view, name="review"),
    path("<int:pk>/selfie/", views.selfie_media_view, name="selfie_media"),
]
