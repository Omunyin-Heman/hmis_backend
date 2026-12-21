from django.contrib import admin
from .models import (
    InventoryItem,
    PurchaseOrder,
    PurchaseOrderItem,
    StockIssue,
    StockIssueItem,
    StockReceipt,
    StockReceiptItem,
    StockLedger
)


admin.site.register(InventoryItem)
admin.site.register(PurchaseOrder)
admin.site.register(PurchaseOrderItem)
admin.site.register(StockIssue)
admin.site.register(StockIssueItem)
admin.site.register(StockReceipt)
admin.site.register(StockReceiptItem)
admin.site.register(StockLedger)