from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.permissions import IsAdminOrRider

from .services import scoped_followups_queryset


class FollowUpListAPIView(APIView):
    permission_classes = [IsAdminOrRider]

    def get(self, request):
        qs = scoped_followups_queryset(request.user)[:100]
        return Response(
            {
                "results": [
                    {
                        "id": f.pk,
                        "title": f.title,
                        "channel": f.channel,
                        "priority": f.priority,
                        "status": f.status,
                        "due_at": f.due_at.isoformat(),
                        "is_overdue": f.is_overdue,
                    }
                    for f in qs
                ]
            }
        )
