"""
Seed one demonstration user per RBAC role (PRD §8.1).

    python manage.py seed_users [--password SECRET]

Idempotent: existing users (matched by username) keep their password unless
``--reset-password`` is passed, but always have their role/unit re-applied.
"""
from django.core.management.base import BaseCommand

from apps.accounts.models import Role, User

DEFAULT_PASSWORD = "ccmis12345"

# username -> (role, email, ministry_unit, is_staff, is_superuser)
SEED_USERS = {
    "admin_ndcc": (
        Role.ADMIN, "admin_ndcc@ndcc.gov.tl",
        "National Directorate for Climate Change (NDCC)", True, True,
    ),
    "officer_ndcc": (
        Role.OFFICER, "officer@ndcc.gov.tl",
        "NDCC — Project Management Unit", False, False,
    ),
    "analyst_view": (
        Role.VIEWER, "analyst@environment.gov.tl",
        "Secretariat of State for Environment", False, False,
    ),
    "auditor_gcf": (
        Role.AUDITOR, "auditor@audit.gov.tl",
        "National Audit / GCF reporting", False, False,
    ),
}


class Command(BaseCommand):
    help = "Create one demonstration user for each RBAC role."

    def add_arguments(self, parser):
        parser.add_argument("--password", default=DEFAULT_PASSWORD,
                            help=f"Password for newly created users (default: {DEFAULT_PASSWORD}).")
        parser.add_argument("--reset-password", action="store_true",
                            help="Also reset the password of users that already exist.")

    def handle(self, *args, **options):
        password = options["password"]
        reset = options["reset_password"]

        for username, (role, email, unit, is_staff, is_superuser) in SEED_USERS.items():
            user, created = User.objects.get_or_create(
                username=username,
                defaults={"email": email},
            )
            user.role = role
            user.email = email
            user.ministry_unit = unit
            user.is_staff = is_staff or is_superuser  # staff required for /admin/
            user.is_superuser = is_superuser
            if created or reset:
                user.set_password(password)
            user.save()

            su = " (superuser)" if is_superuser else ""
            tag = "created" if created else ("updated (pw reset)" if reset else "updated")
            self.stdout.write(f"  {username:14} [{role:7}] {tag}{su}")

        self.stdout.write(self.style.SUCCESS(
            f"Seeded {len(SEED_USERS)} role users. "
            f"New accounts use password: {password!r}"
        ))
