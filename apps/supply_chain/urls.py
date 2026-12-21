from rest_framework.routers import DefaultRouter
from .views import (
    StoreLocationViewSet,
    InventoryItemViewSet,
    SupplierViewSet,
    PurchaseRequisitionViewSet,
    PurchaseOrderViewSet,
    StockReceiptViewSet,
    StockIssueViewSet,
    StockViewSet,
    StockLedgerViewSet,
    StockAdjustmentViewSet,
    StockTransferViewSet,
    InventoryPriceViewSet,
)

router = DefaultRouter()
router.register('locations', StoreLocationViewSet, basename='locations')
router.register('items', InventoryItemViewSet)
router.register('suppliers', SupplierViewSet)
router.register('requisitions', PurchaseRequisitionViewSet)
router.register('orders', PurchaseOrderViewSet)
router.register('receipts', StockReceiptViewSet)
router.register('issues', StockIssueViewSet)
router.register('transfers', StockTransferViewSet, basename='transfers')
router.register('stock', StockViewSet, basename='stock')
router.register('ledger', StockLedgerViewSet, basename='ledger')
router.register('adjustments', StockAdjustmentViewSet)
router.register('prices', InventoryPriceViewSet, basename='prices')

urlpatterns = router.urls