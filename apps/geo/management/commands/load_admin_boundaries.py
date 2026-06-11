"""
Load Timor-Leste municipality boundaries from a GeoJSON file into
``AdministrativeArea``.

Expected GeoJSON: a FeatureCollection of (Multi)Polygon features, each with a
property holding the municipality name. Geometries are normalised to
MultiPolygon in SRID 4326.

Source suggestion: GADM level-1 for Timor-Leste, or a national dataset.

Usage:
    python manage.py load_admin_boundaries path/to/municipalities.geojson \
        --name-field NAME_1
"""
from django.contrib.gis.gdal import DataSource
from django.contrib.gis.geos import GEOSGeometry, MultiPolygon
from django.core.management.base import BaseCommand, CommandError

from apps.geo.models import AdminLevel, AdministrativeArea

# RAEOA Oe-Cusse Ambeno is a Special Administrative Region (peer of the
# municipalities). Names are matched case-insensitively against these tokens.
SPECIAL_REGION_TOKENS = ("oe-cusse", "oecusse", "oé-cusse", "oecussi", "ambeno", "raeoa")


class Command(BaseCommand):
    help = "Load municipality boundaries from a GeoJSON/Shapefile into AdministrativeArea."

    def add_arguments(self, parser):
        parser.add_argument("path", help="Path to a GeoJSON or Shapefile of municipalities.")
        parser.add_argument(
            "--name-field",
            default="name",
            help="Feature property holding the municipality name (default: 'name').",
        )
        parser.add_argument(
            "--country",
            default="Timor-Leste",
            help="Name of the country-level parent area (created if missing).",
        )

    def handle(self, *args, **options):
        path = options["path"]
        name_field = options["name_field"]

        try:
            ds = DataSource(path)
        except Exception as exc:  # GDAL raises a variety of errors
            raise CommandError(f"Could not open data source {path!r}: {exc}")

        layer = ds[0]
        if name_field not in layer.fields:
            raise CommandError(
                f"Name field {name_field!r} not in layer fields: {layer.fields}"
            )

        # Ensure the country-level parent exists. Its geometry is the union of
        # all loaded municipalities (computed after import).
        country, _created = AdministrativeArea.objects.get_or_create(
            name=options["country"],
            level=AdminLevel.COUNTRY,
            parent=None,
            defaults={"geometry": MultiPolygon(srid=4326)},
        )

        created = updated = 0
        for feature in layer:
            name = str(feature.get(name_field)).strip()
            geom = self._to_multipolygon(feature.geom.geos)
            is_special = any(tok in name.lower() for tok in SPECIAL_REGION_TOKENS)

            obj, was_created = AdministrativeArea.objects.update_or_create(
                name=name,
                level=AdminLevel.MUNICIPALITY,
                parent=country,
                defaults={"geometry": geom, "is_special_region": is_special},
            )
            created += int(was_created)
            updated += int(not was_created)
            tag = " [RAEOA special region]" if is_special else ""
            self.stdout.write(f"  {'+' if was_created else '~'} {name}{tag}")

        self.stdout.write(
            self.style.SUCCESS(
                f"Loaded municipalities: {created} created, {updated} updated."
            )
        )

    @staticmethod
    def _to_multipolygon(geom: GEOSGeometry) -> MultiPolygon:
        if geom.geom_type == "MultiPolygon":
            mp = geom
        elif geom.geom_type == "Polygon":
            mp = MultiPolygon(geom)
        else:
            raise CommandError(f"Unsupported geometry type: {geom.geom_type}")
        mp.srid = 4326
        return mp
