from rest_framework.routers import DefaultRouter

from .views import (
    RadiologyStudyTypeViewSet,
    RadiologyOrderViewSet,
    RadiologyReportViewSet,
    RadiologyImageViewSet,
)

router = DefaultRouter()

router.register(
    r"study-types",
    RadiologyStudyTypeViewSet,
    basename="radiology-study-type",
)

router.register(
    r"orders",
    RadiologyOrderViewSet,
    basename="radiology-order",
)

router.register(
    r"reports",
    RadiologyReportViewSet,
    basename="radiology-report",
)

router.register(
    r"images",
    RadiologyImageViewSet,
    basename="radiology-image",
)

urlpatterns = router.urls