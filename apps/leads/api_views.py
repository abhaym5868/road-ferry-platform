from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.services import log_audit_event
from apps.core.permissions import IsAdminOrRider, IsAdminRole

from .models import Lead, TransportEnquiry
from .services import LeadError, can_view_lead, convert_lead_to_job, scoped_leads_queryset


class TransportEnquirySerializer(serializers.ModelSerializer):
    class Meta:
        model = TransportEnquiry
        fields = [
            "pickup_location",
            "pickup_city",
            "destination_location",
            "destination_city",
            "goods_type",
            "vehicle_type",
            "load_quantity",
            "load_unit",
            "requested_date",
            "is_recurring",
            "recurring_frequency",
            "recurring_details",
            "special_instructions",
        ]


class LeadSerializer(serializers.ModelSerializer):
    enquiry = TransportEnquirySerializer(required=False)

    class Meta:
        model = Lead
        fields = [
            "id",
            "lead_code",
            "scheduled_for",
            "destination_lat",
            "destination_lng",
            "arrived_at",
            "title",
            "client",
            "contact_name",
            "contact_phone",
            "contact_email",
            "source",
            "status",
            "priority",
            "estimated_value",
            "assigned_to",
            "notes",
            "enquiry",
            "created_at",
        ]
        read_only_fields = ["id", "lead_code", "created_at"]

    def validate(self, attrs):
        lat, lng = attrs.get("destination_lat"), attrs.get("destination_lng")
        if lat is not None or lng is not None:
            if not self.context["request"].user.is_admin_role:
                raise serializers.ValidationError("Only admins can set the destination.")
            if lat is None or lng is None or not (-90 <= lat <= 90 and -180 <= lng <= 180):
                raise serializers.ValidationError("Enter a valid latitude and longitude.")
        return attrs

    def create(self, validated_data):
        enquiry_data = validated_data.pop("enquiry", None)
        lead = Lead.objects.create(**validated_data)
        if enquiry_data:
            TransportEnquiry.objects.create(lead=lead, **enquiry_data)
        return lead


class LeadListCreateAPIView(APIView):
    permission_classes = [IsAdminOrRider]

    def get(self, request):
        qs = scoped_leads_queryset(request.user)
        status_filter = request.query_params.get("status")
        if status_filter:
            qs = qs.filter(status=status_filter)
        return Response({"results": LeadSerializer(qs[:100], many=True).data})

    def post(self, request):
        serializer = LeadSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        assigned = serializer.validated_data.get("assigned_to")
        if not request.user.is_admin_role:
            assigned = request.user
        lead = serializer.save(created_by=request.user, assigned_to=assigned)
        log_audit_event(
            action="LEAD_CREATED",
            actor=request.user,
            request=request,
            target_type="Lead",
            target_id=lead.pk,
            description=f"Created lead {lead.lead_code}: {lead.title}",
        )
        return Response(LeadSerializer(lead).data, status=status.HTTP_201_CREATED)


class LeadDetailAPIView(APIView):
    permission_classes = [IsAdminOrRider]

    def get(self, request, pk: int):
        lead = scoped_leads_queryset(request.user).filter(pk=pk).first()
        if lead is None:
            return Response(
                {"detail": "Lead not found or access denied."}, status=status.HTTP_404_NOT_FOUND
            )
        if not can_view_lead(request.user, lead):
            return Response({"detail": "Forbidden."}, status=status.HTTP_403_FORBIDDEN)
        return Response(LeadSerializer(lead).data)


class LeadConvertAPIView(APIView):
    permission_classes = [IsAdminRole]

    def post(self, request, pk: int):
        lead = Lead.objects.select_related("enquiry", "client", "assigned_to").filter(pk=pk).first()
        if lead is None:
            return Response({"detail": "Lead not found."}, status=status.HTTP_404_NOT_FOUND)
        try:
            job = convert_lead_to_job(lead=lead, actor=request.user, request=request)
        except LeadError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            {"job_id": job.pk, "job_code": job.job_code, "status": job.status},
            status=status.HTTP_201_CREATED,
        )
