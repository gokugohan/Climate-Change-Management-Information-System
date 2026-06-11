from rest_framework import serializers
from rest_framework_gis.serializers import GeoFeatureModelSerializer

from apps.geo.models import AdministrativeArea, RiskZone
from apps.projects.models import (
    Budget,
    Document,
    Project,
    ProjectUpdate,
    StrategicAlignment,
)


class BudgetSerializer(serializers.ModelSerializer):
    organization_name = serializers.CharField(source="organization.name", read_only=True)

    class Meta:
        model = Budget
        fields = [
            "id", "project", "fiscal_year", "allocated_amount",
            "spent_amount", "funding_source", "organization", "organization_name",
        ]


class ProjectUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProjectUpdate
        fields = ["id", "project", "progress_percent", "notes", "update_date", "attachment"]


class DocumentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Document
        fields = ["id", "project", "file", "document_type", "uploaded_at"]


class StrategicAlignmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = StrategicAlignment
        fields = ["id", "project", "framework", "reference"]


class ProjectSerializer(serializers.ModelSerializer):
    """Standard read/write serializer. ``location`` accepts GeoJSON geometry."""

    is_at_risk = serializers.SerializerMethodField()
    budgets = BudgetSerializer(many=True, read_only=True)
    alignments = StrategicAlignmentSerializer(many=True, read_only=True)

    class Meta:
        model = Project
        fields = [
            "id", "title", "description", "budget_total", "start_date", "end_date",
            "status", "location", "municipality", "created_by", "created_at",
            "is_at_risk", "budgets", "alignments",
        ]
        read_only_fields = ["created_by", "created_at"]

    def get_is_at_risk(self, obj) -> bool:
        return obj.is_at_risk()

    def validate(self, attrs):
        instance = Project(**{**self._existing(), **attrs})
        instance.clean()
        return attrs

    def _existing(self):
        if self.instance is None:
            return {}
        return {
            "location": self.instance.location,
            "municipality": self.instance.municipality,
            "start_date": self.instance.start_date,
            "end_date": self.instance.end_date,
        }


class ProjectGeoSerializer(GeoFeatureModelSerializer):
    """GeoJSON FeatureCollection for the map endpoint (PRD §6.2)."""

    municipality_name = serializers.CharField(source="municipality.name", read_only=True)

    class Meta:
        model = Project
        geo_field = "location"
        fields = ["id", "title", "status", "budget_total", "municipality", "municipality_name"]


class RiskZoneSerializer(serializers.ModelSerializer):
    class Meta:
        model = RiskZone
        fields = ["id", "name", "risk_type", "risk_level"]


class RiskZoneGeoSerializer(GeoFeatureModelSerializer):
    class Meta:
        model = RiskZone
        geo_field = "geometry"
        fields = ["id", "name", "risk_type", "risk_level"]


class AdministrativeAreaSerializer(serializers.ModelSerializer):
    class Meta:
        model = AdministrativeArea
        fields = ["id", "name", "level", "parent", "is_special_region"]
