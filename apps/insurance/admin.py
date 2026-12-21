from django.contrib import admin
from .models import InsurancePolicy, Claim, ClaimItem, InsuranceProvider


admin.site.register(InsuranceProvider)


@admin.register(InsurancePolicy)
class InsurancePolicyAdmin(admin.ModelAdmin):
    list_display = ("patient", "provider", "policy_number", "status")


@admin.register(Claim)
class ClaimAdmin(admin.ModelAdmin):
    list_display = ("claim_no", "policy", "status", "submitted_at")


@admin.register(ClaimItem)
class ClaimItemAdmin(admin.ModelAdmin):
    list_display = ("claim", "description", "approved_amount", "decision")