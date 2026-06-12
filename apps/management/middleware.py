from django.shortcuts import render
from django.utils import timezone


class MaintenanceModeMiddleware:
    """Show a full-page 503 maintenance screen to non-admin users when
    SystemSettings.maintenance_mode is True. Admins can still access
    everything normally."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        from .models import SystemSettings

        settings = SystemSettings.load()

        if settings.maintenance_mode:
            # Admins bypass maintenance mode entirely
            user = getattr(request, "user", None)
            is_admin = user and user.is_authenticated and getattr(user, "is_admin_role", False)

            # Also allow access to the Django admin and login/logout URLs
            allowed_paths = ("/admin/", "/accounts/login/", "/accounts/logout/")
            is_allowed_path = any(request.path.startswith(p) for p in allowed_paths)

            if not is_admin and not is_allowed_path:
                return render(
                    request,
                    "maintenance.html",
                    {"settings": settings},
                    status=503,
                )

        response = self.get_response(request)
        return response
