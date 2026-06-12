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


class OfflineProjectUpdateSerializer(serializers.Serializer):
    """Accepts a single offline-queued progress update for sync."""
    client_id = serializers.UUIDField()
    project = serializers.PrimaryKeyRelatedField(queryset=Project.objects.all())
    progress_percent = serializers.IntegerField(min_value=0, max_value=100)
    notes = serializers.CharField(required=False, allow_blank=True, default="")
    update_date = serializers.DateField()
    latitude = serializers.FloatField(
        required=False, allow_null=True, default=None, min_value=-90, max_value=90
    )
    longitude = serializers.FloatField(
        required=False, allow_null=True, default=None, min_value=-180, max_value=180
    )
    attachment_base64 = serializers.CharField(required=False, allow_blank=True, default="")
    attachment_name = serializers.CharField(required=False, allow_blank=True, default="")


class MyProjectSerializer(serializers.ModelSerializer):
    """Lightweight project data for offline caching."""
    municipality_name = serializers.CharField(source="municipality.name", read_only=True)
    current_progress = serializers.SerializerMethodField()
    last_update_date = serializers.SerializerMethodField()

    class Meta:
        model = Project
        fields = [
            "id", "title", "status", "budget_total", "start_date", "end_date",
            "municipality_name", "current_progress", "last_update_date",
        ]

    def get_current_progress(self, obj):
        return obj.current_progress

    def get_last_update_date(self, obj):
        latest = obj.latest_update
        return str(latest.update_date) if latest else None
