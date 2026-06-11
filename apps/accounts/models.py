from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils.translation import gettext_lazy as _
from simple_history.models import HistoricalRecords


class Role(models.TextChoices):
    """Role-based access control roles (PRD §8.1)."""

    ADMIN = "ADMIN", _("Administrator")
    OFFICER = "OFFICER", _("Officer")
    VIEWER = "VIEWER", _("Viewer")
    AUDITOR = "AUDITOR", _("Auditor")


class User(AbstractUser):
    """
    Custom user for the CCMIS.

    Primary users are staff of the National Directorate for Climate Change
    (NDCC) under the Secretariat of State for Environment, plus project
    managers, analysts, donor agencies (GCF) and national auditors.
    """

    role = models.CharField(
        _("role"),
        max_length=10,
        choices=Role.choices,
        default=Role.VIEWER,
    )
    ministry_unit = models.CharField(
        _("ministry / directorate unit"),
        max_length=255,
        blank=True,
        default="National Directorate for Climate Change (NDCC)",
        help_text=_("Owning unit, e.g. NDCC / Secretariat of State for Environment."),
    )

    # Role / status changes are audit-relevant; never copy credentials.
    history = HistoricalRecords(excluded_fields=["password", "last_login"])

    class Meta:
        verbose_name = _("user")
        verbose_name_plural = _("users")

    # --- Role convenience helpers -----------------------------------------
    @property
    def is_admin_role(self) -> bool:
        return self.role == Role.ADMIN or self.is_superuser

    @property
    def is_officer(self) -> bool:
        return self.role == Role.OFFICER

    @property
    def is_auditor(self) -> bool:
        return self.role == Role.AUDITOR

    @property
    def can_write_projects(self) -> bool:
        return self.is_admin_role or self.is_officer


class AuthEvent(models.Model):
    """Authentication audit trail (PRD §8.2): logins, logouts, failures."""

    class Event(models.TextChoices):
        LOGIN = "LOGIN", _("Login")
        LOGOUT = "LOGOUT", _("Logout")
        LOGIN_FAILED = "LOGIN_FAILED", _("Failed login")

    event = models.CharField(_("event"), max_length=15, choices=Event.choices)
    username = models.CharField(_("username"), max_length=150)
    user = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="auth_events",
    )
    ip_address = models.GenericIPAddressField(_("IP address"), null=True, blank=True)
    user_agent = models.CharField(_("user agent"), max_length=255, blank=True)
    created_at = models.DateTimeField(_("at"), auto_now_add=True)

    class Meta:
        verbose_name = _("authentication event")
        verbose_name_plural = _("authentication events")
        ordering = ("-created_at",)

    def __str__(self) -> str:
        return f"{self.get_event_display()} – {self.username} @ {self.created_at:%Y-%m-%d %H:%M}"
