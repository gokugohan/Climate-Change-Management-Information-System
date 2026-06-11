"""
Seed a small demo dataset (one municipality, two risk zones, three projects)
so the dashboard and spatial rules can be exercised without a real boundary
import. Coordinates are around Dili, Timor-Leste.

    python manage.py seed_demo
"""
from django.contrib.gis.geos import MultiPolygon, Point, Polygon
from django.core.management.base import BaseCommand

from apps.geo.models import (
    AdminLevel,
    AdministrativeArea,
    RiskLevel,
    RiskType,
    RiskZone,
)
from apps.projects.models import Budget, FundingSource, Project, ProjectStatus


def square(lng, lat, half=0.05):
    """Axis-aligned square polygon (SRID 4326) centred on lng/lat."""
    poly = Polygon(
        (
            (lng - half, lat - half),
            (lng - half, lat + half),
            (lng + half, lat + half),
            (lng + half, lat - half),
            (lng - half, lat - half),
        ),
        srid=4326,
    )
    return MultiPolygon(poly, srid=4326)


class Command(BaseCommand):
    help = "Create a small demo dataset around Dili."

    def handle(self, *args, **options):
        country, _ = AdministrativeArea.objects.get_or_create(
            name="Timor-Leste", level=AdminLevel.COUNTRY, parent=None,
            defaults={"geometry": square(125.7, -8.74, half=1.5)},
        )
        dili, _ = AdministrativeArea.objects.get_or_create(
            name="Díli", level=AdminLevel.MUNICIPALITY, parent=country,
            defaults={"geometry": square(125.57, -8.55, half=0.2)},
        )

        flood, _ = RiskZone.objects.get_or_create(
            name="Comoro River Floodplain", risk_type=RiskType.FLOOD,
            defaults={"risk_level": RiskLevel.HIGH, "geometry": square(125.52, -8.56, 0.03)},
        )
        drought, _ = RiskZone.objects.get_or_create(
            name="Eastern Dili Dry Zone", risk_type=RiskType.DROUGHT,
            defaults={"risk_level": RiskLevel.MEDIUM, "geometry": square(125.62, -8.55, 0.03)},
        )

        demo = [
            # (title, lng, lat, status) — first one sits inside the flood zone.
            ("Comoro Flood Resilience Works", 125.52, -8.56, ProjectStatus.ACTIVE),
            ("Hera Coastal Mangrove Restoration", 125.70, -8.52, ProjectStatus.PLANNED),
            ("Dili Water Security Programme", 125.62, -8.55, ProjectStatus.ACTIVE),
        ]
        created = 0
        for title, lng, lat, status in demo:
            project, was_created = Project.objects.get_or_create(
                title=title,
                defaults={
                    "location": Point(lng, lat, srid=4326),
                    "municipality": dili,
                    "status": status,
                    "budget_total": 500000,
                },
            )
            if was_created:
                Budget.objects.create(
                    project=project, fiscal_year=2026,
                    allocated_amount=500000, spent_amount=120000,
                    funding_source=FundingSource.GCF,
                )
            created += int(was_created)
            self.stdout.write(
                f"  {title}: at_risk={project.is_at_risk()}"
            )

        self.stdout.write(self.style.SUCCESS(f"Demo seed complete ({created} new projects)."))
