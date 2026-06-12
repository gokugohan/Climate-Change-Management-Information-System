"""
Field Tracker — offline-capable PWA page for field officers (PRD §12:
mobile field data collection / offline sync for remote areas).

Staleness-proofing (why the previous attempt kept serving an outdated app):

1. ``sw.js`` is served by a Django view with ``never_cache`` — NOT from
   ``/static/``, where WhiteNoise's manifest storage adds long-lived cache
   headers that prevent the browser from ever seeing an updated worker.
2. The worker uses a *network-first* strategy for every GET: the cache is
   only read when the network is actually unreachable, so a deploy is
   picked up on the very next online page load.
3. The cache name embeds a version derived from the mtimes of the tracker
   template and the worker template, so every code change automatically
   invalidates old caches — nothing to remember to bump.
4. ``skipWaiting()`` + ``clients.claim()`` + ``updateViaCache: 'none'`` on
   registration make new workers take over immediately.
"""
from pathlib import Path

from django.conf import settings
from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import render
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.cache import never_cache
from django.views.generic import TemplateView

_TPL_DIR = Path(settings.BASE_DIR) / "templates" / "management"
_VERSION_SOURCES = (
    _TPL_DIR / "field_tracker.html",
    _TPL_DIR / "field_tracker_sw.js",
)


def tracker_version() -> str:
    """Cache-busting version: newest mtime of the tracker source files.

    Auto-bumps on every edit/deploy — no manual version constant to forget.
    """
    stamps = [int(p.stat().st_mtime) for p in _VERSION_SOURCES if p.exists()]
    return str(max(stamps)) if stamps else "0"


class FieldTrackerView(LoginRequiredMixin, TemplateView):
    """Offline-first progress tracking page (installable PWA)."""

    template_name = "management/field_tracker.html"

    @method_decorator(never_cache)
    def dispatch(self, *args, **kwargs):
        # never_cache: the service worker (network-first) and the browser
        # must always revalidate this page; only the SW cache may keep a
        # copy, as the offline fallback.
        return super().dispatch(*args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["tracker_version"] = tracker_version()
        return ctx


class FieldTrackerSWView(View):
    """Serve the service worker at /manage/field-tracker/sw.js.

    Served as a template (not a static file) so that:
    - ``Cache-Control: no-store`` guarantees the browser's update check
      always sees the newest worker bytes;
    - the version string is injected server-side.
    Contains no user data, so no login is required (a login redirect here
    would silently break worker updates after session expiry).
    """

    @method_decorator(never_cache)
    def get(self, request):
        response = render(
            request,
            "management/field_tracker_sw.js",
            {"tracker_version": tracker_version()},
            content_type="application/javascript",
        )
        response["Service-Worker-Allowed"] = "/manage/field-tracker/"
        return response
