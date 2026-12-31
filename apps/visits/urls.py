from django.urls import path

from . import views

app_name = "visits"

urlpatterns = [
    path("<int:pk>/selfie/<int:photo_id>/delete/", views.delete_selfie_view, name="delete_selfie"),
    path("", views.visit_list_view, name="list"),
    path("add/", views.visit_create_view, name="create"),
    path("<int:pk>/", views.visit_detail_view, name="detail"),
    path("<int:pk>/review/", views.visit_review_view, name="review"),
    path("<int:pk>/selfie/", views.selfie_media_view, name="selfie_media"),
]
