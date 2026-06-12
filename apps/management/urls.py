from django.urls import path
from django.views.generic import RedirectView

from . import views, views_dashboards, views_field, views_reports

app_name = "management"

urlpatterns = [
    path("", views.HomeView.as_view(), name="home"),
    # Projects
    path("projects/", views.ProjectListView.as_view(), name="project-list"),
    # Old projects dashboard merged into the main dashboard.
    path(
        "projects/dashboard/",
        RedirectView.as_view(pattern_name="management:home", permanent=True),
    ),
    path("projects/progress/", views.ProgressListView.as_view(), name="progress-list"),
    # Offline field tracker (PWA) — sw.js MUST be served at this path so the
    # service worker scope covers /manage/field-tracker/ only.
    path("field-tracker/", views_field.FieldTrackerView.as_view(), name="field-tracker"),
    path("field-tracker/sw.js", views_field.FieldTrackerSWView.as_view(), name="field-tracker-sw"),
    # Project map superseded by the GIS dashboard.
    path(
        "projects/map/",
        RedirectView.as_view(pattern_name="dashboard:national-map", permanent=True),
    ),
    path("projects/new/", views.ProjectCreateView.as_view(), name="project-create"),
    path("projects/<int:pk>/", views.ProjectDetailView.as_view(), name="project-detail"),
    path("projects/<int:pk>/edit/", views.ProjectUpdateView.as_view(), name="project-update"),
    path("projects/<int:pk>/delete/", views.ProjectDeleteView.as_view(), name="project-delete"),
    # Project children — create against a project
    path("projects/<int:project_pk>/budgets/new/", views.BudgetCreateView.as_view(), name="budget-create"),
    path("projects/<int:project_pk>/updates/new/", views.ProjectUpdateCreateView.as_view(), name="update-create"),
    path("projects/<int:project_pk>/documents/new/", views.DocumentCreateView.as_view(), name="document-create"),
    path("projects/<int:project_pk>/alignments/new/", views.AlignmentCreateView.as_view(), name="alignment-create"),
    # Project children — delete by own pk
    path("budgets/<int:pk>/edit/", views.BudgetUpdateView.as_view(), name="budget-update"),
    path("budgets/<int:pk>/delete/", views.BudgetDeleteView.as_view(), name="budget-delete"),
    path("updates/<int:pk>/edit/", views.ProjectUpdateUpdateView.as_view(), name="update-update"),
    path("updates/<int:pk>/delete/", views.ProjectUpdateDeleteView.as_view(), name="update-delete"),
    path("documents/<int:pk>/delete/", views.DocumentDeleteView.as_view(), name="document-delete"),
    path("alignments/<int:pk>/delete/", views.AlignmentDeleteView.as_view(), name="alignment-delete"),
    # Old progress URL kept as a redirect (bookmarks).
    path(
        "progress/",
        RedirectView.as_view(pattern_name="management:progress-list", query_string=True, permanent=True),
    ),
    # Funding partners
    path("funders/", views.FunderListView.as_view(), name="funder-list"),
    path("funders/<int:pk>/projects/", views.FunderProjectsView.as_view(), name="funder-projects"),
    path("funders/new/", views.FunderCreateView.as_view(), name="funder-create"),
    path("funders/<int:pk>/edit/", views.FunderUpdateView.as_view(), name="funder-update"),
    path("funders/<int:pk>/delete/", views.FunderDeleteView.as_view(), name="funder-delete"),
    # Risk zones
    path("risk-zones/", views.RiskZoneListView.as_view(), name="riskzone-list"),
    path("risk-zones/<int:pk>/projects/", views.RiskZoneProjectsView.as_view(), name="riskzone-projects"),
    path("risk-zones/new/", views.RiskZoneCreateView.as_view(), name="riskzone-create"),
    path("risk-zones/<int:pk>/edit/", views.RiskZoneUpdateView.as_view(), name="riskzone-update"),
    path("risk-zones/<int:pk>/delete/", views.RiskZoneDeleteView.as_view(), name="riskzone-delete"),
    # Administrative areas
    path("areas/", views.AreaListView.as_view(), name="area-list"),
    path("areas/boundaries/", views.AreaBoundariesView.as_view(), name="area-boundaries"),
    path("areas/<int:pk>/children/", views.AreaChildrenView.as_view(), name="area-children"),
    path("areas/new/", views.AreaCreateView.as_view(), name="area-create"),
    path("areas/<int:pk>/edit/", views.AreaUpdateView.as_view(), name="area-update"),
    path("areas/<int:pk>/delete/", views.AreaDeleteView.as_view(), name="area-delete"),
    # Analytical dashboards (PRD §7.3 / §7.4)
    path("climate-risk/", views_dashboards.RiskDashboardView.as_view(), name="risk-dashboard"),
    path("budget/", views_dashboards.BudgetDashboardView.as_view(), name="budget-dashboard"),
    # Reports (PRD §9)
    path("reports/", views_reports.ReportHubView.as_view(), name="report-hub"),
    path("reports/annual/", views_reports.AnnualReportView.as_view(), name="report-annual"),
    path("reports/budget/", views_reports.BudgetReportView.as_view(), name="report-budget"),
    path("reports/risk/", views_reports.RiskReportView.as_view(), name="report-risk"),
    path("reports/scorecard/", views_reports.ScorecardView.as_view(), name="report-scorecard"),
    path("reports/export/projects.geojson", views_reports.ProjectsGeoJSONExport.as_view(), name="export-projects-geojson"),
    path("reports/export/risk-zones.geojson", views_reports.RiskZonesGeoJSONExport.as_view(), name="export-riskzones-geojson"),
    # Async export tasks
    path("reports/exports/", views_reports.ExportListView.as_view(), name="export-list"),
    path("reports/exports/recent/", views_reports.ExportTaskRecentView.as_view(), name="export-recent"),
    path("reports/export-task/create/", views_reports.ExportTaskCreateView.as_view(), name="export-create"),
    path("reports/export-task/<uuid:pk>/status/", views_reports.ExportTaskStatusView.as_view(), name="export-status"),
    path("reports/export-task/<uuid:pk>/download/", views_reports.ExportTaskDownloadView.as_view(), name="export-download"),
    path("reports/export-task/<uuid:pk>/delete/", views_reports.ExportTaskDeleteView.as_view(), name="export-delete"),
    path("reports/exports/bulk-delete/", views_reports.ExportBulkDeleteView.as_view(), name="export-bulk-delete"),
    # System settings
    path("settings/", views.SystemSettingsView.as_view(), name="settings"),
    # Audit trail
    path("audit/", views.AuditTrailView.as_view(), name="audit-trail"),
    # Users
    path("users/", views.UserListView.as_view(), name="user-list"),
    path("users/new/", views.UserCreateView.as_view(), name="user-create"),
    path("users/<int:pk>/edit/", views.UserUpdateView.as_view(), name="user-update"),
    path("users/<int:pk>/delete/", views.UserDeleteView.as_view(), name="user-delete"),
]
