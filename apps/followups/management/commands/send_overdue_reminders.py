from django.core.management.base import BaseCommand

from apps.followups.services import dispatch_overdue_reminders


class Command(BaseCommand):
    help = "Create in-app notifications for overdue pending follow-ups."

    def handle(self, *args, **options):
        sent = dispatch_overdue_reminders()
        self.stdout.write(self.style.SUCCESS(f"Dispatched {sent} overdue follow-up reminder(s)."))
