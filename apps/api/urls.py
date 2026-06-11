from django.urls import include, path
from rest_framework.authtoken.views import obtain_auth_token
from rest_framework.routers import DefaultRouter

from .views import (
    BudgetViewSet,
    MunicipalityRiskSummaryView,
    ProjectViewSet,
    RiskZoneViewSet,
)

router = DefaultRouter()
router.register(r"projects", ProjectViewSet, basename="project")
router.register(r"risk-zones", RiskZoneViewSet, basename="riskzone")
router.register(r"budgets", BudgetViewSet, basename="budget")

urlpatterns = [
    path(
        "municipalities/<int:pk>/risk-summary/",
        MunicipalityRiskSummaryView.as_view(),
        name="municipality-risk-summary",
    ),
    path("", include(router.urls)),
    path("auth-token/", obtain_auth_token, name="auth-token"),
    path("auth/", include("rest_framework.urls")),  # session login for browsable API
]
