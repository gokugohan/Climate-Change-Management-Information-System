from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db import models
from django.db.models import Count, Sum
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.views import View
from django.views.generic import (
    CreateView,
    DeleteView,
    DetailView,
    ListView,
    TemplateView,
    UpdateView,
)

from apps.accounts.models import User
from apps.geo.models import AdministrativeArea, AdminLevel, RiskZone
from apps.projects.models import (
    Budget,
    Document,
    FundingOrganization,
    Project,
    ProjectStatus,
    ProjectUpdate,
    StrategicAlignment,
)

from .forms import (
    AdministrativeAreaForm,
    BudgetForm,
    DocumentForm,
    FundingOrganizationForm,
    ProjectForm,
    ProjectUpdateForm,
    RiskZoneForm,
    StrategicAlignmentForm,
    UserCreateForm,
    UserEditForm,
)
from .mixins import AdminRequiredMixin, RoleRequiredMixin, WriteRequiredMixin


# --------------------------------------------------------------------------- #
# Home
# --------------------------------------------------------------------------- #
class HomeView(LoginRequiredMixin, TemplateView):
    """Main dashboard: executive KPIs, what needs attention, and project
    delivery (progress lines, milestones, workload). Money charts live on
    the Budget dashboard; risk analytics on Climate Risk."""

    template_name = "management/home.html"

    def get_context_data(self, **kwargs):
        from django.utils import timezone

        ctx = super().get_context_data(**kwargs)
        today = timezone.localdate()
        portfolio = list(
            Project.objects.select_related("municipality").prefetch_related("updates")
        )
        severity = {"STALLED": 0, "BEHIND": 1, "NO_DATA": 2}
        attention = [p for p in portfolio if p.tracking_status in severity]
        attention.sort(key=lambda p: severity[p.tracking_status])

        budget = Budget.objects.aggregate(
            allocated=Sum("allocated_amount"), spent=Sum("spent_amount")
        )
        allocated = budget["allocated"] or 0
        spent = budget["spent"] or 0

        # Progress lines for the most recently reporting projects.
        reporting = [p for p in portfolio if p.updates.exists()][:6]
        dates = sorted(
            {u.update_date.isoformat() for p in reporting for u in p.updates.all()}
        )
        chart_progress = {
            "labels": dates,
            "series": [
                {
                    "label": p.title[:28],
                    "id": p.pk,  # drill-down target
                    "data": [
                        next(
                            (u.progress_percent for u in p.updates.all()
                             if u.update_date.isoformat() == d),
                            None,
                        )
                        for d in dates
                    ],
                }
                for p in reporting
            ],
        }

        counts = (
            Project.objects.values("municipality__id", "municipality__name")
            .annotate(n=Count("id"))
            .order_by("-n")[:6]
        )
        max_n = max((c["n"] for c in counts), default=1)
        workload = [
            {
                "id": c["municipality__id"],
                "name": c["municipality__name"],
                "n": c["n"],
                "pct": round(c["n"] * 100 / max_n),
                "high": c["n"] >= max_n and max_n > 1,
            }
            for c in counts
        ]

        upcoming = [p for p in portfolio if p.end_date and p.end_date >= today]
        upcoming.sort(key=lambda p: p.end_date)

        ctx.update(
            project_count=len(portfolio),
            active_count=sum(1 for p in portfolio if p.status == "ACTIVE"),
            completed_count=sum(1 for p in portfolio if p.status == "COMPLETED"),
            at_risk_count=Project.objects.in_any_risk_zone().count(),
            budget=budget,
            utilization=round(float(spent) * 100 / float(allocated)) if allocated else 0,
            attention_count=len(attention),
            attention_list=attention[:6],
            chart_progress=chart_progress,
            workload=workload,
            milestones=[
                {"project": p, "days_left": (p.end_date - today).days}
                for p in upcoming[:5]
            ],
            recent_updates=ProjectUpdate.objects.select_related("project")
            .order_by("-update_date", "-id")[:6],
        )
        return ctx


# --------------------------------------------------------------------------- #
# Projects
# --------------------------------------------------------------------------- #
class ProjectListView(LoginRequiredMixin, ListView):
    model = Project
    template_name = "management/project_list.html"
    context_object_name = "projects"
    paginate_by = 10
    PAGE_SIZES = [10, 25, 50, 100]

    def get_paginate_by(self, queryset):
        try:
            size = int(self.request.GET.get("page_size", self.paginate_by))
        except (TypeError, ValueError):
            return self.paginate_by
        return size if size in self.PAGE_SIZES else self.paginate_by

    def get_template_names(self):
        # HTMX requests get just the stats+table+pagination panel.
        if self.request.headers.get("HX-Request"):
            return ["management/partials/project_panel.html"]
        return [self.template_name]

    def get_queryset(self):
        qs = Project.objects.select_related("municipality").prefetch_related("updates")
        muni = self.request.GET.get("municipality")
        status = self.request.GET.get("status")
        q = self.request.GET.get("q", "").strip()
        if muni:
            qs = qs.filter(municipality_id=muni)
        if status:
            qs = qs.filter(status=status)
        if q:
            qs = qs.filter(
                models.Q(title__icontains=q)
                | models.Q(description__icontains=q)
                | models.Q(municipality__name__icontains=q)
            )
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["municipalities"] = AdministrativeArea.objects.filter(
            level=AdminLevel.MUNICIPALITY
        ).order_by("name")
        ctx["statuses"] = ProjectStatus.choices
        ctx["cur_municipality"] = self.request.GET.get("municipality", "")
        ctx["cur_status"] = self.request.GET.get("status", "")
        ctx["cur_q"] = self.request.GET.get("q", "")
        params = self.request.GET.copy()
        params.pop("page", None)
        ctx["extra_qs"] = params.urlencode()
        ctx["page_sizes"] = self.PAGE_SIZES
        ctx["cur_page_size"] = self.get_paginate_by(None)

        # Stats over the FILTERED queryset (all pages, not just this one).
        filtered = list(self.object_list)
        ctx["stat_total"] = len(filtered)
        ctx["stat_active"] = sum(1 for p in filtered if p.status == "ACTIVE")
        ctx["stat_completed"] = sum(1 for p in filtered if p.status == "COMPLETED")
        ctx["stat_attention"] = sum(
            1 for p in filtered if p.tracking_status in ("STALLED", "BEHIND", "NO_DATA")
        )
        ctx["stat_budget"] = sum(p.budget_total for p in filtered)
        return ctx


class ProjectDetailView(LoginRequiredMixin, DetailView):
    model = Project
    template_name = "management/project_detail.html"
    context_object_name = "project"

    def get_context_data(self, **kwargs):
        from django.utils import timezone

        ctx = super().get_context_data(**kwargs)
        project = self.object
        ctx["risk_zones"] = project.risk_zones()
        ctx["budgets"] = project.budgets.select_related("organization")
        ctx["updates"] = project.updates.all()
        ctx["documents"] = project.documents.all()
        ctx["alignments"] = project.alignments.all()
        ctx["loc"] = {"lng": project.location.x, "lat": project.location.y}
        # Progress timeline (chronological) for the chart.
        ctx["timeline"] = [
            {"date": u.update_date.isoformat(), "pct": u.progress_percent}
            for u in project.updates.order_by("update_date")
        ]
        # KPI strip helpers
        today = timezone.localdate()
        ctx["budget_allocated"] = sum(b.allocated_amount for b in ctx["budgets"])
        ctx["budget_spent"] = sum(b.spent_amount for b in ctx["budgets"])
        ctx["days_remaining"] = (
            (project.end_date - today).days
            if project.end_date and project.end_date >= today
            else None
        )
        return ctx


# --------------------------------------------------------------------------- #
# Progress tracking (climate-fund monitoring cockpit)
# --------------------------------------------------------------------------- #
class ProgressListView(LoginRequiredMixin, ListView):
    model = Project
    template_name = "management/progress_list.html"
    context_object_name = "projects"
    paginate_by = 10
    PAGE_SIZES = [10, 25, 50, 100]

    def get_paginate_by(self, queryset):
        try:
            size = int(self.request.GET.get("page_size", self.paginate_by))
        except (TypeError, ValueError):
            return self.paginate_by
        return size if size in self.PAGE_SIZES else self.paginate_by

    def get_template_names(self):
        if self.request.headers.get("HX-Request"):
            return ["management/partials/progress_panel.html"]
        return [self.template_name]

    def get_queryset(self):
        qs = (
            Project.objects.select_related("municipality")
            .prefetch_related("updates", "budgets__organization")
            .order_by("title")
        )
        status = self.request.GET.get("status", "ACTIVE")
        if status:
            qs = qs.filter(status=status)
        org = self.request.GET.get("org")
        if org:
            qs = qs.filter(budgets__organization_id=org).distinct()
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["funders"] = FundingOrganization.objects.filter(is_active=True)
        ctx["statuses"] = ProjectStatus.choices
        ctx["cur_status"] = self.request.GET.get("status", "ACTIVE")
        ctx["cur_org"] = self.request.GET.get("org", "")
        params = self.request.GET.copy()
        params.pop("page", None)
        ctx["extra_qs"] = params.urlencode()
        ctx["page_sizes"] = self.PAGE_SIZES
        ctx["cur_page_size"] = self.get_paginate_by(None)
        # KPI strip over the FULL filtered set (all pages).
        filtered = list(self.object_list)
        agg = Budget.objects.filter(project__in=filtered).aggregate(
            allocated=Sum("allocated_amount"), spent=Sum("spent_amount")
        )
        ctx["kpi_count"] = len(filtered)
        ctx["kpi_allocated"] = agg["allocated"] or 0
        ctx["kpi_spent"] = agg["spent"] or 0
        ctx["kpi_avg_progress"] = round(
            sum(p.current_progress for p in filtered) / len(filtered)
        ) if filtered else 0
        ctx["kpi_attention"] = sum(
            1 for p in filtered if p.tracking_status in ("STALLED", "BEHIND", "NO_DATA")
        )
        return ctx


# --------------------------------------------------------------------------- #
# Funding organizations (climate finance partners)
# --------------------------------------------------------------------------- #
class FunderListView(LoginRequiredMixin, ListView):
    """Climate finance partners ranked by committed amount, with
    utilization and share-of-portfolio context."""

    model = FundingOrganization
    template_name = "management/funder_list.html"
    context_object_name = "funders"

    def get_queryset(self):
        return FundingOrganization.objects.annotate(
            project_count=Count("budget_lines__project", distinct=True),
            allocated=Sum("budget_lines__allocated_amount"),
            spent=Sum("budget_lines__spent_amount"),
        ).order_by(models.F("allocated").desc(nulls_last=True), "name")

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        funders = list(ctx["funders"])
        total_allocated = sum(float(f.allocated or 0) for f in funders)
        total_spent = sum(float(f.spent or 0) for f in funders)
        for f in funders:
            allocated = float(f.allocated or 0)
            f.utilization = round(float(f.spent or 0) * 100 / allocated) if allocated else None
            f.share = round(allocated * 100 / total_allocated) if total_allocated else 0
        ctx["funders"] = funders
        ctx["kpi_partners"] = len(funders)
        ctx["kpi_active"] = sum(1 for f in funders if f.project_count)
        ctx["kpi_allocated"] = total_allocated
        ctx["kpi_spent"] = total_spent
        return ctx


class FunderProjectsView(LoginRequiredMixin, View):
    """JSON: projects funded by one organization (offcanvas drill-down),
    with the partner's committed/spent amounts per project."""

    def get(self, request, pk):
        org = get_object_or_404(FundingOrganization, pk=pk)
        projects = (
            Project.objects.filter(budgets__organization=org)
            .distinct()
            .select_related("municipality")
            .prefetch_related("updates")
            .annotate(
                org_allocated=Sum(
                    "budgets__allocated_amount",
                    filter=models.Q(budgets__organization=org),
                ),
                org_spent=Sum(
                    "budgets__spent_amount",
                    filter=models.Q(budgets__organization=org),
                ),
            )
            .order_by("-org_allocated")
        )
        return JsonResponse({
            "org": {
                "id": org.pk,
                "name": org.name,
                "short_name": org.short_name,
                "type": org.get_org_type_display(),
            },
            "projects": [
                {
                    "id": p.pk,
                    "title": p.title,
                    "municipality": p.municipality.name,
                    "status": p.get_status_display(),
                    "progress": p.current_progress,
                    "allocated": float(p.org_allocated or 0),
                    "spent": float(p.org_spent or 0),
                }
                for p in projects
            ],
        })


class FunderCreateView(AdminRequiredMixin, CreateView):
    model = FundingOrganization
    form_class = FundingOrganizationForm
    template_name = "management/simple_form.html"
    success_url = reverse_lazy("management:funder-list")
    extra_context = {"title": "New funding organization"}

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["back_url"] = self.success_url
        return ctx


class FunderUpdateView(AdminRequiredMixin, UpdateView):
    model = FundingOrganization
    form_class = FundingOrganizationForm
    template_name = "management/simple_form.html"
    success_url = reverse_lazy("management:funder-list")
    extra_context = {"title": "Edit funding organization"}

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["back_url"] = self.success_url
        return ctx


class FunderDeleteView(AdminRequiredMixin, DeleteView):
    model = FundingOrganization
    template_name = "management/confirm_delete.html"
    success_url = reverse_lazy("management:funder-list")


class ProjectCreateView(WriteRequiredMixin, CreateView):
    model = Project
    form_class = ProjectForm
    template_name = "management/project_form.html"

    def form_valid(self, form):
        form.instance.created_by = self.request.user
        messages.success(self.request, "Project created.")
        return super().form_valid(form)

    def get_success_url(self):
        return reverse("management:project-detail", args=[self.object.pk])

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["back_url"] = reverse("management:project-list")
        return ctx


class ProjectUpdateView(WriteRequiredMixin, UpdateView):
    model = Project
    form_class = ProjectForm
    template_name = "management/project_form.html"

    def form_valid(self, form):
        messages.success(self.request, "Project updated.")
        return super().form_valid(form)

    def get_success_url(self):
        return reverse("management:project-detail", args=[self.object.pk])

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["back_url"] = reverse("management:project-detail", args=[self.object.pk])
        return ctx


class ProjectDeleteView(AdminRequiredMixin, DeleteView):
    model = Project
    template_name = "management/confirm_delete.html"
    success_url = reverse_lazy("management:project-list")

    def form_valid(self, form):
        messages.success(self.request, "Project deleted.")
        return super().form_valid(form)


# --------------------------------------------------------------------------- #
# Project sub-objects (Budget / Update / Document / Alignment)
# Created against a parent project; edited/deleted by their own pk.
# --------------------------------------------------------------------------- #
class _ProjectChildCreateView(WriteRequiredMixin, CreateView):
    """Create a child object attached to a project given in the URL.

    HTMX requests render the form into the project-detail offcanvas and, on
    success, trigger a client refresh; plain requests fall back to the
    full-page form.
    """

    template_name = "management/simple_form.html"
    form_title = ""

    def dispatch(self, request, *args, **kwargs):
        self.project = get_object_or_404(Project, pk=kwargs["project_pk"])
        return super().dispatch(request, *args, **kwargs)

    def get_template_names(self):
        if self.request.headers.get("HX-Request"):
            return ["management/partials/offcanvas_form.html"]
        return [self.template_name]

    def form_valid(self, form):
        form.instance.project = self.project
        if self.request.headers.get("HX-Request"):
            form.save()
            messages.success(self.request, f"{self.form_title} — saved.")
            return HttpResponse(status=204, headers={"HX-Refresh": "true"})
        return super().form_valid(form)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["title"] = self.form_title
        ctx["back_url"] = self.get_success_url()
        return ctx

    def get_success_url(self):
        return reverse("management:project-detail", args=[self.project.pk])


class BudgetCreateView(_ProjectChildCreateView):
    model = Budget
    form_class = BudgetForm
    form_title = "Add budget line"

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["project"] = self.project
        return kwargs


class ProjectUpdateCreateView(_ProjectChildCreateView):
    model = ProjectUpdate
    form_class = ProjectUpdateForm
    form_title = "Add progress update"


class DocumentCreateView(_ProjectChildCreateView):
    model = Document
    form_class = DocumentForm
    form_title = "Attach document"


class AlignmentCreateView(_ProjectChildCreateView):
    model = StrategicAlignment
    form_class = StrategicAlignmentForm
    form_title = "Add strategic alignment"


class _ProjectChildUpdateView(WriteRequiredMixin, UpdateView):
    """Edit a project child record in the detail-page offcanvas (HTMX) with
    a full-page fallback."""

    template_name = "management/simple_form.html"
    form_title = ""

    def get_template_names(self):
        if self.request.headers.get("HX-Request"):
            return ["management/partials/offcanvas_form.html"]
        return [self.template_name]

    def form_valid(self, form):
        if self.request.headers.get("HX-Request"):
            form.save()
            messages.success(self.request, f"{self.form_title} — saved.")
            return HttpResponse(status=204, headers={"HX-Refresh": "true"})
        return super().form_valid(form)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["title"] = self.form_title
        ctx["back_url"] = self.get_success_url()
        return ctx

    def get_success_url(self):
        return reverse("management:project-detail", args=[self.object.project_id])


class BudgetUpdateView(_ProjectChildUpdateView):
    """The form derives the project from the instance, so the fiscal-year
    window validation applies on edit too."""

    model = Budget
    form_class = BudgetForm
    form_title = "Edit budget line"


class ProjectUpdateUpdateView(_ProjectChildUpdateView):
    model = ProjectUpdate
    form_class = ProjectUpdateForm
    form_title = "Edit progress report"


class _ProjectChildDeleteView(WriteRequiredMixin, DeleteView):
    """HTMX deletes (hx-post + hx-confirm) skip the confirm page; plain
    requests still get it as a fallback."""

    template_name = "management/confirm_delete.html"

    def form_valid(self, form):
        if self.request.headers.get("HX-Request"):
            self.object.delete()
            messages.success(self.request, "Record deleted.")
            return HttpResponse(status=204, headers={"HX-Refresh": "true"})
        return super().form_valid(form)

    def get_success_url(self):
        return reverse("management:project-detail", args=[self.object.project_id])


class BudgetDeleteView(_ProjectChildDeleteView):
    model = Budget


class ProjectUpdateDeleteView(_ProjectChildDeleteView):
    model = ProjectUpdate


class DocumentDeleteView(_ProjectChildDeleteView):
    model = Document


class AlignmentDeleteView(_ProjectChildDeleteView):
    model = StrategicAlignment


# --------------------------------------------------------------------------- #
# Risk zones (ADMIN only)
# --------------------------------------------------------------------------- #
class RiskZoneListView(LoginRequiredMixin, ListView):
    """Risk zones: split map + list with hazard/level filters and
    per-zone project exposure."""

    model = RiskZone
    template_name = "management/riskzone_list.html"
    context_object_name = "riskzones"
    paginate_by = 10
    PAGE_SIZES = [10, 25, 50, 100]

    def get_paginate_by(self, queryset):
        try:
            size = int(self.request.GET.get("page_size", self.paginate_by))
        except (TypeError, ValueError):
            return self.paginate_by
        return size if size in self.PAGE_SIZES else self.paginate_by

    def get_template_names(self):
        if self.request.headers.get("HX-Request"):
            return ["management/partials/riskzone_panel.html"]
        return [self.template_name]

    def get_queryset(self):
        qs = RiskZone.objects.all().order_by("risk_type", "name")
        rtype = self.request.GET.get("type")
        level = self.request.GET.get("level")
        muni = self.request.GET.get("municipality")
        q = self.request.GET.get("q", "").strip()
        if rtype:
            qs = qs.filter(risk_type=rtype)
        if level:
            qs = qs.filter(risk_level=level)
        if muni:
            from apps.geo.models import AdministrativeArea
            area = AdministrativeArea.objects.filter(pk=muni).first()
            if area and area.geometry:
                qs = qs.filter(geometry__intersects=area.geometry)
        if q:
            qs = qs.filter(name__icontains=q)
        return qs

    def get_context_data(self, **kwargs):
        from apps.geo.models import RiskLevel, RiskType, AdministrativeArea, AdminLevel

        ctx = super().get_context_data(**kwargs)
        ctx["risk_types"] = RiskType.choices
        ctx["risk_levels"] = RiskLevel.choices
        ctx["municipalities"] = AdministrativeArea.objects.filter(level=AdminLevel.MUNICIPALITY).order_by("name")
        ctx["cur_type"] = self.request.GET.get("type", "")
        ctx["cur_level"] = self.request.GET.get("level", "")
        ctx["cur_municipality"] = self.request.GET.get("municipality", "")
        ctx["cur_q"] = self.request.GET.get("q", "")
        params = self.request.GET.copy()
        params.pop("page", None)
        ctx["extra_qs"] = params.urlencode()
        ctx["page_sizes"] = self.PAGE_SIZES
        ctx["cur_page_size"] = self.get_paginate_by(None)

        muni_id = self.request.GET.get("municipality")

        # Per-row exposure for the visible page (spatial query per zone).
        for zone in ctx["riskzones"]:
            p_qs = Project.objects.filter(location__within=zone.geometry)
            if muni_id:
                p_qs = p_qs.filter(municipality_id=muni_id)
            zone.projects_in = p_qs.count()

        # KPI strip over the FULL filtered set.
        filtered = self.object_list
        exposed = Project.objects.filter(
            models.Exists(
                filtered.filter(geometry__contains=models.OuterRef("location"))
            )
        )
        if muni_id:
            exposed = exposed.filter(municipality_id=muni_id)
        ctx["kpi_zones"] = filtered.count()
        ctx["kpi_high"] = filtered.filter(risk_level="HIGH").count()
        ctx["kpi_exposed"] = exposed.count()
        ctx["kpi_budget"] = Budget.objects.filter(project__in=exposed).aggregate(
            total=Sum("allocated_amount")
        )["total"] or 0
        return ctx


class RiskZoneProjectsView(LoginRequiredMixin, View):
    """JSON: projects located inside one risk zone (offcanvas drill-down)."""

    def get(self, request, pk):
        zone = get_object_or_404(RiskZone, pk=pk)
        projects = (
            Project.objects.filter(location__within=zone.geometry)
            .select_related("municipality")
            .prefetch_related("updates")
            .order_by("title")
        )
        muni_id = request.GET.get("municipality")
        if muni_id:
            projects = projects.filter(municipality_id=muni_id)
        return JsonResponse({
            "zone": {
                "id": zone.pk,
                "name": zone.name,
                "type": zone.get_risk_type_display(),
                "level": zone.get_risk_level_display(),
                "level_code": zone.risk_level,
            },
            "projects": [
                {
                    "id": p.pk,
                    "title": p.title,
                    "municipality": p.municipality.name,
                    "status": p.get_status_display(),
                    "progress": p.current_progress,
                    "tracking": p.tracking_status,
                }
                for p in projects
            ],
        })


class RiskZoneCreateView(AdminRequiredMixin, CreateView):
    model = RiskZone
    form_class = RiskZoneForm
    template_name = "management/geo_form.html"
    success_url = reverse_lazy("management:riskzone-list")
    extra_context = {"title": "New risk zone"}

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["back_url"] = self.success_url
        return ctx


class RiskZoneUpdateView(AdminRequiredMixin, UpdateView):
    model = RiskZone
    form_class = RiskZoneForm
    template_name = "management/geo_form.html"
    success_url = reverse_lazy("management:riskzone-list")
    extra_context = {"title": "Edit risk zone"}

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["back_url"] = self.success_url
        return ctx


class RiskZoneDeleteView(AdminRequiredMixin, DeleteView):
    model = RiskZone
    template_name = "management/confirm_delete.html"
    success_url = reverse_lazy("management:riskzone-list")


# --------------------------------------------------------------------------- #
# Administrative areas / boundaries (ADMIN only)
# --------------------------------------------------------------------------- #
class AreaListView(LoginRequiredMixin, ListView):
    """Municipality overview: posts/sucos are explored via the offcanvas."""

    model = AdministrativeArea
    template_name = "management/area_list.html"
    context_object_name = "municipalities"

    def get_queryset(self):
        qs = (
            AdministrativeArea.objects.filter(level=AdminLevel.MUNICIPALITY)
            .annotate(
                post_count=Count("children", distinct=True),
                suco_count=Count("children__children", distinct=True),
                project_count=Count("projects", distinct=True),
            )
            .order_by("name")
        )
        q = self.request.GET.get("q")
        if q:
            qs = qs.filter(models.Q(name__icontains=q) | models.Q(code__icontains=q))
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["cur_q"] = self.request.GET.get("q", "")
        ctx["total_posts"] = AdministrativeArea.objects.filter(
            level=AdminLevel.ADMIN_POST
        ).count()
        ctx["total_sucos"] = AdministrativeArea.objects.filter(
            level=AdminLevel.SUCO
        ).count()
        ctx["total_special"] = AdministrativeArea.objects.filter(
            is_special_region=True
        ).count()
        ctx["total_projects"] = Project.objects.count()
        return ctx


class AreaBoundariesView(LoginRequiredMixin, View):
    """GeoJSON FeatureCollection of municipality boundaries (simplified for
    fast map rendering) with post/suco counts in the properties."""

    def get(self, request):
        import json as _json

        features = []
        qs = (
            AdministrativeArea.objects.filter(level=AdminLevel.MUNICIPALITY)
            .annotate(
                post_count=Count("children", distinct=True),
                suco_count=Count("children__children", distinct=True),
            )
            .order_by("name")
        )
        budget_by_muni = {
            row["project__municipality"]: float(row["total"] or 0)
            for row in Budget.objects.values("project__municipality").annotate(
                total=Sum("allocated_amount")
            )
        }
        projects_by_muni = {
            row["municipality"]: row["n"]
            for row in Project.objects.values("municipality").annotate(n=Count("id"))
        }
        for m in qs:
            if m.geometry is None:
                continue
            geom = m.geometry.simplify(0.004, preserve_topology=True)
            features.append(
                {
                    "type": "Feature",
                    "geometry": _json.loads(geom.geojson),
                    "properties": {
                        "id": m.pk,
                        "name": m.name,
                        "code": m.code,
                        "is_special_region": m.is_special_region,
                        "post_count": m.post_count,
                        "suco_count": m.suco_count,
                        "project_count": projects_by_muni.get(m.pk, 0),
                        "budget_allocated": budget_by_muni.get(m.pk, 0),
                    },
                }
            )
        return JsonResponse({"type": "FeatureCollection", "features": features})


class AreaChildrenView(LoginRequiredMixin, View):
    """JSON: a municipality's administrative posts, each with its sucos."""

    def get(self, request, pk):
        muni = get_object_or_404(
            AdministrativeArea, pk=pk, level=AdminLevel.MUNICIPALITY
        )
        posts = muni.children.order_by("name").prefetch_related("children")
        return JsonResponse(
            {
                "municipality": {
                    "id": muni.pk,
                    "name": muni.name,
                    "code": muni.code,
                    "is_special_region": muni.is_special_region,
                },
                "posts": [
                    {
                        "id": post.pk,
                        "name": post.name,
                        "code": post.code,
                        "sucos": [
                            {"id": s.pk, "name": s.name, "code": s.code}
                            for s in sorted(post.children.all(), key=lambda s: s.name)
                        ],
                    }
                    for post in posts
                ],
            }
        )


class AreaCreateView(AdminRequiredMixin, CreateView):
    model = AdministrativeArea
    form_class = AdministrativeAreaForm
    template_name = "management/geo_form.html"
    success_url = reverse_lazy("management:area-list")
    extra_context = {"title": "New administrative area"}

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["back_url"] = self.success_url
        return ctx


class AreaUpdateView(AdminRequiredMixin, UpdateView):
    model = AdministrativeArea
    form_class = AdministrativeAreaForm
    template_name = "management/geo_form.html"
    success_url = reverse_lazy("management:area-list")
    extra_context = {"title": "Edit administrative area"}

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["back_url"] = self.success_url
        return ctx


class AreaDeleteView(AdminRequiredMixin, DeleteView):
    model = AdministrativeArea
    template_name = "management/confirm_delete.html"
    success_url = reverse_lazy("management:area-list")


# --------------------------------------------------------------------------- #
# System settings (ADMIN only)
# --------------------------------------------------------------------------- #
class SystemSettingsView(AdminRequiredMixin, UpdateView):
    """Edit the operator-tunable system parameters (singleton)."""

    template_name = "management/settings.html"

    def get_form_class(self):
        from .forms import SystemSettingsForm

        return SystemSettingsForm

    def get_object(self, queryset=None):
        from .models import SystemSettings

        return SystemSettings.load()

    def form_valid(self, form):
        messages.success(self.request, "Settings saved. Changes are recorded in the audit trail.")
        return super().form_valid(form)

    def get_success_url(self):
        return reverse("management:settings")


# --------------------------------------------------------------------------- #
# Audit trail (ADMIN + AUDITOR)
# --------------------------------------------------------------------------- #
class AuditorAccessMixin(RoleRequiredMixin):
    """ADMIN (implicit) and AUDITOR may view audit data."""

    allowed_roles = ("AUDITOR",)


class AuditTrailView(AuditorAccessMixin, TemplateView):
    """Merged change history across audited models + authentication events.
    PRD §8.2: audit logs for project updates, budget changes, GIS edits."""

    template_name = "management/audit_trail.html"
    LIMIT = 300

    @staticmethod
    def audited_models():
        from apps.accounts.models import User as UserModel
        from apps.geo.models import AdministrativeArea as Area
        from apps.geo.models import RiskZone as Zone
        from apps.management.models import SystemSettings

        return {
            "settings": ("System settings", SystemSettings),
            "project": ("Project", Project),
            "budget": ("Budget line", Budget),
            "update": ("Progress report", ProjectUpdate),
            "document": ("Document", Document),
            "alignment": ("Strategic alignment", StrategicAlignment),
            "funder": ("Funding organization", FundingOrganization),
            "riskzone": ("Risk zone", Zone),
            "area": ("Administrative area", Area),
            "user": ("User", UserModel),
        }

    # Noise / unreadable fields excluded from displayed diffs.
    DIFF_EXCLUDE = ["updated_at", "created_at"]
    GEOMETRY_FIELDS = {"geometry", "location"}

    @staticmethod
    def _fmt(value):
        if value is None or value == "":
            return "—"
        text = str(value)
        return text[:60] + "…" if len(text) > 60 else text

    def _changes_for(self, h):
        """Field-level diff vs the previous version: field, old → new."""
        prev = h.prev_record
        if prev is None:
            return []
        changes = []
        for ch in h.diff_against(prev, excluded_fields=self.DIFF_EXCLUDE).changes:
            if ch.field in self.GEOMETRY_FIELDS:
                changes.append({"field": ch.field, "old": "(geometry)", "new": "(modified)"})
            else:
                changes.append({
                    "field": ch.field,
                    "old": self._fmt(ch.old),
                    "new": self._fmt(ch.new),
                })
        return changes

    def collect_entries(self):
        models_map = self.audited_models()
        sel_model = self.request.GET.get("model", "")
        sel_action = self.request.GET.get("action", "")
        sel_user = self.request.GET.get("user", "")

        keys = [sel_model] if sel_model in models_map else models_map.keys()
        entries = []
        for key in keys:
            label, model = models_map[key]
            qs = model.history.select_related("history_user")
            if sel_action in ("+", "~", "-"):
                qs = qs.filter(history_type=sel_action)
            if sel_user:
                qs = qs.filter(history_user_id=sel_user)
            for h in qs.order_by("-history_date")[: self.LIMIT]:
                entries.append({
                    "date": h.history_date,
                    "model": label,
                    "object": str(h.instance) if h.history_type != "-" else
                              (str(h.instance) or f"#{h.id}"),
                    "action": {"+": "Created", "~": "Changed", "-": "Deleted"}[h.history_type],
                    "type": h.history_type,
                    "user": h.history_user.get_username() if h.history_user else "—",
                    "record": h,
                })
        entries.sort(key=lambda e: e["date"], reverse=True)
        entries = entries[: self.LIMIT]
        # Diffs only for the displayed "Changed" rows (one query each).
        for e in entries:
            e["changes"] = self._changes_for(e["record"]) if e["type"] == "~" else []
            e.pop("record")
        return entries

    def get(self, request, *args, **kwargs):
        if request.GET.get("export") == "csv":
            import csv

            response = HttpResponse(content_type="text/csv")
            response["Content-Disposition"] = 'attachment; filename="ccmis-audit-trail.csv"'
            writer = csv.writer(response)
            writer.writerow(["timestamp", "model", "object", "action", "user", "changes"])
            for e in self.collect_entries():
                changes = "; ".join(
                    f"{c['field']}: {c['old']} -> {c['new']}" for c in e["changes"]
                )
                writer.writerow([
                    e["date"].isoformat(), e["model"], e["object"],
                    e["action"], e["user"], changes,
                ])
            return response
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        from apps.accounts.models import AuthEvent

        ctx = super().get_context_data(**kwargs)
        ctx["entries"] = self.collect_entries()
        ctx["models_map"] = [(k, v[0]) for k, v in self.audited_models().items()]
        ctx["users"] = User.objects.order_by("username")
        ctx["cur_model"] = self.request.GET.get("model", "")
        ctx["cur_action"] = self.request.GET.get("action", "")
        ctx["cur_user"] = self.request.GET.get("user", "")
        ctx["auth_events"] = AuthEvent.objects.select_related("user")[:50]
        return ctx


# --------------------------------------------------------------------------- #
# Users & roles (ADMIN only)
# --------------------------------------------------------------------------- #
class UserListView(AdminRequiredMixin, ListView):
    model = User
    template_name = "management/user_list.html"
    context_object_name = "users"


class UserCreateView(AdminRequiredMixin, CreateView):
    model = User
    form_class = UserCreateForm
    template_name = "management/simple_form.html"
    success_url = reverse_lazy("management:user-list")
    extra_context = {"title": "New user"}

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["back_url"] = self.success_url
        return ctx


class UserUpdateView(AdminRequiredMixin, UpdateView):
    model = User
    form_class = UserEditForm
    template_name = "management/simple_form.html"
    success_url = reverse_lazy("management:user-list")
    extra_context = {"title": "Edit user"}

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["back_url"] = self.success_url
        return ctx


class UserDeleteView(AdminRequiredMixin, DeleteView):
    model = User
    template_name = "management/confirm_delete.html"
    success_url = reverse_lazy("management:user-list")

    def form_valid(self, form):
        if self.get_object().pk == self.request.user.pk:
            messages.error(self.request, "You cannot delete your own account.")
            return redirect("management:user-list")
        return super().form_valid(form)


class OfflineTrackerView(LoginRequiredMixin, TemplateView):
    template_name = "management/offline_tracker.html"
