from django.db.models import Q
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.services import log_audit_event
from apps.core.permissions import IsAdminOrRider

from .models import Client


class ClientSerializer(serializers.ModelSerializer):
    class Meta:
        model = Client
        fields = [
            "id",
            "company_name",
            "contact_person",
            "phone",
            "email",
            "address",
            "city",
            "state",
            "postal_code",
            "gst_number",
            "client_type",
            "status",
            "assigned_rider",
            "notes",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]


class ClientListCreateAPIView(APIView):
    permission_classes = [IsAdminOrRider]

    def get(self, request):
        qs = Client.objects.select_related("assigned_rider")
        if not request.user.is_admin_role:
            qs = qs.filter(Q(assigned_rider=request.user) | Q(created_by=request.user))
        serializer = ClientSerializer(qs[:100], many=True)
        return Response({"results": serializer.data})

    def post(self, request):
        serializer = ClientSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        assigned = serializer.validated_data.get("assigned_rider")
        if not request.user.is_admin_role:
            assigned = request.user
        client = serializer.save(created_by=request.user, assigned_rider=assigned)
        log_audit_event(
            action="CLIENT_CREATED",
            actor=request.user,
            request=request,
            target_type="Client",
            target_id=client.pk,
            description=f"Created client '{client.company_name}'.",
        )
        return Response(ClientSerializer(client).data, status=status.HTTP_201_CREATED)
