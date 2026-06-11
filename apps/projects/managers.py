from django.contrib.gis.db.models.functions import Distance
from django.contrib.gis.measure import D
from django.db import models
from django.db.models import Exists, OuterRef


class ProjectQuerySet(models.QuerySet):
    """Spatial business-logic queries (PRD §5)."""

    def nearby(self, point, radius_m):
        """Rule 2 — projects within ``radius_m`` metres of a point/geometry."""
        return (
            self.filter(location__distance_lte=(point, D(m=radius_m)))
            .annotate(distance=Distance("location", point))
            .order_by("distance")
        )

    def in_any_risk_zone(self):
        """Rule 1 — projects whose location falls inside any RiskZone polygon."""
        from apps.geo.models import RiskZone

        containing = RiskZone.objects.filter(geometry__contains=OuterRef("location"))
        return self.filter(Exists(containing))

    def for_municipality(self, area):
        """Rule 3 — projects linked to a given municipality."""
        return self.filter(municipality=area)


class ProjectManager(models.Manager.from_queryset(ProjectQuerySet)):
    pass
