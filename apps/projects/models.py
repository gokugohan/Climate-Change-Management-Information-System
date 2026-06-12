from django.conf import settings
from django.contrib.gis.db import models
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.utils.translation import gettext_lazy as _
from simple_history.models import HistoricalRecords

from apps.geo.models import RiskZone

from .managers import ProjectManager


class ProjectStatus(models.TextChoices):
    PLANNED = "PLANNED", _("Planned")
    ACTIVE = "ACTIVE", _("Active")
    COMPLETED = "COMPLETED", _("Completed")
    ON_HOLD = "ON_HOLD", _("On Hold")


class Project(models.Model):
    """
    Core entity (PRD §4.2). Core principle: every project MUST have a budget
    record, a geographic location, and a risk context.
    """

    title = models.CharField(_("title"), max_length=255)
    description = models.TextField(_("description"), blank=True)
    budget_total = models.DecimalField(
        _("total budget (USD)"), max_digits=15, decimal_places=2, default=0
    )
    start_date = models.DateField(_("start date"), null=True, blank=True)
    end_date = models.DateField(_("end date"), null=True, blank=True)
    status = models.CharField(
        _("status"), max_length=10, choices=ProjectStatus.choices, default=ProjectStatus.PLANNED
    )
    # Every project MUST have a location (PRD core principle / rule).
    location = models.PointField(_("location"), srid=4326, spatial_index=True)
    municipality = models.ForeignKey(
        "geo.AdministrativeArea",
        on_delete=models.PROTECT,
        related_name="projects",
        verbose_name=_("municipality"),
        limit_choices_to={"level": "MUNICIPALITY"},
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_projects",
        null=True,
        blank=True,
        verbose_name=_("created by"),
    )
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("updated at"), auto_now=True)

    objects = ProjectManager()
    history = HistoricalRecords()

    class Meta:
        verbose_name = _("project")
        verbose_name_plural = _("projects")
        ordering = ("-created_at",)

    def __str__(self) -> str:
        return self.title

    def clean(self):
        if self.location is None:
            raise ValidationError({"location": _("Every project must have a location.")})
        if self.municipality_id is None:
            raise ValidationError({"municipality": _("Every project must be linked to a municipality.")})
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValidationError({"end_date": _("End date cannot precede start date.")})

    # --- Spatial business logic (PRD §5) ----------------------------------
    def risk_zones(self):
        """RiskZones whose polygon contains this project's location (Rule 1)."""
        return RiskZone.objects.filter(geometry__contains=self.location)

    def is_at_risk(self) -> bool:
        return self.risk_zones().exists()

    @property
    def total_spent(self):
        return sum((b.spent_amount for b in self.budgets.all()), start=0)

    # --- Progress tracking (climate-fund monitoring) ----------------------
    STALLED_AFTER_DAYS = 90

    @property
    def latest_update(self):
        return self.updates.order_by("-update_date").first()

    @property
    def current_progress(self) -> int:
        latest = self.latest_update
        return latest.progress_percent if latest else 0

    @property
    def time_elapsed_percent(self):
        """Share of the planned implementation period already elapsed."""
        from django.utils import timezone

        if not self.start_date or not self.end_date or self.end_date <= self.start_date:
            return None
        today = timezone.localdate()
        total = (self.end_date - self.start_date).days
        done = (today - self.start_date).days
        return max(0, min(100, round(done * 100 / total)))

    @property
    def utilization_percent(self):
        """Spent vs allocated across all budget lines."""
        allocated = sum((b.allocated_amount for b in self.budgets.all()), start=0)
        if not allocated:
            return None
        spent = sum((b.spent_amount for b in self.budgets.all()), start=0)
        return round(float(spent) * 100 / float(allocated))

    @property
    def funders(self):
        return FundingOrganization.objects.filter(budget_lines__project=self).distinct()

    @property
    def tracking_status(self) -> str:
        """Monitoring flag: COMPLETED / NO_DATA / STALLED / BEHIND / ON_TRACK.

        Thresholds (stalled days, behind points) are operator-tunable via
        /manage/settings/ (SystemSettings singleton, cached).
        """
        from django.utils import timezone

        from apps.management.models import SystemSettings

        if self.status == ProjectStatus.COMPLETED:
            return "COMPLETED"
        latest = self.latest_update
        if latest is None:
            return "NO_DATA"
        cfg = SystemSettings.load()
        if self.status == ProjectStatus.ACTIVE:
            age = (timezone.localdate() - latest.update_date).days
            if age > cfg.stalled_after_days:
                return "STALLED"
        elapsed = self.time_elapsed_percent
        if elapsed is not None and latest.progress_percent + cfg.behind_threshold < elapsed:
            return "BEHIND"
        return "ON_TRACK"

    @property
    def days_since_report(self):
        from django.utils import timezone

        latest = self.latest_update
        if latest is None:
            return None
        return (timezone.localdate() - latest.update_date).days

    @property
    def tracking_explanation(self) -> str:
        """Plain-language reason for the current tracking flag."""
        from apps.management.models import SystemSettings

        status = self.tracking_status
        if status == "COMPLETED":
            return _("Implementation is finished; monitoring is closed.")
        if status == "NO_DATA":
            return _(
                "No progress report has been submitted yet — the delivery "
                "status is unknown until the first report arrives."
            )
        cfg = SystemSettings.load()
        if status == "STALLED":
            return _(
                "No progress report for %(days)s days (the limit is %(limit)s). "
                "The office is blind on this project — request a current "
                "report from the implementing team."
            ) % {"days": self.days_since_report, "limit": cfg.stalled_after_days}
        if status == "BEHIND":
            return _(
                "Reported progress (%(progress)s%%) lags the implementation "
                "timeline (%(elapsed)s%% elapsed) by more than %(points)s "
                "points — delivery is slower than planned."
            ) % {
                "progress": self.current_progress,
                "elapsed": self.time_elapsed_percent,
                "points": cfg.behind_threshold,
            }
        return _("Reporting is current and progress matches the timeline.")


class FundingSource(models.TextChoices):
    GCF = "GCF", _("Green Climate Fund")
    GOV = "GOV", _("Government of Timor-Leste")
    DONOR = "DONOR", _("Other Donor")


class OrgType(models.TextChoices):
    CLIMATE_FUND = "CLIMATE_FUND", _("Climate Fund (multilateral)")
    MULTILATERAL = "MULTILATERAL", _("Multilateral agency / bank")
    BILATERAL = "BILATERAL", _("Bilateral donor")
    GOVERNMENT = "GOVERNMENT", _("Government")
    NGO = "NGO", _("NGO / Civil society")
    OTHER = "OTHER", _("Other")


class FundingOrganization(models.Model):
    """A climate finance partner (e.g. Green Climate Fund, GEF, Adaptation
    Fund) whose contributions are tracked per budget line."""

    name = models.CharField(_("name"), max_length=255, unique=True)
    short_name = models.CharField(_("short name"), max_length=30, blank=True)
    org_type = models.CharField(
        _("organization type"), max_length=20, choices=OrgType.choices, default=OrgType.CLIMATE_FUND
    )
    website = models.URLField(_("website"), blank=True)
    focal_point = models.CharField(_("focal point"), max_length=255, blank=True)
    email = models.EmailField(_("contact email"), blank=True)
    is_active = models.BooleanField(_("active"), default=True)

    history = HistoricalRecords()

    class Meta:
        verbose_name = _("funding organization")
        verbose_name_plural = _("funding organizations")
        ordering = ("name",)

    def __str__(self) -> str:
        return self.short_name or self.name


class Budget(models.Model):
    """Per-fiscal-year budget line (PRD §4.3). Cannot exist without a project."""

    project = models.ForeignKey(
        Project, on_delete=models.CASCADE, related_name="budgets", verbose_name=_("project")
    )
    fiscal_year = models.PositiveIntegerField(_("fiscal year"))
    allocated_amount = models.DecimalField(
        _("allocated amount (USD)"), max_digits=15, decimal_places=2, default=0
    )
    spent_amount = models.DecimalField(
        _("spent amount (USD)"), max_digits=15, decimal_places=2, default=0
    )
    funding_source = models.CharField(
        _("funding source"), max_length=10, choices=FundingSource.choices, default=FundingSource.GCF
    )
    organization = models.ForeignKey(
        FundingOrganization,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="budget_lines",
        verbose_name=_("funding organization"),
    )

    history = HistoricalRecords()

    class Meta:
        verbose_name = _("budget")
        verbose_name_plural = _("budgets")
        ordering = ("-fiscal_year",)
        constraints = [
            models.UniqueConstraint(
                fields=["project", "fiscal_year", "funding_source", "organization"],
                name="unique_budget_per_year_source_org",
            )
        ]

    def clean(self):
        # GCF eligible-expenditure rule: budget years must fall within the
        # project's implementation period (TL fiscal year = calendar year),
        # extendable by the operator-set tolerance (SystemSettings).
        if self.project_id and self.fiscal_year:
            from apps.management.models import SystemSettings

            project = self.project
            if project.start_date and project.end_date:
                tol = SystemSettings.load().fiscal_year_tolerance
                lo = project.start_date.year - tol
                hi = project.end_date.year + tol
                if not (lo <= self.fiscal_year <= hi):
                    raise ValidationError(
                        {
                            "fiscal_year": _(
                                "Fiscal year must fall within the implementation period "
                                "(%(lo)s–%(hi)s)."
                            )
                            % {"lo": lo, "hi": hi}
                        }
                    )
        if self.spent_amount and self.allocated_amount is not None and (
            self.spent_amount > self.allocated_amount
        ):
            raise ValidationError(
                {"spent_amount": _("Spent amount cannot exceed the allocated amount.")}
            )

    def __str__(self) -> str:
        funder = self.organization or self.get_funding_source_display()
        return f"FY{self.fiscal_year} · {funder} · ${self.allocated_amount:,.0f}"


class ProjectUpdate(models.Model):
    """Progress update / milestone note (PRD §4.5)."""

    project = models.ForeignKey(
        Project, on_delete=models.CASCADE, related_name="updates", verbose_name=_("project")
    )
    progress_percent = models.PositiveSmallIntegerField(
        _("progress (%)"), validators=[MinValueValidator(0), MaxValueValidator(100)]
    )
    notes = models.TextField(_("notes"), blank=True)
    update_date = models.DateField(_("update date"))
    attachment = models.FileField(_("attachment"), upload_to="updates/", blank=True, null=True)
    location = models.PointField(
        _("field location"),
        srid=4326,
        null=True,
        blank=True,
        help_text=_("GPS position captured in the field with this update."),
    )
    client_id = models.UUIDField(
        _("client sync ID"),
        null=True,
        blank=True,
        unique=True,
        help_text=_("Client-generated UUID for offline sync deduplication."),
    )

    history = HistoricalRecords()

    class Meta:
        verbose_name = _("project update")
        verbose_name_plural = _("project updates")
        ordering = ("-update_date",)

    def __str__(self) -> str:
        return f"{self.project} – {self.progress_percent}% on {self.update_date}"


class DocumentType(models.TextChoices):
    REPORT = "REPORT", _("Report")
    CONTRACT = "CONTRACT", _("Contract")
    MAP = "MAP", _("Map")
    OTHER = "OTHER", _("Other")


class Document(models.Model):
    """Attached document (PRD §4.6)."""

    project = models.ForeignKey(
        Project, on_delete=models.CASCADE, related_name="documents", verbose_name=_("project")
    )
    file = models.FileField(_("file"), upload_to="documents/")
    document_type = models.CharField(
        _("document type"), max_length=10, choices=DocumentType.choices, default=DocumentType.OTHER
    )
    uploaded_at = models.DateTimeField(_("uploaded at"), auto_now_add=True)

    history = HistoricalRecords()

    class Meta:
        verbose_name = _("document")
        verbose_name_plural = _("documents")
        ordering = ("-uploaded_at",)

    def __str__(self) -> str:
        return f"{self.get_document_type_display()} – {self.project}"


class Framework(models.TextChoices):
    """National / international climate frameworks for donor-ready reporting."""

    NAP = "NAP", _("National Adaptation Plan")
    NDC = "NDC", _("Nationally Determined Contribution")
    NAPA = "NAPA", _("National Adaptation Programme of Action")


class StrategicAlignment(models.Model):
    """
    Links a project to a national/international framework priority so reports
    can demonstrate GCF/UNFCCC alignment (Timor-Leste refinement).
    """

    project = models.ForeignKey(
        Project, on_delete=models.CASCADE, related_name="alignments", verbose_name=_("project")
    )
    framework = models.CharField(_("framework"), max_length=10, choices=Framework.choices)
    reference = models.CharField(
        _("priority / target reference"),
        max_length=255,
        help_text=_("e.g. NAP priority area or NDC target identifier."),
    )

    history = HistoricalRecords()

    class Meta:
        verbose_name = _("strategic alignment")
        verbose_name_plural = _("strategic alignments")
        ordering = ("framework",)

    def __str__(self) -> str:
        return f"{self.get_framework_display()}: {self.reference}"
