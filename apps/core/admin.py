from django.contrib import admin
from .models import User, Facility, AuditLog, FacilityLetterhead


@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    list_display = ("email", "username", "is_staff")


@admin.register(Facility)
class FacilityAdmin(admin.ModelAdmin):
    list_display = ("name", "type", "location")


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "action", "model", "object_id")


@admin.register(FacilityLetterhead)
class FacilityLetterheadAdmin(admin.ModelAdmin):
    list_display = ("facility", "report_heading", "updated_at")
    list_select_related = ("facility",)
    search_fields = ("facility__name", "report_heading")
