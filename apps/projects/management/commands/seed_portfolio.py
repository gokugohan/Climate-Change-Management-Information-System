"""
Seed a realistic national climate portfolio:

  * funding partners (delegates to ``seed_funders``)
  * risk zones spread across the municipalities (1–3 per municipality)
  * 100 projects across ALL municipalities, each with a location inside its
    municipality boundary, multi-year budgets linked to funding
    organizations, strategic alignments, and progress-report series that
    produce a realistic mix of ON_TRACK / BEHIND / STALLED / COMPLETED.

Deterministic (seeded RNG) and idempotent: seeded objects are keyed by name.
The early ad-hoc demo objects (seed_demo) are replaced.

    python manage.py seed_portfolio
"""
import random
from datetime import date, timedelta

from django.contrib.gis.geos import MultiPolygon, Point
from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import transaction

from apps.accounts.models import User
from apps.geo.models import AdminLevel, AdministrativeArea, RiskLevel, RiskType, RiskZone
from apps.projects.models import (
    Budget,
    Framework,
    FundingOrganization,
    FundingSource,
    Project,
    ProjectStatus,
    ProjectUpdate,
    StrategicAlignment,
)

OLD_DEMO_PROJECTS = [
    "Comoro Flood Resilience Works",
    "Hera Coastal Mangrove Restoration",
    "Dili Water Security Programme",
]
OLD_DEMO_ZONES = ["Comoro River Floodplain", "Eastern Dili Dry Zone"]

PROJECT_THEMES = [
    ("Flood Protection Works", RiskType.FLOOD),
    ("Mangrove Restoration", RiskType.COASTAL),
    ("Drought-Resilient Agriculture", RiskType.DROUGHT),
    ("Community Reforestation", RiskType.FOREST_FIRE),
    ("Slope Stabilisation", RiskType.LANDSLIDE),
    ("Water Supply Resilience", RiskType.DROUGHT),
    ("Coastal Defence Upgrading", RiskType.COASTAL),
    ("Early Warning System", RiskType.FLOOD),
    ("Climate-Smart Irrigation", RiskType.DROUGHT),
    ("Solar Electrification", None),
    ("Watershed Management", RiskType.FLOOD),
    ("Agroforestry Development", None),
]

NAP_REFS = ["NAP-AGR-1", "NAP-WAT-2", "NAP-DRM-3", "NAP-FOR-4", "NAP-CST-5"]
NDC_REFS = ["NDC-MIT-1", "NDC-ADA-2", "NDC-ENE-3"]


def random_point_in(area: AdministrativeArea) -> Point:
    """Random point inside the area's polygon (rejection sampling)."""
    xmin, ymin, xmax, ymax = area.geometry.extent
    for _ in range(200):
        pt = Point(random.uniform(xmin, xmax), random.uniform(ymin, ymax), srid=4326)
        if area.geometry.contains(pt):
            return pt
    return area.geometry.centroid


class Command(BaseCommand):
    help = "Seed funding partners, risk zones and a 100-project portfolio."

    @transaction.atomic
    def handle(self, *args, **options):
        random.seed(42)
        today = date.today()

        # 1. Funding partners ------------------------------------------------
        call_command("seed_funders")
        funders = list(FundingOrganization.objects.all())
        gov = FundingOrganization.objects.filter(short_name="GoTL").first()

        # Replace the early ad-hoc demo data.
        Project.objects.filter(title__in=OLD_DEMO_PROJECTS).delete()
        RiskZone.objects.filter(name__in=OLD_DEMO_ZONES).delete()

        munis = list(
            AdministrativeArea.objects.filter(
                level=AdminLevel.MUNICIPALITY, geometry__isnull=False
            ).order_by("name")
        )
        officer = User.objects.filter(role="OFFICER").first()

        # 2. Risk zones: 1–3 per municipality --------------------------------
        zone_count = 0
        for muni in munis:
            for i in range(random.randint(1, 3)):
                rtype = random.choice(list(RiskType))
                rlevel = random.choice(list(RiskLevel))
                name = f"{muni.name.title()} {rtype.label.split(' /')[0]} Zone {i + 1}"
                centre = random_point_in(muni)
                poly = centre.buffer(random.uniform(0.02, 0.07))
                _, created = RiskZone.objects.update_or_create(
                    name=name,
                    defaults={
                        "risk_type": rtype,
                        "risk_level": rlevel,
                        "geometry": MultiPolygon(poly, srid=4326),
                    },
                )
                zone_count += int(created)
        self.stdout.write(f"  risk zones: {zone_count} created")

        # 3. 100 projects across all municipalities --------------------------
        created_projects = 0
        statuses = (
            [ProjectStatus.ACTIVE] * 5
            + [ProjectStatus.PLANNED] * 2
            + [ProjectStatus.COMPLETED] * 2
            + [ProjectStatus.ON_HOLD] * 1
        )
        for n in range(1, 101):
            muni = munis[(n - 1) % len(munis)]
            theme, _hazard = random.choice(PROJECT_THEMES)
            title = f"{muni.name.title()} {theme} (TLS-{n:03d})"
            status = random.choice(statuses)

            start = today - timedelta(days=random.randint(120, 900))
            end = start + timedelta(days=random.randint(540, 1260))
            if status == ProjectStatus.COMPLETED and end > today:
                end = today - timedelta(days=random.randint(10, 120))
            budget_total = random.choice([150, 250, 400, 600, 850, 1200, 2000, 3500]) * 1000

            project, created = Project.objects.get_or_create(
                title=title,
                defaults={
                    "description": f"{theme} programme in {muni.name.title()} municipality.",
                    "status": status,
                    "location": random_point_in(muni),
                    "municipality": muni,
                    "budget_total": budget_total,
                    "start_date": start,
                    "end_date": end,
                    "created_by": officer,
                },
            )
            if not created:
                continue
            created_projects += 1

            # Budgets: 1–3 fiscal years, each line tied to a funder.
            years = random.sample([2024, 2025, 2026], k=random.randint(1, 3))
            share = budget_total / len(years)
            for fy in years:
                org = random.choice(funders)
                source = (
                    FundingSource.GCF if org.short_name == "GCF"
                    else FundingSource.GOV if gov and org.pk == gov.pk
                    else FundingSource.DONOR
                )
                spent_ratio = random.uniform(0.1, 0.9) if status != ProjectStatus.PLANNED else 0
                Budget.objects.create(
                    project=project,
                    fiscal_year=fy,
                    allocated_amount=round(share, 2),
                    spent_amount=round(share * spent_ratio, 2),
                    funding_source=source,
                    organization=org,
                )

            # Strategic alignment for ~60% of projects.
            if random.random() < 0.6:
                fw = random.choice([Framework.NAP, Framework.NDC])
                ref = random.choice(NAP_REFS if fw == Framework.NAP else NDC_REFS)
                StrategicAlignment.objects.create(project=project, framework=fw, reference=ref)

            # Progress reports shaping the tracking mix.
            if status == ProjectStatus.PLANNED:
                continue
            if status == ProjectStatus.COMPLETED:
                final, last_gap, profile = 100, random.randint(5, 60), "done"
            else:
                profile = random.choices(["on_track", "behind", "stalled"], [5, 3, 2])[0]
                if profile == "on_track":
                    final, last_gap = random.randint(45, 85), random.randint(5, 60)
                elif profile == "behind":
                    final, last_gap = random.randint(5, 30), random.randint(5, 60)
                else:  # stalled
                    final, last_gap = random.randint(20, 60), random.randint(100, 240)

            n_reports = random.randint(2, 5)
            first_gap = min((today - start).days - 10, 400)
            for i in range(n_reports):
                frac = (i + 1) / n_reports
                ProjectUpdate.objects.create(
                    project=project,
                    progress_percent=max(1, round(final * frac)),
                    update_date=today - timedelta(
                        days=round(last_gap + (first_gap - last_gap) * (1 - frac))
                    ),
                    notes="Quarterly monitoring report.",
                )

        self.stdout.write(f"  projects: {created_projects} created")

        # Summary -------------------------------------------------------------
        tracking = {}
        for p in Project.objects.prefetch_related("updates"):
            tracking[p.tracking_status] = tracking.get(p.tracking_status, 0) + 1
        self.stdout.write(self.style.SUCCESS(
            f"Portfolio: {Project.objects.count()} projects, "
            f"{RiskZone.objects.count()} risk zones, "
            f"{FundingOrganization.objects.count()} funders | tracking mix: {tracking}"
        ))
