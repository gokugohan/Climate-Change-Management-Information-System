"""
Report data builders (PRD §9 — GCF compliance reporting).

Each builder returns plain dicts/lists so the same payload can feed the HTML
view, the WeasyPrint PDF and the openpyxl Excel renderers.
"""
from django.db.models import Count, Exists, OuterRef, Q, Sum
from django.utils import timezone

from apps.geo.models import AdminLevel, AdministrativeArea, RiskLevel, RiskType, RiskZone
from apps.projects.models import Budget, Project


def _pct(spent, allocated):
    return round(float(spent or 0) * 100 / float(allocated)) if allocated else None


def annual_report_data(year: int) -> dict:
    """Annual climate project report for one calendar/fiscal year."""
    active_in_year = Project.objects.filter(
        Q(start_date__year__lte=year) | Q(start_date__isnull=True),
        Q(end_date__year__gte=year) | Q(end_date__isnull=True),
    ).select_related("municipality").prefetch_related("updates", "budgets__organization")
    projects = list(active_in_year)

    fy_budgets = Budget.objects.filter(fiscal_year=year)
    agg = fy_budgets.aggregate(allocated=Sum("allocated_amount"), spent=Sum("spent_amount"))

    by_status = {}
    for p in projects:
        by_status[p.get_status_display()] = by_status.get(p.get_status_display(), 0) + 1

    by_funder = list(
        fy_budgets.filter(organization__isnull=False)
        .values("organization__name", "organization__short_name")
        .annotate(allocated=Sum("allocated_amount"), spent=Sum("spent_amount"))
        .order_by("-allocated")
    )

    by_muni = list(
        fy_budgets.values("project__municipality__name")
        .annotate(
            allocated=Sum("allocated_amount"),
            spent=Sum("spent_amount"),
            projects=Count("project", distinct=True),
        )
        .order_by("project__municipality__name")
    )

    at_risk = sum(1 for p in projects if p.is_at_risk())
    attention = sum(1 for p in projects if p.tracking_status in ("STALLED", "BEHIND", "NO_DATA"))

    return {
        "year": year,
        "project_count": len(projects),
        "by_status": by_status,
        "allocated": agg["allocated"] or 0,
        "spent": agg["spent"] or 0,
        "utilization": _pct(agg["spent"], agg["allocated"]),
        "by_funder": by_funder,
        "by_muni": by_muni,
        "at_risk": at_risk,
        "attention": attention,
        "projects": projects,
    }


def budget_report_data(year: int | None = None, page: int | None = None, page_size: int = 50) -> dict:
    """Budget utilization report: every budget line, grouped by project."""
    lines = Budget.objects.select_related(
        "project__municipality", "organization"
    ).order_by("project__title", "fiscal_year")
    if year:
        lines = lines.filter(fiscal_year=year)

    # Database-level aggregation for totals
    from django.db.models import Sum
    totals = lines.aggregate(
        allocated=Sum("allocated_amount"),
        spent=Sum("spent_amount")
    )
    total_allocated = totals["allocated"] or 0
    total_spent = totals["spent"] or 0

    page_obj = None
    if page is not None:
        from django.core.paginator import Paginator
        paginator = Paginator(lines, page_size)
        page_obj = paginator.get_page(page)
        lines_to_serialize = page_obj.object_list
    else:
        lines_to_serialize = lines

    rows = []
    for b in lines_to_serialize:
        rows.append({
            "project": b.project.title,
            "project_id": b.project.pk,
            "municipality": b.project.municipality.name,
            "fiscal_year": b.fiscal_year,
            "funder": str(b.organization) if b.organization else b.get_funding_source_display(),
            "source": b.get_funding_source_display(),
            "allocated": b.allocated_amount,
            "spent": b.spent_amount,
            "utilization": _pct(b.spent_amount, b.allocated_amount),
        })

    # Summary KPIs for the PDF executive summary panel
    from django.db.models import Count, Min, Max
    summary_agg = lines.aggregate(
        project_count=Count("project", distinct=True),
        municipality_count=Count("project__municipality", distinct=True),
        funder_count=Count("organization", distinct=True),
        fy_min=Min("fiscal_year"),
        fy_max=Max("fiscal_year"),
    )

    return {
        "year": year,
        "rows": rows,
        "row_count": lines.count(),
        "total_allocated": total_allocated,
        "total_spent": total_spent,
        "total_utilization": _pct(total_spent, total_allocated),
        "page_obj": page_obj,
        "summary": {
            "project_count": summary_agg["project_count"] or 0,
            "municipality_count": summary_agg["municipality_count"] or 0,
            "funder_count": summary_agg["funder_count"] or 0,
            "fy_min": summary_agg["fy_min"],
            "fy_max": summary_agg["fy_max"],
        },
    }


def risk_report_data() -> dict:
    """Risk exposure report: hazard-by-hazard exposure + high-risk projects."""
    hazards = []
    for rtype in RiskType:
        zones = RiskZone.objects.filter(risk_type=rtype)
        exposed = Project.objects.filter(
            Exists(RiskZone.objects.filter(risk_type=rtype, geometry__contains=OuterRef("location")))
        )
        exposed_budget = Budget.objects.filter(project__in=exposed).aggregate(
            total=Sum("allocated_amount")
        )["total"] or 0
        hazards.append({
            "hazard": str(rtype.label),  # force lazy i18n proxy for openpyxl
            "zones": zones.count(),
            "high_zones": zones.filter(risk_level=RiskLevel.HIGH).count(),
            "projects": exposed.count(),
            "budget": exposed_budget,
        })

    high_risk_projects = list(
        Project.objects.filter(
            Exists(RiskZone.objects.filter(
                risk_level=RiskLevel.HIGH, geometry__contains=OuterRef("location")
            ))
        ).select_related("municipality").prefetch_related("updates").order_by("municipality__name")
    )
    return {"hazards": hazards, "high_risk_projects": high_risk_projects}


def scorecard_data() -> dict:
    """Municipality climate scorecard."""
    rows = []
    munis = AdministrativeArea.objects.filter(level=AdminLevel.MUNICIPALITY).order_by("name")
    for m in munis:
        projects = list(
            Project.objects.filter(municipality=m).prefetch_related("updates")
        )
        agg = Budget.objects.filter(project__municipality=m).aggregate(
            allocated=Sum("allocated_amount"), spent=Sum("spent_amount")
        )
        at_risk = sum(1 for p in projects if p.is_at_risk())
        avg_progress = round(
            sum(p.current_progress for p in projects) / len(projects)
        ) if projects else 0
        rows.append({
            "municipality": m.name,
            "special": m.is_special_region,
            "projects": len(projects),
            "active": sum(1 for p in projects if p.status == "ACTIVE"),
            "allocated": agg["allocated"] or 0,
            "spent": agg["spent"] or 0,
            "utilization": _pct(agg["spent"], agg["allocated"]),
            "at_risk": at_risk,
            "avg_progress": avg_progress,
            "attention": sum(
                1 for p in projects if p.tracking_status in ("STALLED", "BEHIND", "NO_DATA")
            ),
        })
    return {"rows": rows, "generated": timezone.localdate()}


def generate_export_task(task_id):
    import time
    from django.db import connection
    from .models import ExportTask, SystemSettings

    # Close connection to force a fresh DB connection in this thread
    connection.close()

    task = ExportTask.objects.get(pk=task_id)
    try:
        task.status = "PROCESSING"
        task.save()

        # Simulate small delay for UI polish/testing visibility
        time.sleep(1.5)

        from django.template.loader import render_to_string
        from weasyprint import HTML
        from openpyxl import Workbook
        from django.core.files.base import ContentFile

        # Get parameters
        year = task.parameters.get("year")
        fmt = task.format.lower()

        # Get report data
        data = budget_report_data(year)

        # Construct context
        context = {
            "title": "Budget Utilization Report",
            "data": data,
            "generated_at": task.created_at,
            "generated_by": task.user.get_username(),
            "can_export": True,
            "body_template": "management/reports/_budget_body.html",
            "system_settings": SystemSettings.load(),
        }

        filename = f"ccmis-budget-utilization{f'-{year}' if year else ''}.{fmt}"

        if fmt == "pdf":
            html_str = render_to_string("management/reports/report_pdf.html", context)
            base_url = task.parameters.get("base_url", "http://localhost:8000/")
            pdf_bytes = HTML(string=html_str, base_url=base_url).write_pdf()
            task.result_file.save(filename, ContentFile(pdf_bytes), save=False)
        elif fmt == "xlsx":
            wb = Workbook()
            ws = wb.active
            ws.title = "Budget utilization"
            from openpyxl.styles import Font

            ws.append(["Project", "Municipality", "FY", "Funder", "Source",
                       "Allocated (USD)", "Spent (USD)", "Utilization %"])
            for r in data["rows"]:
                ws.append([r["project"], r["municipality"], r["fiscal_year"], r["funder"],
                           r["source"], float(r["allocated"]), float(r["spent"]),
                           r["utilization"] if r["utilization"] is not None else ""])
            ws.append(["TOTAL", "", "", "", "", float(data["total_allocated"]),
                       float(data["total_spent"]),
                       data["total_utilization"] if data["total_utilization"] is not None else ""])

            for cell in ws[1]:
                cell.font = Font(bold=True)

            from io import BytesIO
            out = BytesIO()
            wb.save(out)
            task.result_file.save(filename, ContentFile(out.getvalue()), save=False)
        else:
            raise ValueError(f"Unknown format: {fmt}")

        task.status = "SUCCESS"
        task.save()
    except Exception as e:
        import traceback
        task.status = "FAILED"
        task.error_message = traceback.format_exc()
        task.save()
    finally:
        connection.close()

