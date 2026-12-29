from django.contrib import admin

from .models import FollowUp


@admin.register(FollowUp)
class FollowUpAdmin(admin.ModelAdmin):
    list_display = ("title", "assigned_to", "channel", "priority", "status", "due_at")
    list_filter = ("status", "priority", "channel")
    search_fields = ("title", "notes", "assigned_to__email")
