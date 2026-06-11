"""Record authentication events (PRD §8.2 audit requirement)."""
from django.contrib.auth.signals import (
    user_logged_in,
    user_logged_out,
    user_login_failed,
)
from django.dispatch import receiver

from .models import AuthEvent


def _client_meta(request):
    if request is None:
        return None, ""
    ip = request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")[0].strip() or \
        request.META.get("REMOTE_ADDR")
    agent = request.META.get("HTTP_USER_AGENT", "")[:255]
    return ip, agent


@receiver(user_logged_in)
def log_login(sender, request, user, **kwargs):
    ip, agent = _client_meta(request)
    AuthEvent.objects.create(
        event=AuthEvent.Event.LOGIN, username=user.get_username(),
        user=user, ip_address=ip, user_agent=agent,
    )


@receiver(user_logged_out)
def log_logout(sender, request, user, **kwargs):
    if user is None:
        return
    ip, agent = _client_meta(request)
    AuthEvent.objects.create(
        event=AuthEvent.Event.LOGOUT, username=user.get_username(),
        user=user, ip_address=ip, user_agent=agent,
    )


@receiver(user_login_failed)
def log_login_failed(sender, credentials, request, **kwargs):
    ip, agent = _client_meta(request)
    AuthEvent.objects.create(
        event=AuthEvent.Event.LOGIN_FAILED,
        username=str(credentials.get("username", ""))[:150],
        ip_address=ip, user_agent=agent,
    )
