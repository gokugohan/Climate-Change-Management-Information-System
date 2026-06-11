"""
Load the full Timor-Leste administrative hierarchy (country, 13 municipalities,
65 administrative posts, 442 sucos) from the ``static/areas.sql`` MySQL dump.

The dump's columns are (id, area_name, area_code, parent_id, area_level, ...),
where ``parent_id`` holds the parent's ``area_code`` and levels are
1=country, 2=municipality, 3=administrative post, 4=suco. Rows are upserted
by ``area_code``, so the command is idempotent.

Reconciliation with the boundaries already loaded from ``static/tls.geojson``:

* Municipalities are matched to existing rows by name alias (the dump spells
  LIQUICA / VIQUEQUE / SAR OF OECUSSE where the GeoJSON has LIQUISA / VIQUEUE
  / OECUSSE) so their geometries are kept; the dump's names become canonical.
* The dump predates 2022, when Atauro was elevated from a Dili administrative
  post (TLS006001) to a municipality. If an ATAURO municipality exists, the
  Atauro post (and therefore its sucos) is re-parented under it.

Usage:
    python manage.py load_areas_sql static/areas.sql
"""
import re

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.geo.models import AdminLevel, AdministrativeArea

# Quoted values may contain MySQL-escaped apostrophes (e.g. 'Bado-Ho\'o').
QUOTED = r"'(?:[^'\\]|\\.)*'"
ROW_RE = re.compile(
    rf"\(\s*(?P<id>\d+),\s*(?P<name>{QUOTED}),\s*(?P<code>{QUOTED}),"
    rf"\s*(?P<parent>{QUOTED}),\s*(?P<level>\d+),\s*(?P<status>\d+),"
)


def unquote(value: str) -> str:
    return value[1:-1].replace("\\'", "'").replace('\\"', '"').strip()

LEVEL_MAP = {
    1: AdminLevel.COUNTRY,
    2: AdminLevel.MUNICIPALITY,
    3: AdminLevel.ADMIN_POST,
    4: AdminLevel.SUCO,
}

# GeoJSON-spelled DB names -> dump-spelled names, for matching existing rows.
NAME_ALIASES = {
    "LIQUISA": "LIQUICA",
    "VIQUEUE": "VIQUEQUE",
    "OECUSSE": "SAR OF OECUSSE",
}

ATAURO_POST_CODE = "TLS006001"


class Command(BaseCommand):
    help = "Load municipalities, administrative posts and sucos from areas.sql."

    def add_arguments(self, parser):
        parser.add_argument("path", help="Path to the areas.sql dump.")

    @transaction.atomic
    def handle(self, *args, **options):
        try:
            with open(options["path"], encoding="utf-8") as fh:
                text = fh.read()
        except OSError as exc:
            raise CommandError(f"Could not read {options['path']!r}: {exc}")

        rows = [
            {
                "name": unquote(m["name"]),
                "code": unquote(m["code"]),
                "parent": unquote(m["parent"]),
                "level": int(m["level"]),
                "active": m["status"] == "1",
            }
            for m in ROW_RE.finditer(text)
        ]
        if not rows:
            raise CommandError("No rows parsed — is this the right dump file?")
        rows.sort(key=lambda r: r["level"])

        # Existing rows (e.g. loaded from tls.geojson), keyed by alias-resolved
        # name, so codes attach to them instead of creating duplicates.
        existing = {
            NAME_ALIASES.get(a.name.upper(), a.name.upper()): a
            for a in AdministrativeArea.objects.filter(
                level__in=[AdminLevel.COUNTRY, AdminLevel.MUNICIPALITY]
            )
        }
        atauro_muni = AdministrativeArea.objects.filter(
            level=AdminLevel.MUNICIPALITY, name__iexact="ATAURO"
        ).first()

        by_code: dict[str, AdministrativeArea] = {}
        created = updated = skipped = 0

        for row in rows:
            if not row["active"]:
                skipped += 1
                continue
            level = LEVEL_MAP[row["level"]]
            parent = by_code.get(row["parent"])

            # Pre-2022 dump: re-home the Atauro post under the present-day
            # ATAURO municipality when it exists.
            if row["code"] == ATAURO_POST_CODE and atauro_muni is not None:
                parent = atauro_muni

            match = AdministrativeArea.objects.filter(code=row["code"]).first()
            if match is None and level in (AdminLevel.COUNTRY, AdminLevel.MUNICIPALITY):
                match = existing.get(row["name"].upper())

            if match is not None:
                match.name = row["name"]
                match.code = row["code"]
                if parent is not None:
                    match.parent = parent
                match.save()
                updated += 1
            else:
                match = AdministrativeArea.objects.create(
                    name=row["name"],
                    code=row["code"],
                    level=level,
                    parent=parent,
                    geometry=None,
                )
                created += 1
            by_code[row["code"]] = match

        for lvl in AdminLevel:
            n = AdministrativeArea.objects.filter(level=lvl).count()
            self.stdout.write(f"  {lvl.label}: {n}")
        self.stdout.write(
            self.style.SUCCESS(
                f"Areas loaded: {created} created, {updated} updated, {skipped} inactive skipped."
            )
        )
