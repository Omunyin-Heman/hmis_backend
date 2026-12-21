from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import views
from .views import insurance_dashboard

router = DefaultRouter()
router.register("providers", views.InsuranceProviderViewSet, basename="insurance-provider")
router.register("plans", views.InsurancePlanViewSet, basename="insurance-plan")

urlpatterns = [
    path("dashboard/", insurance_dashboard),
    path("analytics/", views.insurance_analytics_dashboard),
    path("", include(router.urls)),
]
