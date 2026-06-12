"""
Reporting module (PRD §9): four GCF-compliance reports, each viewable on
screen and exportable as PDF / Excel; plus full-precision GeoJSON exports.

Viewing is open to all authenticated roles (VIEWER reads reports); exports
are gated to ADMIN + AUDITOR per the PRD role table.
"""
import json

from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import HttpResponse
from django.template.loader import render_to_string
from django.utils import timezone
from django.views import View
from django.views.generic import TemplateView

from apps.geo.models import RiskZone
from apps.projects.models import Project

from . import reports
from .views import AuditorAccessMixin


def pdf_response(request, template, context, filename):
    from weasyprint import HTML

    html = render_to_string(template, context, request=request)
    pdf = HTML(string=html, base_url=request.build_absolute_uri("/")).write_pdf()
    response = HttpResponse(pdf, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


def xlsx_response(build_sheet, filename):
    """build_sheet(worksheet, workbook) fills the sheet; returns response."""
    from openpyxl import Workbook
    from openpyxl.styles import Font

    wb = Workbook()
    ws = wb.active
    build_sheet(ws, wb)
    for cell in ws[1]:
        cell.font = Font(bold=True)
    response = HttpResponse(
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    wb.save(response)
    return response


class ReportHubView(LoginRequiredMixin, TemplateView):
    template_name = "management/reports/hub.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["years"] = list(range(timezone.localdate().year + 1, 2022, -1))
        ctx["cur_year"] = timezone.localdate().year
        return ctx


class _BaseReportView(LoginRequiredMixin, TemplateView):
    """format=html renders the screen page; pdf/xlsx export (ADMIN/AUDITOR)."""

    report_title = ""
    report_type = ""  # e.g. ANNUAL, BUDGET, RISK, SCORECARD
    body_template = ""
    filename = "report"

    def get_report_context(self):  # pragma: no cover - overridden
        raise NotImplementedError

    def export_allowed(self):
        u = self.request.user
        return getattr(u, "is_admin_role", False) or getattr(u, "is_auditor", False)

    def build_xlsx(self, ws, wb, data):  # pragma: no cover - overridden
        raise NotImplementedError

    def get(self, request, *args, **kwargs):
        fmt = request.GET.get("format", "html")
        data = self.get_report_context()
        from .models import SystemSettings
        base_ctx = {
            "title": self.report_title,
            "report_type": self.report_type,
            "data": data,
            "generated_at": timezone.now(),
            "generated_by": request.user.get_username(),
            "can_export": self.export_allowed(),
            "body_template": self.body_template,
            "system_settings": SystemSettings.load(),
        }
        if fmt == "pdf":
            if not self.export_allowed():
                return HttpResponse(status=403)
            return pdf_response(
                request, "management/reports/report_pdf.html", base_ctx,
                f"{self.filename}.pdf",
            )
        if fmt == "xlsx":
            if not self.export_allowed():
                return HttpResponse(status=403)
            return xlsx_response(
                lambda ws, wb: self.build_xlsx(ws, wb, data), f"{self.filename}.xlsx"
            )
        self.extra_context = base_ctx
        return super().get(request, *args, **kwargs)

    template_name = "management/reports/report_screen.html"


class AnnualReportView(_BaseReportView):
    report_title = "Annual Climate Project Report"
    report_type = "ANNUAL"
    body_template = "management/reports/_annual_body.html"

    @property
    def filename(self):
        return f"ccmis-annual-report-{self._year()}"

    def _year(self):
        try:
            return int(self.request.GET.get("year", timezone.localdate().year))
        except (TypeError, ValueError):
            return timezone.localdate().year

    def get_report_context(self):
        return reports.annual_report_data(self._year())

    def build_xlsx(self, ws, wb, data):
        ws.title = f"Annual {data['year']}"
        ws.append(["Municipality", "Projects", "Allocated (USD)", "Spent (USD)"])
        for r in data["by_muni"]:
            ws.append([
                r["project__municipality__name"], r["projects"],
                float(r["allocated"] or 0), float(r["spent"] or 0),
            ])
        ws.append(["TOTAL", data["project_count"], float(data["allocated"]), float(data["spent"])])


class BudgetReportView(_BaseReportView):
    report_title = "Budget Utilization Report"
    report_type = "BUDGET"
    body_template = "management/reports/_budget_body.html"

    @property
    def filename(self):
        y = self._year()
        return f"ccmis-budget-utilization{f'-{y}' if y else ''}"

    def _year(self):
        try:
            return int(self.request.GET["year"]) if self.request.GET.get("year") else None
        except (TypeError, ValueError):
            return None

    def get_report_context(self):
        fmt = self.request.GET.get("format", "html")
        if fmt == "html":
            page = self.request.GET.get("page", 1)
            return reports.budget_report_data(self._year(), page=page)
        return reports.budget_report_data(self._year())

    def get(self, request, *args, **kwargs):
        response = super().get(request, *args, **kwargs)
        if request.GET.get("format", "html") == "html" and hasattr(response, "context_data"):
            data = response.context_data["data"]
            response.context_data["page_obj"] = data.get("page_obj")
        return response

    def build_xlsx(self, ws, wb, data):
        ws.title = "Budget utilization"
        ws.append(["Project", "Municipality", "FY", "Funder", "Source",
                   "Allocated (USD)", "Spent (USD)", "Utilization %"])
        for r in data["rows"]:
            ws.append([r["project"], r["municipality"], r["fiscal_year"], r["funder"],
                       r["source"], float(r["allocated"]), float(r["spent"]),
                       r["utilization"] if r["utilization"] is not None else ""])
        ws.append(["TOTAL", "", "", "", "", float(data["total_allocated"]),
                   float(data["total_spent"]),
                   data["total_utilization"] if data["total_utilization"] is not None else ""])


class RiskReportView(_BaseReportView):
    report_title = "Risk Exposure Report"
    report_type = "RISK"
    body_template = "management/reports/_risk_body.html"
    filename = "ccmis-risk-exposure"

    def get_report_context(self):
        return reports.risk_report_data()

    def build_xlsx(self, ws, wb, data):
        ws.title = "Risk exposure"
        ws.append(["Hazard", "Risk zones", "High-risk zones", "Projects exposed",
                   "Budget exposed (USD)"])
        for h in data["hazards"]:
            ws.append([h["hazard"], h["zones"], h["high_zones"], h["projects"],
                       float(h["budget"])])
        ws2 = wb.create_sheet("High-risk projects")
        ws2.append(["Project", "Municipality", "Status", "Progress %"])
        for p in data["high_risk_projects"]:
            ws2.append([p.title, p.municipality.name, p.get_status_display(),
                        p.current_progress])


class ScorecardView(_BaseReportView):
    report_title = "Municipality Climate Scorecard"
    report_type = "SCORECARD"
    body_template = "management/reports/_scorecard_body.html"
    filename = "ccmis-municipality-scorecard"

    def get_report_context(self):
        return reports.scorecard_data()

    def build_xlsx(self, ws, wb, data):
        ws.title = "Scorecard"
        ws.append(["Municipality", "Projects", "Active", "Allocated (USD)",
                   "Spent (USD)", "Utilization %", "At risk", "Avg progress %",
                   "Need attention"])
        for r in data["rows"]:
            ws.append([r["municipality"], r["projects"], r["active"],
                       float(r["allocated"]), float(r["spent"]),
                       r["utilization"] if r["utilization"] is not None else "",
                       r["at_risk"], r["avg_progress"], r["attention"]])


class ProjectsGeoJSONExport(AuditorAccessMixin, View):
    """Full-precision project locations (PRD §9.2 GeoJSON export)."""

    def get(self, request):
        features = []
        for p in Project.objects.select_related("municipality").prefetch_related("updates"):
            features.append({
                "type": "Feature",
                "geometry": json.loads(p.location.geojson),
                "properties": {
                    "id": p.pk, "title": p.title, "status": p.status,
                    "municipality": p.municipality.name,
                    "budget_total": float(p.budget_total),
                    "progress": p.current_progress,
                    "tracking": p.tracking_status,
                },
            })
        payload = json.dumps({"type": "FeatureCollection", "features": features})
        response = HttpResponse(payload, content_type="application/geo+json")
        response["Content-Disposition"] = 'attachment; filename="ccmis-projects.geojson"'
        return response


class RiskZonesGeoJSONExport(AuditorAccessMixin, View):
    """Full-precision risk zone polygons (PRD §9.2 GeoJSON export)."""

    def get(self, request):
        features = []
        for z in RiskZone.objects.all():
            features.append({
                "type": "Feature",
                "geometry": json.loads(z.geometry.geojson),
                "properties": {
                    "id": z.pk, "name": z.name,
                    "risk_type": z.risk_type, "risk_level": z.risk_level,
                },
            })
        payload = json.dumps({"type": "FeatureCollection", "features": features})
        response = HttpResponse(payload, content_type="application/geo+json")
        response["Content-Disposition"] = 'attachment; filename="ccmis-risk-zones.geojson"'
        return response


class ExportTaskCreateView(LoginRequiredMixin, View):
    def post(self, request):
        u = request.user
        is_allowed = getattr(u, "is_admin_role", False) or getattr(u, "is_auditor", False)
        if not is_allowed:
            from django.core.exceptions import PermissionDenied
            raise PermissionDenied()

        report_type = request.POST.get("report_type", "BUDGET")
        fmt = request.POST.get("format", "PDF").upper()
        year = request.POST.get("year")
        if year:
            try:
                year = int(year)
            except ValueError:
                year = None

        base_url = request.build_absolute_uri("/")

        from .models import ExportTask
        task = ExportTask.objects.create(
            user=request.user,
            report_type=report_type,
            format=fmt,
            parameters={
                "year": year,
                "base_url": base_url,
            }
        )

        import threading
        from .reports import generate_export_task
        thread = threading.Thread(target=generate_export_task, args=(task.pk,))
        thread.daemon = True
        thread.start()

        from django.shortcuts import render
        return render(request, "management/reports/partials/export_progress.html", {"task": task})


class ExportTaskStatusView(LoginRequiredMixin, View):
    def get(self, request, pk):
        from .models import ExportTask
        from django.shortcuts import get_object_or_404, render
        task = get_object_or_404(ExportTask, pk=pk)
        if task.user != request.user and not getattr(request.user, "is_admin_role", False):
            from django.core.exceptions import PermissionDenied
            raise PermissionDenied()
        return render(request, "management/reports/partials/export_progress.html", {"task": task})


class ExportTaskDownloadView(LoginRequiredMixin, View):
    def get(self, request, pk):
        from .models import ExportTask
        from django.shortcuts import get_object_or_404
        from django.http import FileResponse, Http404
        task = get_object_or_404(ExportTask, pk=pk)
        if task.user != request.user and not getattr(request.user, "is_admin_role", False):
            from django.core.exceptions import PermissionDenied
            raise PermissionDenied()
        if task.status != "SUCCESS" or not task.result_file:
            raise Http404("Export is not ready or failed.")
        return FileResponse(task.result_file.open("rb"), as_attachment=True, filename=task.result_file.name.split("/")[-1])

