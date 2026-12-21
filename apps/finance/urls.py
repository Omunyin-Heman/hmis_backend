from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import BillViewSet, PaymentViewSet, finance_dashboard

router = DefaultRouter()
router.register("bills", BillViewSet, basename="finance-bills")
router.register("payments", PaymentViewSet, basename="finance-payments")

urlpatterns = [
    path("dashboard/", finance_dashboard, name="finance-dashboard"),
    path("", include(router.urls)),
]
