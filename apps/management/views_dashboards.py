"""
Dedicated analytical dashboards (PRD §7.3 Climate Risk, §7.4 Budget).
"""
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Count, Sum
from django.views.generic import TemplateView

from apps.geo.models import RiskZone
from apps.projects.models import Budget, Project

from . import reports


class RiskDashboardView(LoginRequiredMixin, TemplateView):
    """Climate Risk Dashboard (PRD §7.3): hazard exposure + high-risk list."""

    template_name = "management/risk_dashboard.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        data = reports.risk_report_data()
        at_risk_qs = Project.objects.in_any_risk_zone()
        at_risk = at_risk_qs.count()
        total = Project.objects.count()
        exposed_budget = Budget.objects.filter(project__in=at_risk_qs).aggregate(
            total=Sum("allocated_amount")
        )["total"] or 0

        ctx["kpi_zones"] = RiskZone.objects.count()
        ctx["kpi_at_risk"] = at_risk
        ctx["kpi_pct"] = round(at_risk * 100 / total) if total else 0
        ctx["kpi_budget"] = exposed_budget
        ctx["hazards"] = data["hazards"]
        ctx["high_risk_projects"] = data["high_risk_projects"][:10]
        ctx["high_risk_total"] = len(data["high_risk_projects"])

        ctx["chart_hazards"] = {
            "labels": [h["hazard"] for h in data["hazards"]],
            "projects": [h["projects"] for h in data["hazards"]],
            "budget": [float(h["budget"]) for h in data["hazards"]],
        }
        levels = list(
            RiskZone.objects.values("risk_level").annotate(n=Count("id")).order_by("risk_level")
        )
        ctx["chart_levels"] = {
            "labels": [r["risk_level"] for r in levels],
            "counts": [r["n"] for r in levels],
        }
        return ctx


class BudgetDashboardView(LoginRequiredMixin, TemplateView):
    """Budget Dashboard (PRD §7.4): national totals, per municipality, per
    donor, spending vs allocation."""

    template_name = "management/budget_dashboard.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        agg = Budget.objects.aggregate(
            allocated=Sum("allocated_amount"), spent=Sum("spent_amount")
        )
        allocated = agg["allocated"] or 0
        spent = agg["spent"] or 0
        ctx["kpi_allocated"] = allocated
        ctx["kpi_spent"] = spent
        ctx["kpi_utilization"] = round(float(spent) * 100 / float(allocated)) if allocated else 0
        ctx["kpi_funders"] = Budget.objects.filter(organization__isnull=False).values(
            "organization"
        ).distinct().count()

        by_muni = list(
            Budget.objects.values(
                "project__municipality__id", "project__municipality__name"
            )
            .annotate(allocated=Sum("allocated_amount"), spent=Sum("spent_amount"))
            .order_by("-allocated")
        )
        ctx["chart_muni"] = {
            "ids": [r["project__municipality__id"] for r in by_muni],
            "labels": [r["project__municipality__name"] for r in by_muni],
            "allocated": [float(r["allocated"] or 0) for r in by_muni],
            "spent": [float(r["spent"] or 0) for r in by_muni],
        }

        by_source = list(
            Budget.objects.values("funding_source")
            .annotate(allocated=Sum("allocated_amount"))
            .order_by("-allocated")
        )
        ctx["chart_source"] = {
            "labels": [r["funding_source"] for r in by_source],
            "allocated": [float(r["allocated"] or 0) for r in by_source],
        }

        by_org = list(
            Budget.objects.filter(organization__isnull=False)
            .values("organization__id", "organization__short_name")
            .annotate(allocated=Sum("allocated_amount"), spent=Sum("spent_amount"))
            .order_by("-allocated")
        )
        ctx["chart_org"] = {
            "ids": [r["organization__id"] for r in by_org],
            "labels": [r["organization__short_name"] for r in by_org],
            "allocated": [float(r["allocated"] or 0) for r in by_org],
            "spent": [float(r["spent"] or 0) for r in by_org],
        }

        by_fy = list(
            Budget.objects.values("fiscal_year")
            .annotate(allocated=Sum("allocated_amount"), spent=Sum("spent_amount"))
            .order_by("fiscal_year")
        )
        ctx["chart_fy"] = {
            "labels": [r["fiscal_year"] for r in by_fy],
            "allocated": [float(r["allocated"] or 0) for r in by_fy],
            "spent": [float(r["spent"] or 0) for r in by_fy],
        }

        ctx["top_projects"] = (
            Project.objects.select_related("municipality")
            .prefetch_related("budgets")
            .order_by("-budget_total")[:10]
        )
        return ctx
