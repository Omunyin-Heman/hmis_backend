from django.contrib import admin

from .models import (
    RadiologyStudyType,
    RadiologyOrder,
    RadiologyImage,
    RadiologyReport,
)


# ==========================================================
# INLINE IMAGES
# ==========================================================

class RadiologyImageInline(admin.TabularInline):
    model = RadiologyImage
    extra = 0


# ==========================================================
# STUDY TYPES
# ==========================================================

@admin.register(RadiologyStudyType)
class RadiologyStudyTypeAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "modality",
        "active",
        "created_at",
    )

    search_fields = (
        "name",
        "modality",
    )

    list_filter = (
        "active",
        "modality",
    )

    ordering = ("name",)


# ==========================================================
# RADIOLOGY ORDERS
# ==========================================================

@admin.register(RadiologyOrder)
class RadiologyOrderAdmin(admin.ModelAdmin):

    list_display = (
        "id",
        "patient",
        "study_type",
        "priority",
        "status",
        "ordered_by",
        "scheduled_date",
        "created_at",
    )

    list_filter = (
        "priority",
        "status",
        "study_type",
    )

    search_fields = (
        "patient__first_name",
        "patient__last_name",
        "patient__patient_number",
    )

    readonly_fields = (
        "created_at",
    )

    inlines = [RadiologyImageInline]


# ==========================================================
# RADIOLOGY REPORTS
# ==========================================================

@admin.register(RadiologyReport)
class RadiologyReportAdmin(admin.ModelAdmin):

    list_display = (
        "id",
        "order",
        "radiologist",
        "status",
        "reported_at",
        "verified_at",
    )

    list_filter = (
        "status",
    )

    search_fields = (
        "order__patient__first_name",
        "order__patient__last_name",
    )

    readonly_fields = (
        "reported_at",
    )


# ==========================================================
# RADIOLOGY IMAGES
# ==========================================================

@admin.register(RadiologyImage)
class RadiologyImageAdmin(admin.ModelAdmin):

    list_display = (
        "id",
        "order",
        "description",
        "uploaded_by",
        "uploaded_at",
    )

    search_fields = (
        "description",
    )

    readonly_fields = (
        "uploaded_at",
    )