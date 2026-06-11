"""Business-rule tests: tracking status, budget window, spatial rules."""
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from apps.geo.models import RiskType
from apps.projects.models import Budget, Project, ProjectStatus, ProjectUpdate
from apps.testutils import make_municipality, make_zone, point


def make_project(muni, lng=125.5, lat=-8.5, **kwargs):
    defaults = dict(
        title="Test Project",
        status=ProjectStatus.ACTIVE,
        location=point(lng, lat),
        municipality=muni,
        budget_total=100000,
    )
    defaults.update(kwargs)
    return Project.objects.create(**defaults)


class TrackingStatusTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.muni = make_municipality()
        cls.today = timezone.localdate()

    def _project(self, **kwargs):
        return make_project(self.muni, title=f"P-{Project.objects.count()}", **kwargs)

    def _report(self, project, pct, days_ago):
        return ProjectUpdate.objects.create(
            project=project, progress_percent=pct,
            update_date=self.today - timedelta(days=days_ago),
        )

    def test_completed_wins(self):
        p = self._project(status=ProjectStatus.COMPLETED)
        self.assertEqual(p.tracking_status, "COMPLETED")

    def test_no_reports_means_no_data(self):
        p = self._project()
        self.assertEqual(p.tracking_status, "NO_DATA")
        self.assertEqual(p.current_progress, 0)

    def test_stalled_when_active_report_older_than_90_days(self):
        p = self._project(
            start_date=self.today - timedelta(days=200),
            end_date=self.today + timedelta(days=200),
        )
        self._report(p, 50, days_ago=120)
        self.assertEqual(p.tracking_status, "STALLED")

    def test_behind_when_progress_lags_elapsed_time(self):
        p = self._project(
            start_date=self.today - timedelta(days=300),
            end_date=self.today + timedelta(days=100),
        )  # ~75% elapsed
        self._report(p, 10, days_ago=5)
        self.assertEqual(p.tracking_status, "BEHIND")

    def test_on_track_with_recent_adequate_progress(self):
        p = self._project(
            start_date=self.today - timedelta(days=200),
            end_date=self.today + timedelta(days=200),
        )  # ~50% elapsed
        self._report(p, 60, days_ago=10)
        self.assertEqual(p.tracking_status, "ON_TRACK")
        self.assertEqual(p.current_progress, 60)

    def test_time_elapsed_bounds(self):
        p = self._project(
            start_date=self.today - timedelta(days=100),
            end_date=self.today + timedelta(days=100),
        )
        self.assertEqual(p.time_elapsed_percent, 50)
        self.assertIsNone(self._project().time_elapsed_percent)

    def test_utilization(self):
        p = self._project()
        self.assertIsNone(p.utilization_percent)
        Budget.objects.create(project=p, fiscal_year=2026,
                              allocated_amount=1000, spent_amount=250)
        self.assertEqual(p.utilization_percent, 25)


class BudgetRulesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.muni = make_municipality()
        today = timezone.localdate()
        cls.project = make_project(
            cls.muni,
            start_date=today.replace(year=2025, month=1, day=1),
            end_date=today.replace(year=2026, month=12, day=31),
        )

    def test_fiscal_year_inside_window_ok(self):
        b = Budget(project=self.project, fiscal_year=2025, allocated_amount=10)
        b.full_clean()  # should not raise

    def test_fiscal_year_outside_window_rejected(self):
        b = Budget(project=self.project, fiscal_year=2030, allocated_amount=10)
        with self.assertRaises(ValidationError) as cm:
            b.full_clean()
        self.assertIn("fiscal_year", cm.exception.message_dict)

    def test_spent_cannot_exceed_allocated(self):
        b = Budget(project=self.project, fiscal_year=2025,
                   allocated_amount=100, spent_amount=200)
        with self.assertRaises(ValidationError) as cm:
            b.full_clean()
        self.assertIn("spent_amount", cm.exception.message_dict)


class SpatialRuleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.muni = make_municipality()
        cls.zone = make_zone(lng=125.5, lat=-8.5, half=0.1)
        cls.inside = make_project(cls.muni, lng=125.5, lat=-8.5, title="Inside")
        cls.outside = make_project(cls.muni, lng=126.3, lat=-8.5, title="Outside")

    def test_rule1_risk_check(self):
        self.assertTrue(self.inside.is_at_risk())
        self.assertFalse(self.outside.is_at_risk())
        self.assertEqual(list(self.inside.risk_zones()), [self.zone])

    def test_rule1_queryset(self):
        at_risk = Project.objects.in_any_risk_zone()
        self.assertIn(self.inside, at_risk)
        self.assertNotIn(self.outside, at_risk)

    def test_rule2_proximity(self):
        near = Project.objects.nearby(point(125.5, -8.5), radius_m=5000)
        self.assertIn(self.inside, near)
        self.assertNotIn(self.outside, near)  # ~88 km away

    def test_rule3_municipality_aggregation(self):
        self.assertEqual(Project.objects.for_municipality(self.muni).count(), 2)

    def test_project_requires_location_and_municipality(self):
        p = Project(title="Bad", municipality=self.muni)
        with self.assertRaises(ValidationError):
            p.clean()
