from django.contrib import admin
from .models import (
    LabTest,
    LabTestParameter,
    LabOrder,
    LabOrderItem,
    LabResult,
    Sample,
    LabReferenceRange,
)


@admin.register(LabReferenceRange)
class LabReferenceRangeAdmin(admin.ModelAdmin):
    list_display = (
        "parameter",
        "sex",
        "min_age_years",
        "max_age_years",
        "display_range",
        "unit",
        "is_approved",
        "updated_at",
    )

    list_filter = (
        "is_approved",
        "sex",
        "parameter__test",
    )

    search_fields = (
        "parameter__name",
        "parameter__code",
        "parameter__test__name",
        "display_range",
        "notes",
    )

    readonly_fields = ("created_at", "updated_at")
    list_per_page = 50




@admin.register(LabTestParameter)
class LabTestParameterAdmin(admin.ModelAdmin):
    list_display = (
        "test",
        "code",
        "name",
        "unit",
        "active",
        "required_for_verification",
        "display_order",
    )

    list_filter = (
        "active",
        "required_for_verification",
        "test",
    )

    search_fields = (
        "test__name",
        "test__code",
        "name",
        "code",
    )

    list_per_page = 50

admin.site.register(LabTest)
admin.site.register(LabOrder)
admin.site.register(LabOrderItem)
admin.site.register(LabResult)
admin.site.register(Sample)
