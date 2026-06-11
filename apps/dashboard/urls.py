from django.urls import path

from .views import national_map

app_name = "dashboard"

urlpatterns = [
    path("", national_map, name="national-map"),
]
