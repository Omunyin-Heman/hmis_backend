from django.urls import path
from .views import intelligence_dashboard

urlpatterns = [
    path("dashboard/", intelligence_dashboard),
]