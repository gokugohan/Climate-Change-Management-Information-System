from django.contrib import admin
from django.utils.translation import gettext_lazy as _
from leaflet.admin import LeafletGeoAdmin

from .models import (
    Budget,
    Document,
    FundingOrganization,
    Project,
    ProjectUpdate,
    StrategicAlignment,
)


@admin.register(FundingOrganization)
class FundingOrganizationAdmin(admin.ModelAdmin):
    list_display = ("name", "short_name", "org_type", "is_active")
    list_filter = ("org_type", "is_active")
    search_fields = ("name", "short_name")


class BudgetInline(admin.TabularInline):
    model = Budget
    extra = 1


class ProjectUpdateInline(admin.TabularInline):
    model = ProjectUpdate
    extra = 0


class DocumentInline(admin.TabularInline):
    model = Document
    extra = 0


class StrategicAlignmentInline(admin.TabularInline):
    model = StrategicAlignment
    extra = 0


@admin.register(Project)
class ProjectAdmin(LeafletGeoAdmin):
    list_display = ("title", "status", "municipality", "budget_total", "at_risk")
    list_filter = ("status", "municipality")
    search_fields = ("title", "description")
    autocomplete_fields = ("municipality",)
    readonly_fields = ("created_by", "created_at", "updated_at")
    inlines = [BudgetInline, ProjectUpdateInline, StrategicAlignmentInline, DocumentInline]

    @admin.display(boolean=True, description=_("at risk"))
    def at_risk(self, obj):
        return obj.is_at_risk()

    def save_model(self, request, obj, form, change):
        if not change and obj.created_by_id is None:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)


@admin.register(Budget)
class BudgetAdmin(admin.ModelAdmin):
    list_display = ("project", "fiscal_year", "funding_source", "allocated_amount", "spent_amount")
    list_filter = ("funding_source", "fiscal_year")
