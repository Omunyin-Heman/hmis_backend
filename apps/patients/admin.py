from django.contrib import admin
from .models import Patient, Allergy


@admin.register(Patient)
class PatientAdmin(admin.ModelAdmin):
    list_display = ("id", "first_name", "last_name", "gender")
    search_fields = ("first_name", "last_name")


@admin.register(Allergy)
class AllergyAdmin(admin.ModelAdmin):
    list_display = ("patient", "allergen", "reaction")