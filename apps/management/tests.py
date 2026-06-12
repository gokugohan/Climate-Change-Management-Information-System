"""View-layer tests: RBAC matrix, HTMX flows, reports, audit trail."""
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from apps.projects.models import Budget, Project, ProjectStatus, ProjectUpdate
from apps.testutils import ROLE_PASSWORD, make_municipality, make_role_users, make_zone, point

HX = {"HTTP_HX_REQUEST": "true"}


class BaseViewTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.users = make_role_users()
        cls.muni = make_municipality()
        cls.zone = make_zone()
        today = timezone.localdate()
        cls.project = Project.objects.create(
            title="View Test Project",
            status=ProjectStatus.ACTIVE,
            location=point(125.5, -8.5),
            municipality=cls.muni,
            budget_total=500000,
            start_date=today - timedelta(days=200),
            end_date=today + timedelta(days=300),
        )
        cls.budget = Budget.objects.create(
            project=cls.project, fiscal_year=today.year,
            allocated_amount=500000, spent_amount=100000,
        )
        ProjectUpdate.objects.create(
            project=cls.project, progress_percent=40, update_date=today,
        )

    def login(self, role):
        self.client.login(username=self.users[role].username, password=ROLE_PASSWORD)


class RBACMatrixTests(BaseViewTest):
    READ_PAGES = [
        "/manage/", "/manage/projects/",
        "/manage/projects/progress/",
        "/manage/funders/", "/manage/budget/", "/manage/climate-risk/",
        "/manage/risk-zones/", "/manage/areas/", "/manage/reports/",
        "/manage/gis/",
    ]

    def test_old_dashboard_urls_redirect(self):
        self.login("VIEWER")
        r = self.client.get("/manage/projects/dashboard/")
        self.assertEqual((r.status_code, r["Location"]), (301, "/manage/"))
        r = self.client.get("/dashboard/")
        self.assertEqual((r.status_code, r["Location"]), (301, "/manage/gis/"))
        r = self.client.get("/manage/projects/map/")
        self.assertEqual((r.status_code, r["Location"]), (301, "/manage/gis/"))

    def test_anonymous_redirected_to_login(self):
        response = self.client.get("/manage/projects/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response["Location"])

    def test_all_roles_can_read(self):
        for role in self.users:
            self.login(role)
            for url in self.READ_PAGES:
                self.assertEqual(self.client.get(url).status_code, 200, f"{role} {url}")

    def test_write_pages_require_officer_or_admin(self):
        url = "/manage/projects/new/"
        for role, expected in [("ADMIN", 200), ("OFFICER", 200), ("VIEWER", 403), ("AUDITOR", 403)]:
            self.login(role)
            self.assertEqual(self.client.get(url).status_code, expected, role)

    def test_admin_only_pages(self):
        for url in ["/manage/users/", "/manage/risk-zones/new/", "/manage/funders/new/",
                    "/manage/settings/"]:
            self.login("ADMIN")
            self.assertEqual(self.client.get(url).status_code, 200, url)
            for role in ("OFFICER", "VIEWER", "AUDITOR"):
                self.login(role)
                self.assertEqual(self.client.get(url).status_code, 403, f"{role} {url}")

    def test_audit_trail_admin_and_auditor_only(self):
        for role, expected in [("ADMIN", 200), ("AUDITOR", 200), ("OFFICER", 403), ("VIEWER", 403)]:
            self.login(role)
            self.assertEqual(self.client.get("/manage/audit/").status_code, expected, role)


class HtmxFlowTests(BaseViewTest):
    def test_project_list_partial_and_pagination(self):
        self.login("VIEWER")
        response = self.client.get("/manage/projects/", **HX)
        body = response.content.decode()
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("<html", body)
        self.assertIn("Matching projects", body)

    def test_page_size_validation_falls_back(self):
        self.login("VIEWER")
        response = self.client.get("/manage/projects/?page_size=999", **HX)
        self.assertEqual(response.status_code, 200)  # invalid size -> default

    def test_search_filters_results(self):
        self.login("VIEWER")
        body = self.client.get("/manage/projects/?q=zzz-no-match", **HX).content.decode()
        self.assertIn("No projects found", body)

    def test_offcanvas_create_form_partial(self):
        self.login("OFFICER")
        url = f"/manage/projects/{self.project.pk}/updates/new/"
        body = self.client.get(url, **HX).content.decode()
        self.assertNotIn("<html", body)
        self.assertIn("hx-post", body)

    def test_create_via_htmx_returns_204_with_refresh(self):
        self.login("OFFICER")
        url = f"/manage/projects/{self.project.pk}/updates/new/"
        response = self.client.post(url, {
            "progress_percent": "55",
            "update_date": timezone.localdate().isoformat(),
            "notes": "test",
        }, **HX)
        self.assertEqual(response.status_code, 204)
        self.assertEqual(response.headers.get("HX-Refresh"), "true")

    def test_budget_fiscal_window_enforced_via_view(self):
        self.login("OFFICER")
        url = f"/manage/projects/{self.project.pk}/budgets/new/"
        response = self.client.post(url, {
            "fiscal_year": "2099", "allocated_amount": "1",
            "spent_amount": "0", "funding_source": "GCF",
        }, **HX)
        self.assertEqual(response.status_code, 200)  # re-rendered with errors
        self.assertIn("outside the implementation period", response.content.decode())

    def test_htmx_delete(self):
        self.login("OFFICER")
        update = ProjectUpdate.objects.create(
            project=self.project, progress_percent=1,
            update_date=timezone.localdate(),
        )
        response = self.client.post(f"/manage/updates/{update.pk}/delete/", **HX)
        self.assertEqual(response.status_code, 204)
        self.assertFalse(ProjectUpdate.objects.filter(pk=update.pk).exists())

    def test_viewer_cannot_write_via_htmx(self):
        self.login("VIEWER")
        url = f"/manage/projects/{self.project.pk}/updates/new/"
        self.assertEqual(self.client.post(url, {}, **HX).status_code, 403)


class ReportTests(BaseViewTest):
    REPORTS = [
        "/manage/reports/annual/?year=2026",
        "/manage/reports/budget/",
        "/manage/reports/risk/",
        "/manage/reports/scorecard/",
    ]

    def test_all_roles_view_reports(self):
        self.login("VIEWER")
        for url in self.REPORTS:
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_exports_gated_to_admin_and_auditor(self):
        self.login("VIEWER")
        self.assertEqual(
            self.client.get("/manage/reports/scorecard/?format=pdf").status_code, 403
        )
        self.assertEqual(
            self.client.get("/manage/reports/export/projects.geojson").status_code, 403
        )
        self.login("AUDITOR")
        pdf = self.client.get("/manage/reports/scorecard/?format=pdf")
        self.assertEqual(pdf.status_code, 200)
        self.assertEqual(pdf.content[:4], b"%PDF")
        xlsx = self.client.get("/manage/reports/budget/?format=xlsx")
        self.assertEqual(xlsx.status_code, 200)
        self.assertEqual(xlsx.content[:2], b"PK")

    def test_geojson_export(self):
        import json

        self.login("AUDITOR")
        response = self.client.get("/manage/reports/export/projects.geojson")
        data = json.loads(response.content)
        self.assertEqual(data["type"], "FeatureCollection")
        self.assertEqual(len(data["features"]), 1)


class AuditTrailTests(BaseViewTest):
    def test_change_recorded_with_actor_and_diff(self):
        self.login("OFFICER")
        self.client.post(f"/manage/budgets/{self.budget.pk}/edit/", {
            "fiscal_year": self.budget.fiscal_year,
            "allocated_amount": "750000", "spent_amount": "0",
            "funding_source": "GCF",
        }, **HX)
        record = Budget.history.filter(id=self.budget.pk, history_type="~").first()
        self.assertIsNotNone(record)
        self.assertEqual(record.history_user.username, "t_officer")

        self.login("AUDITOR")
        body = self.client.get("/manage/audit/?model=budget&action=~").content.decode()
        self.assertIn("allocated_amount", body)
        self.assertIn("750", body)

    def test_delete_leaves_tombstone(self):
        self.login("OFFICER")
        update = ProjectUpdate.objects.create(
            project=self.project, progress_percent=2,
            update_date=timezone.localdate(),
        )
        self.client.post(f"/manage/updates/{update.pk}/delete/", **HX)
        self.assertTrue(
            ProjectUpdate.history.filter(id=update.pk, history_type="-").exists()
        )

    def test_audit_csv_export(self):
        self.login("AUDITOR")
        response = self.client.get("/manage/audit/?export=csv")
        self.assertEqual(response.status_code, 200)
        self.assertIn("timestamp,model,object,action,user,changes",
                      response.content.decode().splitlines()[0])
