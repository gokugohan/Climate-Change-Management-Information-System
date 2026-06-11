from django.contrib.gis.db import models
from django.utils.translation import gettext_lazy as _
from simple_history.models import HistoricalRecords


class AdminLevel(models.TextChoices):
    """
    Timor-Leste administrative hierarchy:
    país (country) -> município (municipality) -> posto administrativo
    (administrative post) -> suco (village).
    """

    COUNTRY = "COUNTRY", _("Country")
    MUNICIPALITY = "MUNICIPALITY", _("Municipality")
    ADMIN_POST = "ADMIN_POST", _("Administrative Post")
    SUCO = "SUCO", _("Suco (Village)")


class AdministrativeArea(models.Model):
    """
    Self-referential administrative boundary tree.

    The Special Administrative Region of Oe-Cusse Ambeno (RAEOA) is modelled
    as a MUNICIPALITY-level area with ``is_special_region=True`` so it is a
    peer of the ordinary municipalities rather than a separate table.
    """

    name = models.CharField(_("name"), max_length=255)
    code = models.CharField(
        _("area code"),
        max_length=20,
        unique=True,
        null=True,
        blank=True,
        help_text=_("Official hierarchical code, e.g. TLS006001 (Atauro post)."),
    )
    level = models.CharField(_("level"), max_length=20, choices=AdminLevel.choices)
    parent = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="children",
        verbose_name=_("parent area"),
    )
    is_special_region = models.BooleanField(
        _("special administrative region"),
        default=False,
        help_text=_("True for RAEOA Oe-Cusse Ambeno."),
    )
    # Nullable: administrative posts and sucos may not have boundary data yet.
    geometry = models.MultiPolygonField(
        _("boundary"), srid=4326, spatial_index=True, null=True, blank=True
    )

    history = HistoricalRecords()

    class Meta:
        verbose_name = _("administrative area")
        verbose_name_plural = _("administrative areas")
        ordering = ("level", "name")
        constraints = [
            models.UniqueConstraint(
                fields=["name", "level", "parent"],
                name="unique_area_per_parent_level",
            )
        ]

    def __str__(self) -> str:
        return f"{self.get_level_display()}: {self.name}"


class RiskType(models.TextChoices):
    """Environmental hazard types. DROUGHT added per Timor-Leste NAP 2021."""

    FLOOD = "FLOOD", _("Flood")
    LANDSLIDE = "LANDSLIDE", _("Landslide")
    COASTAL = "COASTAL", _("Coastal Erosion")
    FOREST_FIRE = "FOREST_FIRE", _("Forest Fire")
    DROUGHT = "DROUGHT", _("Drought / Water Scarcity")


class RiskLevel(models.TextChoices):
    LOW = "LOW", _("Low")
    MEDIUM = "MEDIUM", _("Medium")
    HIGH = "HIGH", _("High")


class RiskZone(models.Model):
    """Environmental risk zone polygon (PRD §4.4)."""

    name = models.CharField(_("name"), max_length=255)
    risk_type = models.CharField(_("risk type"), max_length=20, choices=RiskType.choices)
    risk_level = models.CharField(
        _("risk level"), max_length=10, choices=RiskLevel.choices, default=RiskLevel.MEDIUM
    )
    geometry = models.MultiPolygonField(_("zone"), srid=4326, spatial_index=True)

    history = HistoricalRecords()

    class Meta:
        verbose_name = _("risk zone")
        verbose_name_plural = _("risk zones")
        ordering = ("risk_type", "name")

    def __str__(self) -> str:
        return f"{self.get_risk_type_display()} – {self.name} ({self.get_risk_level_display()})"
