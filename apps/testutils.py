"""Shared factories for the test suite (PostGIS-aware)."""
from django.contrib.gis.geos import MultiPolygon, Point, Polygon

from apps.accounts.models import User
from apps.geo.models import AdminLevel, AdministrativeArea, RiskLevel, RiskType, RiskZone


def square(lng, lat, half=0.5) -> MultiPolygon:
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


def make_municipality(name="TESTMUNI", lng=125.5, lat=-8.5) -> AdministrativeArea:
    return AdministrativeArea.objects.create(
        name=name,
        level=AdminLevel.MUNICIPALITY,
        geometry=square(lng, lat, 1.0),
    )


def make_zone(
    name="Test Flood Zone",
    risk_type=RiskType.FLOOD,
    risk_level=RiskLevel.HIGH,
    lng=125.5,
    lat=-8.5,
    half=0.1,
) -> RiskZone:
    return RiskZone.objects.create(
        name=name, risk_type=risk_type, risk_level=risk_level,
        geometry=square(lng, lat, half),
    )


def point(lng, lat) -> Point:
    return Point(lng, lat, srid=4326)


ROLE_PASSWORD = "test-pass-12345"


def make_role_users() -> dict:
    """One user per RBAC role; password is ROLE_PASSWORD for all."""
    users = {}
    for username, role in [
        ("t_admin", "ADMIN"),
        ("t_officer", "OFFICER"),
        ("t_viewer", "VIEWER"),
        ("t_auditor", "AUDITOR"),
    ]:
        u = User.objects.create_user(username=username, password=ROLE_PASSWORD, role=role)
        users[role] = u
    return users
