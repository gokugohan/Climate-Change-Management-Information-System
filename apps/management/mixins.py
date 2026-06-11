"""
Role-based access mixins implementing PRD §8.1 RBAC.

    ADMIN   – full control (always passes; superusers included)
    OFFICER – create/edit projects, budgets, updates, documents
    VIEWER  – read-only
    AUDITOR – read-only (export reserved for a later milestone)

Read views use ``LoginRequiredMixin`` directly (any authenticated role).
Write views use ``WriteRequiredMixin``; admin-only management uses
``AdminRequiredMixin``.
"""
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.core.exceptions import PermissionDenied


class RoleRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    #: Roles (besides ADMIN) permitted to access the view. None => any role.
    allowed_roles: tuple[str, ...] | None = None

    def test_func(self):
        user = self.request.user
        if getattr(user, "is_admin_role", False):
            return True
        if self.allowed_roles is None:
            return True
        return user.role in self.allowed_roles

    def handle_no_permission(self):
        # Authenticated-but-unauthorised users get 403, not a login redirect.
        if self.request.user.is_authenticated:
            raise PermissionDenied
        return super().handle_no_permission()


class WriteRequiredMixin(RoleRequiredMixin):
    """ADMIN or OFFICER may write project data."""

    allowed_roles = ("OFFICER",)


class AdminRequiredMixin(RoleRequiredMixin):
    """ADMIN-only (reference GIS data and user management)."""

    allowed_roles = ()
