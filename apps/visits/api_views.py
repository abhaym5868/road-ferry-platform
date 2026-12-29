from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.permissions import IsAdminOrRider, IsAdminRole

from .models import Visit
from .services import VisitEvidenceError, review_visit


class VisitListAPIView(APIView):
    permission_classes = [IsAdminOrRider]

    def get(self, request):
        qs = Visit.objects.select_related("rider", "client", "lead", "selfie_evidence")
        if not request.user.is_admin_role:
            qs = qs.filter(rider=request.user)
        results = [
            {
                "id": v.pk,
                "rider_name": v.rider.full_name,
                "purpose": v.purpose,
                "status": v.status,
                "visited_at": v.visited_at.isoformat(),
                "has_selfie": v.has_selfie,
                "has_gps_evidence": v.has_gps_evidence,
            }
            for v in qs[:100]
        ]
        return Response({"results": results})


class VisitReviewAPIView(APIView):
    permission_classes = [IsAdminRole]

    def post(self, request, pk: int):
        visit = Visit.objects.select_related("rider").filter(pk=pk).first()
        if visit is None:
            return Response({"detail": "Visit not found."}, status=status.HTTP_404_NOT_FOUND)
        decision = str(request.data.get("decision", "")).upper()
        notes = str(request.data.get("review_notes", ""))
        try:
            review_visit(
                visit=visit,
                reviewer=request.user,
                decision=decision,
                review_notes=notes,
                request=request,
            )
        except VisitEvidenceError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"id": visit.pk, "status": visit.status})
