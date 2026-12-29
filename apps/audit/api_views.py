from django.utils import timezone
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Notification


class NotificationListAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        qs = Notification.objects.filter(recipient=request.user)[:30]
        data = [
            {
                "id": n.pk,
                "type": n.notification_type,
                "title": n.title,
                "message": n.message,
                "link_url": n.link_url,
                "is_read": n.is_read,
                "created_at": n.created_at.isoformat(),
            }
            for n in qs
        ]
        unread = Notification.objects.filter(recipient=request.user, is_read=False).count()
        return Response({"unread_count": unread, "results": data})


class NotificationMarkReadAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk: int | None = None):
        now = timezone.now()
        if pk is not None:
            updated = Notification.objects.filter(recipient=request.user, pk=pk).update(
                is_read=True, read_at=now
            )
            if not updated:
                return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        else:
            Notification.objects.filter(recipient=request.user, is_read=False).update(
                is_read=True, read_at=now
            )
        return Response({"status": "ok"})
