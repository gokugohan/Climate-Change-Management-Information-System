from django.contrib import admin
from leaflet.admin import LeafletGeoAdmin

from .models import AdministrativeArea, RiskZone


@admin.register(AdministrativeArea)
class AdministrativeAreaAdmin(LeafletGeoAdmin):
    list_display = ("name", "level", "parent", "is_special_region")
    list_filter = ("level", "is_special_region")
    search_fields = ("name",)
    autocomplete_fields = ("parent",)


@admin.register(RiskZone)
class RiskZoneAdmin(LeafletGeoAdmin):
    list_display = ("name", "risk_type", "risk_level")
    list_filter = ("risk_type", "risk_level")
    search_fields = ("name",)
