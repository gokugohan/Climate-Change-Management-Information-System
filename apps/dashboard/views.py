from django.contrib.auth.decorators import login_required
from django.db.models import Sum
from django.shortcuts import render

from apps.geo.models import AdministrativeArea, AdminLevel, RiskLevel, RiskType, RiskZone
from apps.projects.models import Budget, Project, ProjectStatus


@login_required
def national_map(request):
    """National GIS dashboard (PRD §7.1): full-width map with floating KPI
    cards and a layer/filter control panel. Map data comes from the API."""
    projects = Project.objects.all()
    budget = Budget.objects.aggregate(allocated=Sum("allocated_amount"))
    context = {
        "municipalities": AdministrativeArea.objects.filter(
            level=AdminLevel.MUNICIPALITY
        ).order_by("name"),
        "statuses": ProjectStatus.choices,
        "risk_types": RiskType.choices,
        "risk_levels": RiskLevel.choices,
        "kpi_projects": projects.count(),
        "kpi_at_risk": projects.in_any_risk_zone().count(),
        "kpi_risk_zones": RiskZone.objects.count(),
        "kpi_allocated": budget["allocated"] or 0,
    }
    return render(request, "dashboard/map.html", context)
