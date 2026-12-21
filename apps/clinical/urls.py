from django.urls import path
from . import views
from . import service_catalogue_views as catalogue_views
from .api import views as api_views
from .api import lab_views
from .views import doctor_dashboard, icu_monitor
from .views import (
    EncounterCreateView,
    EncounterDetailView,
)
from .api.timeline import patient_timeline

from rest_framework.routers import DefaultRouter
from .api.admission_views import AdmissionViewSet
from .api.ward_views import (
    WardViewSet,
    RoomViewSet,
    BedViewSet,
    available_beds,
)
from .api.ward_views import ward_occupancy_dashboard
from .api.admission_timeline import admission_timeline
from .api.inpatient_orders import InpatientOrderViewSet
from .api.order_views import ClinicalOrderViewSet
from .api.mar_views import MedicationAdministrationViewSet
from .api.nursing_views import NursingTaskViewSet
from .api.handover_views import ShiftHandoverViewSet
from .api.round_history import ward_round_history
from .api.ward_round_views import WardRoundViewSet
from .api.ward_list import ward_list
from .api.mdt_views import MDTMeetingViewSet
from .api.nutrition_views import (
    NutritionAssessmentViewSet,
    NutritionDiagnosisViewSet,
    NutritionInterventionViewSet,
    NutritionMonitoringViewSet,
    DietOrderViewSet,
    KitchenProductionViewSet,
    MealTicketViewSet,
    MealIntakeViewSet,
)

from .api.nutrition_dashboard import nutrition_dashboard

from .api.discharge_views import (
    DischargePlanViewSet,
    DischargeBarrierViewSet,
    DischargeChecklistViewSet,
    MedicationReconciliationViewSet,
    MedicationChangeViewSet,
)

router = DefaultRouter()

# ==========================
# Ward Management
# ==========================
router.register(r"wards", WardViewSet, basename="wards")
router.register(r"rooms", RoomViewSet, basename="rooms")
router.register(r"beds", BedViewSet, basename="beds")
router.register(r"admissions", AdmissionViewSet, basename="admissions")

# ==========================
# Orders
# ==========================
router.register(
    r"inpatient-orders",
    InpatientOrderViewSet,
    basename="inpatient-orders",
)

router.register(
    r"clinical-orders",
    ClinicalOrderViewSet,
    basename="clinical-orders",
)

# ==========================
# Medication Administration
# ==========================
router.register(
    r"mar",
    MedicationAdministrationViewSet,
    basename="mar",
)

# ==========================
# Nursing
# ==========================
router.register(
    r"nursing-tasks",
    NursingTaskViewSet,
    basename="nursing-tasks",
)

router.register(
    r"ward-rounds",
    WardRoundViewSet,
    basename="ward-rounds",
)

router.register(
    r"handovers",
    ShiftHandoverViewSet,
    basename="handovers",
)

# ==========================
# MDT
# ==========================
router.register(
    r"mdt",
    MDTMeetingViewSet,
    basename="mdt",
)

# ==========================
# Nutrition
# ==========================
router.register(
    r"nutrition-assessments",
    NutritionAssessmentViewSet,
    basename="nutrition-assessments",
)

router.register(
    r"nutrition-diagnoses",
    NutritionDiagnosisViewSet,
    basename="nutrition-diagnoses",
)

router.register(
    r"nutrition-interventions",
    NutritionInterventionViewSet,
    basename="nutrition-interventions",
)

router.register(
    r"nutrition-monitoring",
    NutritionMonitoringViewSet,
    basename="nutrition-monitoring",
)

# ==========================
# Nutrition Operations
# ==========================

router.register(
    r"diet-orders",
    DietOrderViewSet,
    basename="diet-orders",
)

router.register(
    r"kitchen-production",
    KitchenProductionViewSet,
    basename="kitchen-production",
)

router.register(
    r"meal-tickets",
    MealTicketViewSet,
    basename="meal-tickets",
)

router.register(
    r"meal-intake",
    MealIntakeViewSet,
    basename="meal-intake",
)

# ==========================
# Discharge Planning
# =========================

router.register(
    "discharge-plans",
    DischargePlanViewSet,
    basename="discharge-plans",
)

router.register(
    "discharge-barriers",
    DischargeBarrierViewSet,
    basename="discharge-barriers",
)

router.register(
    "discharge-checklists",
    DischargeChecklistViewSet,
    basename="discharge-checklists",
)

router.register(
    "medication-reconciliation",
    MedicationReconciliationViewSet,
    basename="medication-reconciliation",
)

router.register(
    "medication-changes",
    MedicationChangeViewSet,
    basename="medication-changes",
)

urlpatterns = [
    # =====================================================
    # ENCOUNTERS
    # =====================================================

    path(
        "encounters/",
        EncounterCreateView.as_view(),
    ),

    path(
        "encounters/<int:pk>/",
        EncounterDetailView.as_view(),
    ),
    path(
        "active-doctors/",
        views.active_doctors,
        name="active-doctors",
    ),
    path(
        "encounters/<int:pk>/assign-doctor/",
        views.assign_encounter_doctor,
        name="assign-encounter-doctor",
    ),

    path(
        "encounters/<int:pk>/payer/",
        views.set_encounter_payer,
    ),

    path(
        "encounters/<int:pk>/close/",
        views.close_encounter,
    ),

    # =====================================================
    # VITALS
    # =====================================================
    path("vitals/", views.VitalCreateView.as_view()),
    path("vitals/<int:encounter_id>/", views.get_vitals),
    path(
        "patients/<int:patient_id>/vitals-chart/",
        views.PatientVitalsChartView.as_view(),
    ),

    # =====================================================
    # CLINICAL
    # =====================================================
    path("diagnosis/", views.DiagnosisCreateView.as_view()),
    path("diagnosis/<int:pk>/", views.DiagnosisDetailView.as_view()),
    path("treatments/", views.TreatmentCreateView.as_view()),
    path(
        "prescriptions/",
        views.DoctorPrescriptionListCreateView.as_view(),
        name="prescription-list-create",
    ),
    path(
        "patients/<int:patient_id>/treatments/",
        views.PatientTreatmentListView.as_view(),
    ),
    path(
        "clinical-notes/",
        views.ClinicalNoteListCreateView.as_view(),
    ),
    path(
        "clinical-notes/<int:pk>/",
        views.ClinicalNoteDetailView.as_view(),
    ),

    # =====================================================
    # CONSULTATION
    # =====================================================
    path("consult/start/", api_views.start_consultation),
    path("consult/<int:encounter_id>/end/", views.end_consultation),

    # =====================================================
    # PATIENT DASHBOARD
    # =====================================================
    path(
        "patients/<int:patient_id>/dashboard/",
        views.patient_dashboard,
    ),
    path(
        "patients/<int:patient_id>/timeline/",
        patient_timeline,
    ),

    # =====================================================
    # ADMISSION
    # =====================================================
    path("admit/", views.admit_patient),
    path("transfer-bed/", views.transfer_bed),
    path(
        "admissions/<int:admission_id>/confirm-transfer/",
        views.confirm_bed_transfer,
        name="confirm-bed-transfer",
    ),

    path(
        "admissions/<int:admission_id>/timeline/",
        admission_timeline,
    ),

    path(
        "admissions/<int:admission_id>/bed-history/",
        views.admission_bed_history,
        name="bed-history",
    ),

    path(
        "admissions/<int:admission_id>/round-history/",
        ward_round_history,
    ),

    # =====================================================
    # WARDS
    # =====================================================
    path(
        "beds/available/",
        available_beds,
        name="available-beds",
    ),

    path(
        "ward-list/",
        ward_list,
    ),

    path(
        "dashboard/ward-occupancy/",
        ward_occupancy_dashboard,
        name="ward-occupancy-dashboard",
    ),

    # =====================================================
    # ICU
    # =====================================================
    path("icu/<int:encounter_id>/", views.icu_monitor),
    path(
        "icu-monitor/",
        icu_monitor,
        name="icu-monitor",
    ),

    # =====================================================
    # DOCTOR
    # =====================================================
    path(
        "doctor-dashboard/",
        doctor_dashboard,
        name="doctor-dashboard",
    ),

    # =====================================================
    # ORDERS
    # =====================================================
    path("orders/create/", api_views.create_order),

    # =====================================================
    # LABORATORY
    # =====================================================
    path("lab/queue/", lab_views.lab_queue),

    # =====================================================
    # BILLING
    # =====================================================
    path("bill/", api_views.generate_bill),

    # =====================================================
    # DISCHARGE
    # =====================================================
    path("discharge/", api_views.discharge_patient),

    # =====================================================
    # ICD
    # =====================================================
    path("icd10/", views.icd10_search),
    path("icd11/", views.icd11_search),

    # =====================================================
    # PROCEDURES
    # =====================================================
    path("procedures/", views.ProcedureCreateView.as_view()),
    path("referrals/", views.ReferralCreateView.as_view()),

    # =====================================================
    # HEALTHCARE SERVICE CATALOGUE
    # =====================================================
    path(
        "service-categories/",
        catalogue_views.ServiceCategoryListCreateView.as_view(),
        name="healthcare-service-category-list",
    ),
    path(
        "service-categories/<int:pk>/",
        catalogue_views.ServiceCategoryDetailView.as_view(),
        name="healthcare-service-category-detail",
    ),
    path(
        "healthcare-services/",
        catalogue_views.HealthcareServiceListCreateView.as_view(),
        name="healthcare-service-list",
    ),
    path(
        "healthcare-services/<int:pk>/",
        catalogue_views.HealthcareServiceDetailView.as_view(),
        name="healthcare-service-detail",
    ),
    path(
        "facility-services/",
        catalogue_views.FacilityHealthcareServiceListCreateView.as_view(),
        name="facility-healthcare-service-list",
    ),
    path(
        "facility-services/<int:pk>/",
        catalogue_views.FacilityHealthcareServiceDetailView.as_view(),
        name="facility-healthcare-service-detail",
    ),
    path(
        "referral-destinations/",
        catalogue_views.ReferralDestinationListView.as_view(),
        name="clinical-referral-destinations",
    ),

    # =====================================================
    # NURSING
    # =====================================================
    path(
        "nursing-assessments/",
        views.NursingAssessmentCreateView.as_view(),
    ),
    path(
        "nursing-assessments/encounter/<int:encounter_id>/",
        views.NursingAssessmentEncounterView.as_view(),
    ),

    # =====================================================
    # IMMUNIZATION
    # =====================================================
    path(
        "immunizations/",
        views.ImmunizationCreateView.as_view(),
    ),

    # =====================================================
    # ATTACHMENTS
    # =====================================================
    path(
        "attachments/",
        views.ClinicalAttachmentCreateView.as_view(),
    ),

    # =====================================================
    # FOLLOW-UP
    # =====================================================
    path(
        "followups/",
        views.FollowUpCreateView.as_view(),
    ),

    # =====================================================
    # MEDICATION SAFETY
    # =====================================================
    path(
        "medication-check/",
        views.medication_check,
    ),

    path(
        "pharmacy-stock/",
        views.check_pharmacy_stock,
    ),

    # =====================================================
    # NUTRITION
    # =====================================================
    path(
        "nutrition/dashboard/",
        nutrition_dashboard,
    ),
]

urlpatterns += router.urls
