"""Bounded, opt-in adapters for address lookup, driving routes and trace matching."""

import hashlib
import json
import math
from urllib.parse import urlencode, urlsplit

import urllib3
from django.conf import settings
from django.core.cache import cache
from rest_framework import serializers
from rest_framework.exceptions import APIException
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.core.permissions import IsAdminOrRider

pool = urllib3.PoolManager(maxsize=8, retries=False)


class ProviderError(APIException):
    status_code = 503
    default_detail = "The map service is unavailable. Please try again shortly."


class NoRoute(APIException):
    status_code = 422
    default_detail = "No driving route found. Move the pins closer to a road."


def request_json(url):
    if urlsplit(url).scheme not in ("https", "http") or not urlsplit(url).hostname:
        raise ProviderError()
    try:
        timeout = urllib3.Timeout(connect=2, read=settings.MAP_SERVICE_TIMEOUT)
        response = pool.request(
            "GET",
            url,
            timeout=timeout,
            redirect=False,
            headers={"User-Agent": "RoadFerry-Operations/1.0"},
            preload_content=False,
        )
        try:
            if response.status not in (200, 400):
                raise ProviderError()
            raw = response.read(2_000_001)
            if len(raw) > 2_000_000:
                raise ProviderError()
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise ProviderError()
            return data
        finally:
            response.close()
            response.release_conn()
    except (ValueError, OSError, urllib3.exceptions.HTTPError) as exc:
        raise ProviderError() from exc


def valid_pair(coords):
    return (
        isinstance(coords, (list, tuple))
        and len(coords) == 2
        and all(type(v) in (float, int) for v in coords)
        and -180 <= coords[0] <= 180
        and -90 <= coords[1] <= 90
    )


def search(query):
    if not settings.PHOTON_URL:
        raise ProviderError("Address search is not configured. Enter the address manually.")
    params = urlencode({"q": query, "limit": 6, "lang": "en"})
    data = request_json(f"{settings.PHOTON_URL}/api/?{params}")
    if not isinstance(data.get("features"), list):
        raise ProviderError()
    results = []
    for item in data["features"][:6]:
        if not isinstance(item, dict):
            continue
        props, geom = item.get("properties"), item.get("geometry")
        if (
            not isinstance(props, dict)
            or not isinstance(geom, dict)
            or not valid_pair(geom.get("coordinates"))
        ):
            continue
        fields = [
            props.get(key)
            for key in ("name", "housenumber", "street", "district", "city", "state", "country")
        ]
        label = ", ".join(dict.fromkeys(v for v in fields if isinstance(v, str) and v))
        if label:
            results.append(
                {
                    "label": label[:255],
                    "city": str(props.get("city") or "")[:100],
                    "point": geom["coordinates"],
                }
            )
    return {"results": results}


def drive(points, match=False):
    if not settings.OSRM_URL:
        raise ProviderError("Routing is not configured. Contact your dispatcher.")
    coordinates = ";".join(f"{x:.6f},{y:.6f}" for x, y in points)
    operation = "match" if match else "route"
    options = "overview=full&geometries=geojson&steps=false"
    if match:
        options += "&tidy=true"
    result = request_json(f"{settings.OSRM_URL}/{operation}/v1/driving/{coordinates}?{options}")
    if result.get("code") in {"NoRoute", "NoSegment", "NoMatch", "TooFewPoints"}:
        raise NoRoute()
    routes = result.get("matchings" if match else "routes")
    if result.get("code") != "Ok" or not isinstance(routes, list) or not routes:
        raise ProviderError()
    try:
        lines = []
        for route in routes:
            geom = route["geometry"]
            line = geom["coordinates"]
            if (
                geom["type"] != "LineString"
                or not isinstance(line, list)
                or len(line) < 2
                or not all(valid_pair(p) for p in line)
            ):
                raise ProviderError()
            lines.append(line)
        distance = sum(float(r["distance"]) for r in routes)
        duration = sum(float(r["duration"]) for r in routes)
        if not all(math.isfinite(n) and n >= 0 for n in (distance, duration)):
            raise ProviderError()
    except (KeyError, ValueError, TypeError, OverflowError) as exc:
        raise ProviderError() from exc
    return {
        "lines": lines,
        "distance_m": round(distance),
        "duration_s": round(duration),
        "source": "OSRM",
        "matched": match,
    }


class Query(serializers.Serializer):
    q = serializers.CharField(min_length=3, max_length=160)


class Itinerary(serializers.Serializer):
    points = serializers.ListField(
        child=serializers.ListField(child=serializers.FloatField(), min_length=2, max_length=2),
        min_length=2,
        max_length=80,
    )
    match = serializers.BooleanField(default=False)

    def validate(self, attrs):
        points = attrs["points"]
        if not all(valid_pair(point) for point in points):
            raise serializers.ValidationError("Use valid longitude and latitude.")
        if not attrs["match"] and (len(points) != 2 or points[0] == points[1]):
            raise serializers.ValidationError("Choose a distinct pickup and destination.")
        return attrs


class PlannerAPIView(APIView):
    """POST keeps addresses and GPS traces out of HTTP request paths."""

    permission_classes = [IsAdminOrRider]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "planner"
    lookup = False

    def post(self, request):
        payload = Query(data=request.data) if self.lookup else Itinerary(data=request.data)
        payload.is_valid(raise_exception=True)
        values = payload.validated_data
        endpoint = settings.PHOTON_URL if self.lookup else settings.OSRM_URL
        key = (
            "planner:"
            + hashlib.sha256(
                json.dumps([request.user.pk, endpoint, values], sort_keys=True).encode()
            ).hexdigest()
        )
        result = cache.get(key)
        if result is None:
            result = search(values["q"]) if self.lookup else drive(**values)
            if not values.get("match"):
                cache.set(key, result, timeout=120)
        return Response(result, headers={"Cache-Control": "private, no-store"})
