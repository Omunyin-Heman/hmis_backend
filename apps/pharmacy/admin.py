from django.contrib import admin
from .models import (
    Drug,
    Dispensing,
    DrugInteraction,
    Inventory,
    PrescriptionReview,
)


admin.site.register(Drug)
admin.site.register(Dispensing)
admin.site.register(DrugInteraction)
admin.site.register(Inventory)


@admin.register(PrescriptionReview)
class PrescriptionReviewAdmin(admin.ModelAdmin):
    list_display = (
        "prescription",
        "facility",
        "pharmacist",
        "decision",
        "reviewed_at",
    )
    list_filter = ("decision", "facility", "reviewed_at")
    search_fields = (
        "prescription__drug",
        "prescription__patient__first_name",
        "prescription__patient__last_name",
        "pharmacist__username",
    )
    readonly_fields = (
        "prescription",
        "facility",
        "pharmacist",
        "decision",
        "notes",
        "prescription_snapshot",
        "reviewed_at",
    )
    ordering = ("-reviewed_at", "-id")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
