from .models import SystemSettings


def system_settings(request):
    """Expose the (cached) system settings singleton to all templates."""
    return {"system_settings": SystemSettings.load()}
