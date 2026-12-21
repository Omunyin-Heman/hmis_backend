from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from django.http import JsonResponse
from rest_framework_simplejwt.views import (
    TokenObtainPairView,
    TokenRefreshView,
)

def home(request):
    return JsonResponse({
        "status": "HMIS backend running",
        "message": "API server is active"
    })

def dashboard(request):
    return JsonResponse({"message": "HMIS dashboard active"})

urlpatterns = [
    path("", home),

    path("admin/", admin.site.urls),

    path("api/v1/core/", include("apps.core.urls")),
    path("api/v1/patients/", include("apps.patients.urls")),
    path("api/v1/clinical/", include("apps.clinical.urls")),
    path("api/v1/pharmacy/", include("apps.pharmacy.urls")),
    path("api/v1/fhir/", include("apps.fhir.urls")),
    path("api/v1/laboratory/", include("apps.laboratory.urls")),
    path("api/v1/finance/", include("apps.finance.urls")),
    path("api/v1/insurance/", include("apps.insurance.urls")),
    path("api/v1/analytics/", include("apps.analytics.urls")),
    path("api/v1/hr/", include("apps.hr.urls")),
    path("api/v1/reporting/", include("apps.reporting.urls")),
    path("api/v1/supply-chain/", include("apps.supply_chain.urls")),
    path("api/v1/radiology/",include("apps.radiology.urls"),),
    path("api/v1/ai/", include("apps.ai.urls")),
    path("api/v1/dashboard/",include("apps.dashboard.urls"),),
    path("api/v1/appointments/",include("apps.appointments.urls"),),
    path(
    "api/v1/auth/token/",
    TokenObtainPairView.as_view(),
    name="token_obtain_pair",
    ),
    path(
        "api/v1/auth/token/refresh/",
        TokenRefreshView.as_view(),
        name="token_refresh",
    ),
]

if settings.DEBUG:
    urlpatterns += static(
        settings.MEDIA_URL,
        document_root=settings.MEDIA_ROOT,
    )


    
