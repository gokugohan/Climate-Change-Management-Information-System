"""
Seed the main climate finance organizations active in Timor-Leste, link
existing GCF-source budget lines to the Green Climate Fund organization, and
add sample progress reports to the demo projects so the Progress Tracking
page has data. Idempotent.

    python manage.py seed_funders
"""
from datetime import date, timedelta

from django.core.management.base import BaseCommand

from apps.projects.models import (
    Budget,
    FundingOrganization,
    FundingSource,
    OrgType,
    Project,
    ProjectUpdate,
)

FUNDERS = [
    # (name, short, type, website)
    ("Green Climate Fund", "GCF", OrgType.CLIMATE_FUND, "https://www.greenclimate.fund"),
    ("Global Environment Facility", "GEF", OrgType.CLIMATE_FUND, "https://www.thegef.org"),
    ("Adaptation Fund", "AF", OrgType.CLIMATE_FUND, "https://www.adaptation-fund.org"),
    ("Government of Timor-Leste", "GoTL", OrgType.GOVERNMENT, "http://timor-leste.gov.tl"),
    ("United Nations Development Programme", "UNDP", OrgType.MULTILATERAL, "https://www.undp.org"),
    ("Asian Development Bank", "ADB", OrgType.MULTILATERAL, "https://www.adb.org"),
    ("World Bank", "WB", OrgType.MULTILATERAL, "https://www.worldbank.org"),
    ("Japan International Cooperation Agency", "JICA", OrgType.BILATERAL, "https://www.jica.go.jp"),
    ("European Union", "EU", OrgType.MULTILATERAL, "https://europa.eu"),
    ("Australian Department of Foreign Affairs and Trade", "DFAT", OrgType.BILATERAL, "https://www.dfat.gov.au"),
]


class Command(BaseCommand):
    help = "Seed climate finance organizations and demo progress reports."

    def handle(self, *args, **options):
        orgs = {}
        for name, short, otype, site in FUNDERS:
            org, created = FundingOrganization.objects.get_or_create(
                name=name,
                defaults={"short_name": short, "org_type": otype, "website": site},
            )
            orgs[short] = org
            self.stdout.write(f"  {'+' if created else '~'} {name}")

        # Attach the GCF organization to budget lines recorded as GCF-source.
        linked = Budget.objects.filter(
            funding_source=FundingSource.GCF, organization__isnull=True
        ).update(organization=orgs["GCF"].pk)
        self.stdout.write(f"  linked {linked} GCF budget lines to Green Climate Fund")

        # Sample progress series for the demo projects (only if none exist).
        today = date.today()
        series = {
            # title -> list of (days_ago, pct) — last one recent => ON_TRACK
            "Comoro Flood Resilience Works": [(150, 10), (90, 30), (30, 55)],
            # last report long ago => STALLED
            "Hera Coastal Mangrove Restoration": [(200, 5), (120, 15)],
            "Dili Water Security Programme": [(100, 20), (45, 40), (10, 70)],
        }
        for title, points in series.items():
            project = Project.objects.filter(title=title).first()
            if project is None or project.updates.exists():
                continue
            for days_ago, pct in points:
                ProjectUpdate.objects.create(
                    project=project,
                    progress_percent=pct,
                    update_date=today - timedelta(days=days_ago),
                    notes="Seeded progress report.",
                )
            self.stdout.write(f"  + {len(points)} progress reports for {title}")

        self.stdout.write(self.style.SUCCESS("Funding organizations seeded."))
