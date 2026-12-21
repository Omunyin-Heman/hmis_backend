from rest_framework.routers import DefaultRouter

from .views import (
    LabAnalyzerViewSet,
    LabAnalyzerTestMappingViewSet,
    LabAnalyzerParameterMappingViewSet,
    LabStockViewSet,
    LabTestViewSet,
    LabTestParameterViewSet,
    LabOrderViewSet,
    SampleViewSet,
    LabResultViewSet,
    LabReferenceRangeViewSet,
    LabTestTariffViewSet,
    LabReagentRequestOptionsViewSet,
    LabReagentRequestViewSet,
    LabReagentConsumptionViewSet,
)

router = DefaultRouter()

router.register(
    r"stock",
    LabStockViewSet,
    basename="lab-stock",
)

router.register(
    r"tests",
    LabTestViewSet,
    basename="lab-test",
)

router.register(
    r"parameters",
    LabTestParameterViewSet,
    basename="lab-test-parameter",
)

router.register(
    r"tariffs",
    LabTestTariffViewSet,
    basename="lab-test-tariff",
)

router.register(
    r"reagent-requests",
    LabReagentRequestViewSet,
    basename="lab-reagent-request",
)

router.register(
    r"reagent-consumptions",
    LabReagentConsumptionViewSet,
    basename="lab-reagent-consumption",
)

router.register(
    r"reagent-request-options",
    LabReagentRequestOptionsViewSet,
    basename="lab-reagent-request-options",
)
router.register(
    r"reference-ranges",
    LabReferenceRangeViewSet,
    basename="lab-reference-range",
)

router.register(
    r"orders",
    LabOrderViewSet,
    basename="lab-order",
)

router.register(
    r"samples",
    SampleViewSet,
    basename="sample",
)

router.register(
    r"results",
    LabResultViewSet,
    basename="lab-result",
)




router.register(
    r"analyzers",
    LabAnalyzerViewSet,
    basename="lab-analyzer",
)

router.register(
    r"analyzer-test-mappings",
    LabAnalyzerTestMappingViewSet,
    basename="lab-analyzer-test-mapping",
)

router.register(
    r"analyzer-parameter-mappings",
    LabAnalyzerParameterMappingViewSet,
    basename="lab-analyzer-parameter-mapping",
)

urlpatterns = router.urls
