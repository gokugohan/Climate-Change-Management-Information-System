import base64
import json
import mimetypes

from django.contrib.gis.geos import Point
from django.core.files.base import ContentFile
from django.contrib.gis.measure import D
from django.db.models import Count, Exists, OuterRef, Sum
from django.shortcuts import get_object_or_404
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.geo.models import AdministrativeArea, RiskZone
from apps.projects.models import Budget, Project, ProjectUpdate

from .permissions import RoleBasedAccess
from .serializers import (
    BudgetSerializer,
    ProjectGeoSerializer,
    ProjectSerializer,
    RiskZoneGeoSerializer,
    RiskZoneSerializer,
)


class ProjectViewSet(viewsets.ModelViewSet):
    """CRUD + spatial query endpoints for projects (PRD §6.1, §6.3)."""

    queryset = Project.objects.select_related("municipality", "created_by")
    serializer_class = ProjectSerializer
    permission_classes = [RoleBasedAccess]

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    @action(detail=False, methods=["get"])
    def map(self, request):
        """GeoJSON FeatureCollection of all project locations."""
        serializer = ProjectGeoSerializer(self.get_queryset(), many=True)
        return Response(serializer.data)

    @action(detail=False, methods=["get"])
    def nearby(self, request):
        """Projects within ?radius (metres) of ?lat,?lng. Rule 2."""
        try:
            lat = float(request.query_params["lat"])
            lng = float(request.query_params["lng"])
            radius = float(request.query_params.get("radius", 10000))
        except (KeyError, ValueError):
            raise ValidationError("Provide numeric lat, lng and optional radius (metres).")
        point = Point(lng, lat, srid=4326)
        qs = self.get_queryset().nearby(point, radius)
        page = self.paginate_queryset(qs)
        serializer = self.get_serializer(page or qs, many=True)
        return self.get_paginated_response(serializer.data) if page is not None else Response(serializer.data)

    @action(detail=False, methods=["get"], url_path="in-risk-zones")
    def in_risk_zones(self, request):
        """Projects located inside any RiskZone. Rule 1."""
        qs = self.get_queryset().in_any_risk_zone()
        page = self.paginate_queryset(qs)
        serializer = self.get_serializer(page or qs, many=True)
        return self.get_paginated_response(serializer.data) if page is not None else Response(serializer.data)

    @action(detail=False, methods=["get"], url_path="risk-exposure")
    def risk_exposure(self, request):
        """Projects inside risk zones, optionally filtered by type/level."""
        risk_type = request.query_params.get("risk_type")
        risk_level = request.query_params.get("risk_level")
        zones = RiskZone.objects.all()
        if risk_type:
            zones = zones.filter(risk_type=risk_type)
        if risk_level:
            zones = zones.filter(risk_level=risk_level)
        containing = zones.filter(geometry__contains=OuterRef("location"))
        qs = self.get_queryset().filter(Exists(containing))
        data = ProjectGeoSerializer(qs, many=True).data
        data["meta"] = {
            "count": qs.count(),
            "total_budget": float(qs.aggregate(t=Sum("budget_total"))["t"] or 0),
        }
        return Response(data)

    @action(detail=True, methods=["get"], url_path="buffer")
    def buffer_analysis(self, request, pk=None):
        """Buffer around a project's location; returns buffer polygon + intersecting risk zones."""
        project = self.get_object()
        try:
            radius = float(request.query_params.get("radius", 10000))
        except ValueError:
            raise ValidationError("radius must be a number (metres).")
        # ST_Buffer needs a projected CRS for metre accuracy.
        loc_proj = project.location.transform(3857, clone=True)
        buffer_proj = loc_proj.buffer(radius)
        buffer_4326 = buffer_proj.transform(4326, clone=True)
        # Risk zones intersecting the buffer
        zones = RiskZone.objects.filter(geometry__intersects=buffer_4326)
        zone_data = RiskZoneGeoSerializer(zones, many=True).data
        # Projects inside the buffer (excluding self)
        nearby = self.get_queryset().filter(
            location__distance_lte=(project.location, D(m=radius))
        ).exclude(pk=project.pk)
        proj_data = ProjectGeoSerializer(nearby, many=True).data
        return Response({
            "buffer": json.loads(buffer_4326.geojson),
            "risk_zones": zone_data,
            "projects": proj_data,
            "meta": {
                "center": [project.location.y, project.location.x],
                "radius_m": radius,
                "risk_zone_count": zones.count(),
                "nearby_project_count": nearby.count(),
            },
        })


class RiskZoneViewSet(viewsets.ReadOnlyModelViewSet):
    """Read-only risk zones (PRD §6.2). Edited via the admin."""

    queryset = RiskZone.objects.all()
    serializer_class = RiskZoneSerializer
    permission_classes = [RoleBasedAccess]

    @action(detail=False, methods=["get"])
    def map(self, request):
        qs = self.get_queryset()
        muni_id = request.query_params.get("municipality")
        if muni_id:
            area = AdministrativeArea.objects.filter(pk=muni_id).first()
            if area and area.geometry:
                qs = qs.filter(geometry__intersects=area.geometry)
        serializer = RiskZoneGeoSerializer(qs, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=["get"])
    def summary(self, request):
        """Aggregate risk zone stats, optionally filtered by municipality."""
        qs = self.get_queryset()
        muni_id = request.query_params.get("municipality")
        if muni_id:
            area = AdministrativeArea.objects.filter(pk=muni_id).first()
            if area and area.geometry:
                qs = qs.filter(geometry__intersects=area.geometry)
        by_type = list(qs.values("risk_type").annotate(count=Count("id")).order_by("risk_type"))
        by_level = list(qs.values("risk_level").annotate(count=Count("id")).order_by("risk_level"))
        # Projects exposed
        exposed = Project.objects.filter(
            Exists(qs.filter(geometry__contains=OuterRef("location")))
        )
        budget = Budget.objects.filter(project__in=exposed).aggregate(
            allocated=Sum("allocated_amount"), spent=Sum("spent_amount")
        )
        return Response({
            "total_zones": qs.count(),
            "by_type": by_type,
            "by_level": by_level,
            "exposed_projects": exposed.count(),
            "budget": {
                "allocated": float(budget["allocated"] or 0),
                "spent": float(budget["spent"] or 0),
            },
        })


class BudgetViewSet(viewsets.ModelViewSet):
    """Budgets + aggregation endpoints (PRD §6.4)."""

    queryset = Budget.objects.select_related("project", "project__municipality")
    serializer_class = BudgetSerializer
    permission_classes = [RoleBasedAccess]

    @action(detail=False, methods=["get"], url_path="by-municipality")
    def by_municipality(self, request):
        data = (
            self.get_queryset()
            .values("project__municipality__id", "project__municipality__name")
            .annotate(
                allocated=Sum("allocated_amount"),
                spent=Sum("spent_amount"),
            )
            .order_by("project__municipality__name")
        )
        return Response(list(data))

    @action(detail=False, methods=["get"])
    def summary(self, request):
        totals = self.get_queryset().aggregate(
            allocated=Sum("allocated_amount"), spent=Sum("spent_amount")
        )
        by_source = (
            self.get_queryset()
            .values("funding_source")
            .annotate(allocated=Sum("allocated_amount"), spent=Sum("spent_amount"))
            .order_by("funding_source")
        )
        return Response({"totals": totals, "by_source": list(by_source)})


class MunicipalityRiskSummaryView(APIView):
    """GET /api/municipalities/{id}/risk-summary/ — Rule 3 aggregation."""

    permission_classes = [RoleBasedAccess]

    def get(self, request, pk=None):
        area = get_object_or_404(AdministrativeArea, pk=pk)
        projects = Project.objects.for_municipality(area)
        at_risk = projects.in_any_risk_zone()
        budget = Budget.objects.filter(project__municipality=area).aggregate(
            allocated=Sum("allocated_amount"), spent=Sum("spent_amount")
        )
        by_status = projects.values("status").annotate(count=Count("id"))
        return Response(
            {
                "municipality": {"id": area.id, "name": area.name},
                "project_count": projects.count(),
                "at_risk_count": at_risk.count(),
                "budget": budget,
                "by_status": list(by_status),
            }
        )

class MyProjectsView(APIView):
    """GET /api/my-projects/ — lightweight project list for offline caching.

    Users who can write project data (ADMIN/OFFICER) get the full portfolio,
    since field officers report on projects they did not create; everyone
    else only sees their own projects.
    """
    permission_classes = [RoleBasedAccess]

    def get(self, request):
        from .serializers import MyProjectSerializer
        qs = Project.objects.select_related("municipality").prefetch_related("updates")
        if not getattr(request.user, "can_write_projects", False):
            qs = qs.filter(created_by=request.user)
        qs = qs.order_by("status", "title")
        # Field tracking targets ongoing work: hide fully executed projects.
        active = [p for p in qs if (p.current_progress or 0) < 100]
        data = MyProjectSerializer(active, many=True).data
        return Response(data)


class OfflineSyncView(APIView):
    """POST /api/sync/updates/ — batch-sync offline-queued progress updates.
    Deduplicates by client_id. Manual sync triggered by user."""
    permission_classes = [RoleBasedAccess]

    def post(self, request):
        from .serializers import OfflineProjectUpdateSerializer
        updates = request.data if isinstance(request.data, list) else [request.data]
        synced = []
        errors = []
        for item in updates:
            ser = OfflineProjectUpdateSerializer(data=item)
            if not ser.is_valid():
                errors.append({"client_id": str(item.get("client_id", "")), "errors": ser.errors})
                continue
            cid = ser.validated_data["client_id"]
            # Dedup: skip if already synced
            existing = ProjectUpdate.objects.filter(client_id=cid).first()
            if existing:
                synced.append({"client_id": str(cid), "server_id": existing.id, "status": "already_synced"})
                continue
            # Optional photo attachment (queued offline as base64)
            attachment = None
            b64 = ser.validated_data.get("attachment_base64")
            if b64:
                try:
                    # Accept both raw base64 and data: URLs
                    mime = ""
                    if b64.startswith("data:"):
                        header, _, b64 = b64.partition(",")
                        mime = header.split(";")[0][5:]
                    file_data = base64.b64decode(b64)
                    name = ser.validated_data.get("attachment_name") or ""
                    if not name:
                        ext = mimetypes.guess_extension(mime) or ".jpg"
                        name = f"{cid}{ext}"
                    attachment = ContentFile(file_data, name=name)
                except Exception:
                    errors.append({"client_id": str(cid), "errors": {"attachment_base64": ["Could not decode attachment."]}})
                    continue
            # Optional field GPS position
            location = None
            lat = ser.validated_data.get("latitude")
            lng = ser.validated_data.get("longitude")
            if lat is not None and lng is not None:
                location = Point(lng, lat, srid=4326)
            pu = ProjectUpdate.objects.create(
                project=ser.validated_data["project"],
                progress_percent=ser.validated_data["progress_percent"],
  