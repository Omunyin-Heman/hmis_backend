from django.urls import path

from .views import (
    AIModelList,
    ChatAPIView,
    ClinicalDecisionAPIView,
    PatientDecisionAPIView,
    RecommendationAPIView,
    SummarizeAPIView,
    DifferentialDiagnosisAPIView,
)

urlpatterns = [
    path(
        "models/",
        AIModelList.as_view(),
    ),
    path(
        "chat/",
        ChatAPIView.as_view(),
    ),
    path(
        "summarize/",
        SummarizeAPIView.as_view(),
    ),
    path(
        "recommend/",
        RecommendationAPIView.as_view(),
    ),
    path(
        "clinical-decision/",
        ClinicalDecisionAPIView.as_view(),
    ),
    path(
    "patient/<int:patient_id>/decision/",
    PatientDecisionAPIView.as_view(),
    ),
    path(
        "copilot/differential/<int:patient_id>/",
        DifferentialDiagnosisAPIView.as_view(),
    ),
]