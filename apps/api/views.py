from django.contrib.gis.geos import Point
from django.db.models import Count, Sum
from django.shortcuts import get_object_or_404
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.geo.models import AdministrativeArea, RiskZone
from apps.projects.models import Budget, Project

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


class RiskZoneViewSet(viewsets.ReadOnlyModelViewSet):
    """Read-only risk zones (PRD §6.2). Edited via the admin."""

    queryset = RiskZone.objects.all()
    serializer_class = RiskZoneSerializer
    permission_classes = [RoleBasedAccess]

    @action(detail=False, methods=["get"])
    def map(self, request):
        serializer = RiskZoneGeoSerializer(self.get_queryset(), many=True)
        return Response(serializer.data)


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
