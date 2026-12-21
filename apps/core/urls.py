from django.urls import path
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenRefreshView

from .views import (
    FacilityViewSet,
    UserViewSet,
    soc_metrics,
    EmailLoginView,
    audit_logs,
    UserAccessGrantView,
    UserAccessGrantBulkView,
    UserAccessGrantDetailView,
    access_catalogue,
)
from .auth.views import login, me

router = DefaultRouter()
router.register("facilities", FacilityViewSet)
router.register("users", UserViewSet, basename="users")

urlpatterns = [
    path("auth/login/", EmailLoginView.as_view(), name="login"),
    path("auth/refresh/", TokenRefreshView.as_view()),
    path("auth/me/", me),
    path("access-catalogue/", access_catalogue, name="access-catalogue"),

    path("soc/metrics/", soc_metrics),
    path("audit-logs/", audit_logs, name="audit-logs"),

    path(
        "users/<int:user_id>/access-grants/bulk/",
        UserAccessGrantBulkView.as_view(),
        name="user-access-grants-bulk",
    ),
    path(
        "users/<int:user_id>/access-grants/",
        UserAccessGrantView.as_view(),
        name="user-access-grants",
    ),
    path(
        "users/<int:user_id>/access-grants/<int:grant_id>/",
        UserAccessGrantDetailView.as_view(),
        name="user-access-grant-detail",
    ),
]

urlpatterns += router.urls