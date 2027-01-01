"""GPS tracking REST API: session control, active-session ping ingestion, live map & route playback."""

from __future__ import annotations

from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from django.db.models import OuterRef, Q, Subquery
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.accounts.models import User
from apps.core.permissions import IsAdminOrRider, IsAdminRole, IsRiderRole

from .models import RiderLocation, RiderSession
from .services import (
    TrackingError,
    get_active_session,
    ingest_location_ping,
    start_rider_session,
    stop_rider_session,
)


class PingSerializer(serializers.Serializer):
    latitude = serializers.FloatField(min_value=-90.0, max_value=90.0)
    longitude = serializers.FloatField(min_value=-180.0, max_value=180.0)
    accuracy_m = serializers.FloatField(min_value=0.0)
    recorded_at = serializers.DateTimeField()
    client_ping_id = serializers.CharField(max_length=64, required=False, allow_blank=True)
    speed_mps = serializers.FloatField(min_value=0.0, required=False, allow_null=True)
    heading_deg = serializers.FloatField(
        min_value=0.0, max_value=360.0, required=False, allow_null=True
    )
    session_id = serializers.IntegerField(required=False, allow_null=True)


class ActiveSessionAPIView(APIView):
    permission_classes = [IsRiderRole]

    def get(self, request):
        session = get_active_session(request.user)
        if session is None:
            return Response({"active": False, "session": None})
        return Response(
            {
                "active": True,
                "session": {
                    "id": session.pk,
                    "started_at": session.started_at.isoformat(),
                    "total_distance_km": str(session.total_distance_km),
                    "accepted_points_count": session.accepted_points_count,
                    "rejected_points_count": session.rejected_points_count,
                    "last_latitude": float(session.last_latitude)
                    if session.last_latitude is not None
                    else None,
                    "last_longitude": float(session.last_longitude)
                    if session.last_longitude is not None
                    else None,
                    "last_recorded_at": session.last_recorded_at.isoformat()
                    if session.last_recorded_at
                    else None,
                },
            }
        )


class StartSessionAPIView(APIView):
    permission_classes = [IsRiderRole]

    def post(self, request):
        consent = request.data.get("consent_granted") is True
        try:
            session = start_rider_session(
                rider=request.user, consent_granted=consent, request=request
            )
        except TrackingError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            {
                "active": True,
                "session_id": session.pk,
                "started_at": session.started_at.isoformat(),
                "consent_granted": session.consent_granted,
            },
            status=status.HTTP_201_CREATED,
        )


class StopSessionAPIView(APIView):
    permission_classes = [IsRiderRole]

    def post(self, request):
        session = stop_rider_session(
            rider=request.user,
            end_reason=RiderSession.EndReason.RIDER_OFFLINE,
            request=request,
        )
        return Response(
            {
                "active": False,
                "stopped_session_id": session.pk if session else None,
                "total_distance_km": str(session.total_distance_km) if session else "0.000",
            }
        )


class LocationPingAPIView(APIView):
    permission_classes = [IsRiderRole]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "gps_ping"

    def post(self, request):
        serializer = PingSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        d = serializer.validated_data
        try:
            result = ingest_location_ping(
                rider=request.user,
                latitude=d["latitude"],
                longitude=d["longitude"],
                accuracy_m=d["accuracy_m"],
                recorded_at=d["recorded_at"],
                client_ping_id=d.get("client_ping_id"),
                speed_mps=d.get("speed_mps"),
                heading_deg=d.get("heading_deg"),
                session_id=d.get("session_id"),
            )
        except TrackingError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)

        http_status = status.HTTP_200_OK if result.duplicate else status.HTTP_201_CREATED
        return Response(
            {
                "stored": result.stored,
                "duplicate": result.duplicate,
                "accepted": result.accepted,
                "filter_reason": result.filter_reason,
                "session_id": result.session.pk,
                "total_distance_km": str(result.session.total_distance_km),
                "accepted_points_count": result.session.accepted_points_count,
                "rejected_points_count": result.session.rejected_points_count,
            },
            status=http_status,
        )


class LiveRidersAPIView(APIView):
    """Admin-only live map data feed of currently online riders."""

    permission_classes = [IsAdminRole]

    def get(self, request):
        stale_cutoff = timezone.now() - timedelta(
            seconds=getattr(settings, "GPS_STALE_THRESHOLD_SECONDS", 120)
        )
        sessions = RiderSession.objects.select_related("rider", "rider__rider_profile").filter(
            status=RiderSession.Status.ACTIVE, rider__is_active=True
        )
        latest = RiderLocation.objects.filter(
            Q(is_accepted=True) | Q(filter_reason=RiderLocation.FilterReason.TINY_MOVE),
            session_id=OuterRef("pk"),
        ).order_by("-recorded_at", "-id")
        sessions = sessions.annotate(
            observation_reason=Subquery(latest.values("filter_reason")[:1]),
            observed=Subquery(latest.values("recorded_at")[:1]),
            speed=Subquery(latest.values("speed_mps")[:1]),
            heading=Subquery(latest.values("heading_deg")[:1]),
        )
        riders = []
        for s in sessions:
            profile = getattr(s.rider, "rider_profile", None)
            stationary = s.observation_reason == RiderLocation.FilterReason.TINY_MOVE
            has_coords = s.last_latitude is not None and s.last_longitude is not None
            is_stale = s.observed is None or s.observed < stale_cutoff
            riders.append(
                {
                    "session_id": s.pk,
                    "rider_id": s.rider_id,
                    "rider_name": s.rider.full_name,
                    "rider_phone": s.rider.phone,
                    "employee_code": profile.employee_code if profile else "",
                    "vehicle_number": profile.vehicle_number if profile else "",
                    "vehicle_type": profile.vehicle_type if profile else "",
                    "started_at": s.started_at.isoformat(),
                    "last_recorded_at": s.observed.isoformat() if s.observed else None,
                    "latitude": float(s.last_latitude) if has_coords else None,
                    "longitude": float(s.last_longitude) if has_coords else None,
                    "accuracy_m": s.last_accuracy_m,
                    "speed_mps": 0 if stationary and s.speed is None else s.speed,
                    "heading_deg": s.heading,
                    "is_stale": is_stale,
                    "total_distance_km": str(s.total_distance_km),
                    "accepted_points_count": s.accepted_points_count,
                }
            )
        payload = {"count": len(riders), "riders": riders}
        if request.query_params.get("directory") == "true":
            offline = User.objects.filter(is_active=True, role=User.Role.RIDER).exclude(
                pk__in=[row["rider_id"] for row in riders]
            )
            payload["offline"] = list(offline.values_list("full_name", flat=True))
        return Response(payload, headers={"Cache-Control": "private, no-store"})


class SessionRouteAPIView(APIView):
    """Historical route playback coordinates. Admins see all; Riders only their own sessions."""

    permission_classes = [IsAdminOrRider]

    def get(self, request, session_id: int):
        session = RiderSession.objects.select_related("rider").filter(pk=session_id).first()
        if session is None:
            return Response({"detail": "Session not found."}, status=status.HTTP_404_NOT_FOUND)
        if not request.user.is_admin_role and session.rider_id != request.user.pk:
            return Response(
                {"detail": "Access denied to this route history."}, status=status.HTTP_403_FORBIDDEN
            )

        include_rejected = (
            request.query_params.get("include_rejected") == "true" and request.user.is_admin_role
        )
        qs = RiderLocation.objects.filter(session=session)
        if not include_rejected:
            if request.query_params.get("samples") == "true":
                qs = qs.filter(
                    Q(is_accepted=True) | Q(filter_reason=RiderLocation.FilterReason.TINY_MOVE)
                )
            else:
                qs = qs.filter(is_accepted=True)
        cursor = request.query_params.get("after_id")
        if cursor:
            if not cursor.isascii() or not cursor.isdigit() or len(cursor) > 18:
                return Response({"detail": "Invalid GPS cursor."}, status=400)
            qs = qs.filter(pk__gt=int(cursor))
        points = [
            {
                "id": p.pk,
                "lat": float(p.latitude),
                "lng": float(p.longitude),
                "accuracy_m": p.accuracy_m,
                "speed_mps": p.speed_mps,
                "heading_deg": p.heading_deg,
                "recorded_at": p.recorded_at.isoformat(),
                "is_accepted": p.is_accepted,
                "filter_reason": p.filter_reason,
                "segment_distance_m": p.segment_distance_m,
            }
            for p in qs.order_by("recorded_at", "id")
        ]
        return Response(
            {
                "session": {
                    "id": session.pk,
                    "rider_name": session.rider.full_name,
                    "status": session.status,
                    "started_at": session.started_at.isoformat(),
                    "ended_at": session.ended_at.isoformat() if session.ended_at else None,
                    "end_reason": session.end_reason,
                    "total_distance_km": str(session.total_distance_km),
                    "accepted_points_count": session.accepted_points_count,
                    "rejected_points_count": session.rejected_points_count,
                },
                "points": points,
            },
            headers={"Cache-Control": "private, no-store"},
        )
