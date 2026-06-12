from django.core.cache import cache
from django.db import models
from django.utils.translation import gettext_lazy as _
from simple_history.models import HistoricalRecords


class SystemSettings(models.Model):
    """Singleton of operator-tunable system parameters (ADMIN-editable via
    /manage/settings/). Changes are audited via simple-history."""

    CACHE_KEY = "ccmis-system-settings"

    THEME_CHOICES = [
        ("zinc", _("Zinc (Minimalist Dark Gray)")),
        ("slate", _("Slate (Cool Blue-Gray)")),
        ("blue", _("Ocean Blue")),
        ("green", _("Eco Green")),
    ]

    # --- Visual Aesthetics ------------------------------------------------
    theme_style = models.CharField(
        _("UI theme style"),
        max_length=20,
        choices=THEME_CHOICES,
        default="zinc",
        help_text=_("Select the global color palette and aesthetic for the platform."),
    )

    # --- Office identity (used in PDF report headers, login page) ---------
    org_name = models.CharField(
        _("office name"),
        max_length=255,
        default="National Directorate for Climate Change (NDCC)",
        help_text=_("Shown on the login page and official report headers."),
    )
    org_parent = models.CharField(
        _("parent institution"),
        max_length=255,
        default="Secretariat of State for Environment",
        help_text=_("Second line of the official report header."),
    )

    # --- Monitoring rules --------------------------------------------------
    stalled_after_days = models.PositiveSmallIntegerField(
        _("stalled threshold (days)"),
        default=90,
        help_text=_(
            "An ACTIVE project is flagged STALLED when its last progress "
            "report is older than this many days."
        ),
    )
    behind_threshold = models.PositiveSmallIntegerField(
        _("behind threshold (percentage points)"),
        default=15,
        help_text=_(
            "A project is flagged BEHIND when reported progress lags the "
            "time elapsed by more than this many points."
        ),
    )

    # --- Budget rules -------------------------------------------------------
    fiscal_year_tolerance = models.PositiveSmallIntegerField(
        _("fiscal-year tolerance (years)"),
        default=0,
        help_text=_(
            "Years allowed outside the project implementation period for "
            "budget lines (e.g. 1 permits agreed pre-implementation or "
            "closure-period expenditures)."
        ),
    )

    history = HistoricalRecords()

    class Meta:
        verbose_name = _("system settings")
        verbose_name_plural = _("system settings")

    def __str__(self) -> str:
        return "System settings"

    def save(self, *args, **kwargs):
        self.pk = 1  # enforce the singleton
        super().save(*args, **kwargs)
        cache.delete(self.CACHE_KEY)

    @classmethod
    def load(cls) -> "SystemSettings":
        cached = cache.get(cls.CACHE_KEY)
        if cached is not None:
            return cached
        obj, _created = cls.objects.get_or_create(pk=1)
        cache.set(cls.CACHE_KEY, obj, 300)
        return obj


class ExportTask(models.Model):
    """Tracks state and results of asynchronous report exports."""
    import uuid
    from django.conf import settings

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="exports")
    report_type = models.CharField(max_length=50)
    format = models.CharField(max_length=10)
    status = models.CharField(
        max_length=20,
        choices=[
            ("PENDING", _("Pending")),
            ("PROCESSING", _("Processing")),
            ("SUCCESS", _("Success")),
            ("FAILED", _("Failed")),
        ],
        default="PENDING",
    )
    parameters = models.JSONField(default=dict, blank=True)
    result_file = models.FileField(upload_to="exports/", null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    error_message = models.TextField(blank=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self) -> str:
        return f"{self.report_type} ({self.format}) - {self.status}"

