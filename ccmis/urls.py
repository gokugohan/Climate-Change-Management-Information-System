from django.contrib import admin
from django.conf import settings
from django.conf.urls.static import static
from django.urls import include, path
from django.views.generic import RedirectView, TemplateView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/", include("django.contrib.auth.urls")),
    path("api/", include("apps.api.urls")),
    # GIS dashboard lives under a URL that says what it is.
    path("manage/gis/", include("apps.dashboard.urls")),
    path(
        "dashboard/",
        RedirectView.as_view(pattern_name="dashboard:national-map", permanent=True),
    ),
    path("manage/", include("apps.management.urls")),
    path("sw.js", TemplateView.as_view(template_name="sw.js", content_type="application/javascript")),
    path("", RedirectView.as_view(pattern_name="management:home", permanent=False)),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

admin.site.site_header = "Timor-Leste CCMIS"
admin.site.site_title = "Timor-Leste CCMIS"
admin.site.index_title = "Climate Change Management Information System"
