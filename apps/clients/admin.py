from django.contrib import admin

from .models import Client


@admin.register(Client)
class ClientAdmin(admin.ModelAdmin):
    list_display = (
        "company_name",
        "contact_person",
        "phone",
        "city",
        "client_type",
        "status",
        "assigned_rider",
    )
    list_filter = ("client_type", "status", "city")
    search_fields = ("company_name", "contact_person", "phone", "email")
