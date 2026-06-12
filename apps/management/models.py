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

    ANNOUNCEMENT_CHOICES = [
        ("info", _("Info (Blue)")),
        ("warning", _("Warning (Yellow)")),
        ("danger", _("Danger (Red)")),
        ("success", _("Success (Green)")),
    ]

    # --- Branding ----------------------------------------------------------
    app_name = models.CharField(
        _("application name"),
        max_length=100,
        default="Timor-Leste CCMIS",
        help_text=_("Full name shown in the browser title bar and sidebar."),
    )
    app_short_name = models.CharField(
        _("short name"),
        max_length=30,
        default="CCMIS",
        help_text=_("Short name shown in the collapsed header logo."),
    )
    app_emoji = models.CharField(
        _("header emoji / icon"),
        max_length=10,
        default="🌏",
        help_text=_("Single emoji shown before the short name in the header."),
    )
    # Logo and favicon stored as Base64 in the database so no persistent
    # file storage is required on Railway or other ephemeral filesystems.
    logo_data = models.TextField(
        _("logo (Base64)"),
        blank=True,
        default="",
        help_text=_("Upload a PNG/SVG logo. Stored as Base64 in the database."),
    )
    logo_mime = models.CharField(
        _("logo MIME type"), max_length=20, blank=True, default="image/png"
    )
    favicon_data = models.TextField(
        _("favicon (Base64)"),
        blank=True,
        default="",
        help_text=_("Upload a PNG/ICO favicon. Stored as Base64 in the database."),
    )
    favicon_mime = models.CharField(
        _("favicon MIME type"), max_length=20, blank=True, default="image/x-icon"
    )

    # --- Office identity (used in PDF report headers, login page) ----------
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
    country = models.CharField(
        _("country"),
        max_length=100,
        default="Timor-Leste",
        help_text=_("Country name used in report headers and footers."),
    )
    currency_symbol = models.CharField(
        _("currency symbol"),
        max_length=5,
        default="$",
        help_text=_("Currency symbol shown on budget figures (default: $)."),
    )

    # --- Contact / Support -------------------------------------------------
    support_email = models.EmailField(
        _("support email"),
        blank=True,
        default="",
        help_text=_("Shown on the login page and error pages."),
    )
    support_phone = models.CharField(
        _("support phone"),
        max_length=30,
        blank=True,
        default="",
        help_text=_("Optional contact phone number."),
    )
    website_url = models.URLField(
        _("ministry / organisation website"),
        blank=True,
        default="",
        help_text=_("External link shown in the sidebar footer."),
    )

    # --- Maintenance mode --------------------------------------------------
    maintenance_mode = models.BooleanField(
        _("maintenance mode"),
        default=False,
        help_text=_(
            "When enabled, non-admin users see a full-page maintenance screen. "
            "Admins can still access the system normally."
        ),
    )
    maintenance_message = models.TextField(
        _("maintenance message"),
        blank=True,
        default="The system is currently undergoing scheduled maintenance. Please check back shortly.",
        help_text=_("Message shown on the maintenance page."),
    )

    # --- Announcement banner -----------------------------------------------
    announcement_active = models.BooleanField(
        _("announcement active"),
        default=False,
        help_text=_("Show the announcement banner to all users."),
    )
    announcement_type = models.CharField(
        _("announcement type"),
        max_length=10,
        choices=ANNOUNCEMENT_CHOICES,
        default="info",
    )
    announcement_text = models.TextField(
        _("announcement text"),
        blank=True,
        default="",
        help_text=_("Text shown in the announcement banner at the top of every page."),
    )
    announcement_expires = models.DateTimeField(
        _("announcement expires"),
        null=True,
        blank=True,
        help_text=_("Optional: banner auto-deactivates after this date/time."),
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

    # --- Visual Aesthetics (future use) ------------------------------------
    theme_style = models.CharField(
        _("UI theme style"),
        max_length=20,
        choices=THEME_CHOICES,
        default="zinc",
        help_text=_("Select the global color palette and aesthetic for the platform."),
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

