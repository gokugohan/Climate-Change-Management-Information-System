from rest_framework import permissions

SAFE = permissions.SAFE_METHODS


class RoleBasedAccess(permissions.BasePermission):
    """
    RBAC per PRD §8.1:
      ADMIN   – full control
      OFFICER – create/edit projects (write)
      VIEWER  – read-only
      AUDITOR – read-only (export reserved for a later milestone)
    """

    def has_permission(self, request, view):
        user = request.user
        if not (user and user.is_authenticated):
            return False
        if request.method in SAFE:
            return True
        # Write methods require admin or officer.
        return getattr(user, "can_write_projects", False)


class ReadOnly(permissions.BasePermission):
    def has_permission(self, request, view):
        return bool(
            request.user
            and request.user.is_authenticated
            and request.method in SAFE
        )
