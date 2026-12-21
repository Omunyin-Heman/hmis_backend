from django.urls import path
from .views import DashboardReportView
from .views import dashboard
from .views import dashboard_stats

urlpatterns = [
    path("dashboard/", DashboardReportView.as_view()),
    path("dashboard/", dashboard, name="reporting-dashboard"),
    path("dashboard/", dashboard_stats),
]