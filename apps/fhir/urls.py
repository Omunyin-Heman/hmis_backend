from django.urls import path
from .views import fhir_encounter

urlpatterns = [
    path("encounter/<int:pk>/", fhir_encounter),
]