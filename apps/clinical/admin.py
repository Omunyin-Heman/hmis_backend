from django.contrib import admin
from . import models


def safe_register(model_name):
    if hasattr(models, model_name):
        model = getattr(models, model_name)

        try:
            admin.site.register(model)
        except admin.sites.AlreadyRegistered:
            pass


# =====================================================
# CORE CLINICAL
# =====================================================

safe_register("Encounter")
safe_register("Vital")
safe_register("ClinicalNote")
safe_register("Diagnosis")
safe_register("Treatment")
safe_register("ClinicalOrder")
safe_register("ClinicalEvent")


# =====================================================
# INPATIENT
# =====================================================

safe_register("Admission")
safe_register("Ward")
safe_register("Room")
safe_register("Bed")
safe_register("BedAssignment")
safe_register("WardRound")
safe_register("InpatientOrder")


# =====================================================
# NURSING
# =====================================================

safe_register("NursingAssessment")
safe_register("MedicationAdministration")
safe_register("NursingTask")
safe_register("ShiftHandover")


# =====================================================
# MDT
# =====================================================

safe_register("MDTMeeting")
safe_register("MDTParticipant")


# =====================================================
# NUTRITION CARE PROCESS
# =====================================================

safe_register("NutritionAssessment")
safe_register("NutritionDiagnosis")
safe_register("NutritionIntervention")
safe_register("NutritionMonitoring")


# =====================================================
# DIET SERVICES
# =====================================================

safe_register("DietOrder")
safe_register("KitchenProduction")
safe_register("MealTicket")
safe_register("MealIntake")


# =====================================================
# DISCHARGE PLANNING
# =====================================================

safe_register("DischargePlan")
safe_register("DischargeBarrier")
safe_register("DischargeChecklist")
safe_register("MedicationReconciliation")
safe_register("MedicationChange")


# =====================================================
# OTHER CLINICAL
# =====================================================

safe_register("Procedure")
safe_register("Referral")
safe_register("Immunization")
safe_register("ClinicalAttachment")
safe_register("FollowUp")
safe_register("ICD10")


# =====================================================
# OPTIONAL / IF THEY EXIST
# =====================================================

safe_register("LabResult")
safe_register("Payment")

safe_register("HealthcareServiceCategory")
safe_register("HealthcareService")
safe_register("FacilityHealthcareService")