"""Auth-event audit logging and role helper tests."""
from django.test import TestCase

from apps.accounts.models import AuthEvent, User
from apps.testutils import ROLE_PASSWORD, make_role_users


class AuthEventTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.users = make_role_users()

    def test_login_recorded(self):
        self.client.login(username="t_officer", password=ROLE_PASSWORD)
        self.assertTrue(
            AuthEvent.objects.filter(username="t_officer", event=AuthEvent.Event.LOGIN).exists()
        )

    def test_failed_login_recorded(self):
        self.client.login(username="t_officer", password="wrong")
        self.assertTrue(
            AuthEvent.objects.filter(
                username="t_officer", event=AuthEvent.Event.LOGIN_FAILED
            ).exists()
        )

    def test_logout_recorded(self):
        self.client.login(username="t_admin", password=ROLE_PASSWORD)
        self.client.logout()
        self.assertTrue(
            AuthEvent.objects.filter(username="t_admin", event=AuthEvent.Event.LOGOUT).exists()
        )


class RoleHelperTests(TestCase):
    def test_role_helpers(self):
        users = make_role_users()
        self.assertTrue(users["ADMIN"].is_admin_role)
        self.assertTrue(users["ADMIN"].can_write_projects)
        self.assertTrue(users["OFFICER"].can_write_projects)
        self.assertFalse(users["VIEWER"].can_write_projects)
        self.assertTrue(users["AUDITOR"].is_auditor)
        self.assertFalse(users["AUDITOR"].can_write_projects)

    def test_superuser_counts_as_admin_role(self):
        su = User.objects.create_superuser("t_root", password=ROLE_PASSWORD, role="VIEWER")
        self.assertTrue(su.is_admin_role)

    def test_user_history_excludes_credentials(self):
        u = User.objects.create_user("t_hist", password=ROLE_PASSWORD, role="VIEWER")
        record = u.history.first()
        self.assertFalse(hasattr(record, "password"))
