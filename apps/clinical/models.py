from django.db import models
from django.contrib.postgres.indexes import GinIndex
from django.contrib.postgres.search import SearchVector
from django.conf import settings
from django.core.validators import MinValueValidator

from apps.patients.models import Patient


# ==========================================================
# ENCOUNTER
# ==========================================================

class Encounter(models.Model):

    class PayerCategory(models.TextChoices):
        CASH_PRIVATE = "CASH_PRIVATE", "Cash / Private"
        SHA_STANDARD = "SHA_STANDARD", "SHA Standard"
        SHA_PHC = "SHA_PHC", "SHA PHC"
        SHA_COMPREHENSIVE = "SHA_COMPREHENSIVE", "SHA Comprehensive"
        PRIVATE_INSURANCE = "PRIVATE_INSURANCE", "Private Insurance"
        CORPORATE = "CORPORATE", "Corporate"
        OTHER_INSURANCE = "OTHER_INSURANCE", "Other Insurance"


    STATUS_CHOICES = [
        ("WAITING", "Waiting"),
        ("TRIAGE", "Triage"),
        ("CONSULTATION", "Consultation"),
        ("LAB", "Laboratory"),
        ("RADIOLOGY", "Radiology"),
        ("PHARMACY", "Pharmacy"),
        ("ADMITTED", "Admitted"),
        ("DISCHARGED", "Discharged"),
        ("COMPLETED", "Completed"),
        ("CLOSED", "Closed"),
    ]

    ENCOUNTER_TYPES = [
        ("OPD", "Outpatient"),
        ("IPD", "Inpatient"),
        ("ER", "Emergency"),
        ("ANC", "ANC"),
        ("MCH", "MCH"),
        ("THEATRE", "Theatre"),
        ("ICU", "ICU"),
    ]

    patient = models.ForeignKey(
        Patient,
        related_name="encounters",
        on_delete=models.CASCADE,
    )

    facility = models.ForeignKey(
        "core.Facility",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="clinical_encounters",
    )

    payer_category = models.CharField(
        max_length=32,
        choices=PayerCategory.choices,
        null=True,
        blank=True,
        db_index=True,
    )

    insurance_provider = models.ForeignKey(
        "insurance.InsuranceProvider",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="clinical_encounters",
    )

    insurance_plan = models.ForeignKey(
        "insurance.InsurancePlan",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="clinical_encounters",
    )

    insurance_policy = models.ForeignKey(
        "insurance.InsurancePolicy",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="clinical_encounters",
    )

    visit_number = models.CharField(
        max_length=30,
    )

    encounter_type = models.CharField(
        max_length=20,
        choices=ENCOUNTER_TYPES,
        default="OPD",
    )

    doctor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        related_name="doctor_encounters",
        on_delete=models.SET_NULL,
    )

    visit_date = models.DateTimeField(auto_now_add=True)

    end_time = models.DateTimeField(
        null=True,
        blank=True,
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="WAITING",
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        related_name="created_encounters",
        on_delete=models.SET_NULL,
    )

    created_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.visit_number

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["patient", "visit_number"],
                name="unique_patient_visit_number",
            ),
        ]


# ==========================================================
# VITALS
# ==========================================================

class Vital(models.Model):

    encounter = models.ForeignKey(
        Encounter,
        related_name="vitals",
        on_delete=models.CASCADE,
    )

    temperature = models.DecimalField(
        max_digits=4,
        decimal_places=1,
        null=True,
        blank=True,
    )

    pulse_rate = models.IntegerField(
        null=True,
        blank=True,
    )

    respiratory_rate = models.IntegerField(
        null=True,
        blank=True,
    )

    systolic_bp = models.IntegerField(
        null=True,
        blank=True,
    )

    diastolic_bp = models.IntegerField(
        null=True,
        blank=True,
    )

    spo2 = models.IntegerField(
        null=True,
        blank=True,
    )

    weight = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
    )

    height = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
    )

    bmi = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
    )

    blood_sugar = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
    )

    pain_score = models.IntegerField(
        default=0,
    )

    chief_complaint = models.TextField(
        blank=True,
    )

    allergies = models.TextField(
        blank=True,
    )

    nurse_notes = models.TextField(
        blank=True,
    )

    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )

    recorded_at = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):

        if self.weight and self.height:

            h = float(self.height) / 100

            self.bmi = round(
                float(self.weight) / (h * h),
                2,
            )

        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.encounter.visit_number} Vitals"

# =====================================================
# DIAGNOSIS
# =====================================================

class Diagnosis(models.Model):

    class CodingSystem(models.TextChoices):
        ICD10 = "ICD10", "ICD-10"
        ICD11_MMS = "ICD11_MMS", "ICD-11 MMS"

    encounter = models.ForeignKey(
        Encounter,
        on_delete=models.CASCADE,
        related_name="diagnoses",
    )

    code = models.CharField(max_length=20)
    name = models.CharField(max_length=255)

    coding_system = models.CharField(
        max_length=20,
        choices=CodingSystem.choices,
        default=CodingSystem.ICD10,
        db_index=True,
    )
    coding_uri = models.URLField(max_length=500, blank=True)
    coding_release = models.CharField(max_length=20, blank=True)

    description = models.TextField(blank=True)

    is_primary = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.code} - {self.name}"


# =====================================================
# TREATMENT
# =====================================================

class Treatment(models.Model):
    encounter = models.ForeignKey(
        Encounter,
        on_delete=models.CASCADE,
        related_name="treatments",
    )

    drug = models.CharField(
        max_length=255,
        blank=True,
    )

    dosage = models.CharField(
        max_length=100,
        blank=True,
    )

    frequency = models.CharField(
        max_length=100,
        blank=True,
    )

    duration = models.CharField(
        max_length=100,
        blank=True,
    )

    instructions = models.TextField(blank=True)

    prescribed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    prescribed_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.drug or "Treatment"


class ClinicalOrder(models.Model):

    ORDER_TYPES = [
        ("LAB", "Laboratory"),
        ("RAD", "Radiology"),
        ("MED", "Medication"),
        ("PROC", "Procedure"),
        ("REF", "Referral"),
        ("OTHER", "Other"),
    ]

    PRIORITY_CHOICES = [
        ("ROUTINE", "Routine"),
        ("URGENT", "Urgent"),
        ("STAT", "STAT"),
    ]

    STATUS_CHOICES = [
        ("PENDING", "Pending"),
        ("IN_PROGRESS", "In Progress"),
        ("COMPLETED", "Completed"),
        ("CANCELLED", "Cancelled"),
    ]

    encounter = models.ForeignKey(
        Encounter,
        related_name="orders",
        on_delete=models.CASCADE,
    )

    admission = models.ForeignKey(
        "Admission",
        related_name="clinical_orders",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
    )

    order_type = models.CharField(
        max_length=20,
        choices=ORDER_TYPES,
    )

    item_name = models.CharField(
        max_length=255,
    )

    description = models.TextField(
        blank=True,
    )

    priority = models.CharField(
        max_length=20,
        choices=PRIORITY_CHOICES,
        default="ROUTINE",
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="PENDING",
    )

    ordered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    completed_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    def __str__(self):
        return self.item_name


# =====================================================
# MEDICATION ADMINISTRATION RECORD (MAR)
# =====================================================

class MedicationAdministration(models.Model):

    STATUS_CHOICES = [
        ("DUE", "Due"),
        ("GIVEN", "Given"),
        ("MISSED", "Missed"),
        ("HELD", "Held"),
        ("REFUSED", "Refused"),
    ]

    order = models.ForeignKey(
        ClinicalOrder,
        related_name="administrations",
        on_delete=models.CASCADE,
    )

    admission = models.ForeignKey(
        "Admission",
        related_name="medication_administrations",
        on_delete=models.CASCADE,
    )

    scheduled_time = models.DateTimeField()

    administered_time = models.DateTimeField(
        null=True,
        blank=True,
    )

    dose = models.CharField(
        max_length=100,
    )

    route = models.CharField(
        max_length=100,
        blank=True,
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="DUE",
    )

    administered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )

    remarks = models.TextField(
        blank=True,
    )

    class Meta:
        ordering = ["scheduled_time"]

    def __str__(self):
        return f"{self.order.item_name} ({self.status})"

# ==========================================
# CLINICAL NOTE
# ==========================================

class ClinicalNote(models.Model):
    encounter = models.ForeignKey(
        Encounter,
        on_delete=models.CASCADE,
        related_name="clinical_notes",
    )

    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    note = models.TextField()

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    updated_at = models.DateTimeField(
        auto_now=True
    )

    def __str__(self):
        return f"Clinical Note #{self.id}"


class LabResult(models.Model):

    order = models.OneToOneField(
        ClinicalOrder,
        related_name="lab_result",
        on_delete=models.CASCADE,
    )

    result_data = models.TextField()

    entered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    verified = models.BooleanField(
        default=False,
    )

    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        related_name="verified_lab_results",
        on_delete=models.SET_NULL,
    )

    verified_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    def __str__(self):
        return f"Result for {self.order.item_name}"


# =====================================================
# WARD
# =====================================================

class Ward(models.Model):

    WARD_TYPES = [
        ("MEDICAL", "Medical"),
        ("SURGICAL", "Surgical"),
        ("PEDIATRIC", "Pediatric"),
        ("MATERNITY", "Maternity"),
        ("ICU", "ICU"),
        ("HDU", "HDU"),
        ("NICU", "NICU"),
        ("ER", "Emergency"),
        ("ISOLATION", "Isolation"),
    ]

    facility = models.ForeignKey(
        "core.Facility",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="wards",
    )

    name = models.CharField(max_length=100)

    ward_type = models.CharField(
        max_length=30,
        choices=WARD_TYPES,
    )

    capacity = models.PositiveIntegerField(default=0)

    floor = models.CharField(
        max_length=30,
        blank=True,
    )

    description = models.TextField(blank=True)

    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["facility", "name"],
                name="clinical_ward_facility_name_uniq",
            ),
        ]

    def __str__(self):
        return self.name


class Room(models.Model):
    ward = models.ForeignKey(
        Ward,
        related_name="rooms",
        on_delete=models.CASCADE,
    )

    room_number = models.CharField(max_length=30)

    room_type = models.CharField(
        max_length=50,
        default="General",
    )

    capacity = models.PositiveIntegerField(default=1)

    is_active = models.BooleanField(default=True)

    class Meta:
        unique_together = ("ward", "room_number")

    def __str__(self):
        return f"{self.ward.name} - Room {self.room_number}"
        
# =====================================================
# ADMISSION
# =====================================================

class Admission(models.Model):

    STATUS_CHOICES = [
        ("REQUESTED", "Requested"),
        ("APPROVED", "Approved"),
        ("ALLOCATED", "Bed allocated"),
        ("PLACED", "Patient placed"),
        ("REJECTED", "Rejected"),
        ("CANCELLED", "Cancelled"),
        ("ADMITTED", "Admitted (legacy)"),
        ("DISCHARGED", "Discharged"),
    ]

    ADMISSION_TYPES = [
        ("EMERGENCY", "Emergency"),
        ("ELECTIVE", "Elective"),
        ("TRANSFER", "Transfer"),
        ("OBSERVATION", "Observation"),
    ]

    encounter = models.OneToOneField(
        Encounter,
        on_delete=models.CASCADE,
        related_name="admission",
    )

    requested_at = models.DateTimeField(
        auto_now_add=True,
        null=True,
        blank=True,
    )

    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="admission_requests",
    )

    admission_type = models.CharField(
        max_length=20,
        choices=ADMISSION_TYPES,
        blank=True,
        default="",
    )

    clinical_indication = models.TextField(blank=True)

    admission_diagnosis = models.ForeignKey(
        "Diagnosis",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="admissions",
    )

    nursing_instructions = models.TextField(blank=True)
    precautions = models.TextField(blank=True)
    notes = models.TextField(blank=True)

    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="admission_requests_reviewed",
    )

    reviewed_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    review_notes = models.TextField(blank=True)

    admission_date = models.DateTimeField(
        null=True,
        blank=True,
    )

    discharge_date = models.DateTimeField(
        null=True,
        blank=True,
    )

    room = models.ForeignKey(
        Room,
        related_name="admissions",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    status = models.CharField(
        max_length=30,
        choices=STATUS_CHOICES,
        default="REQUESTED",
    )

    is_active = models.BooleanField(default=True)

    def __str__(self):
        return f"Admission {self.id}"

class WardRound(models.Model):

    ROUND_TYPES = [
        ("CONSULTANT", "Consultant Round"),
        ("RESIDENT", "Resident Round"),
        ("SPECIALIST", "Specialist Round"),
        ("FOLLOW_UP", "Follow-up Round"),
    ]

    admission = models.ForeignKey(
        "Admission",
        related_name="ward_rounds",
        on_delete=models.CASCADE,
    )

    clinician = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="ward_rounds",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    round_type = models.CharField(
        max_length=30,
        choices=ROUND_TYPES,
        default="CONSULTANT",
    )

    subjective = models.TextField(blank=True)

    objective = models.TextField(blank=True)

    assessment = models.TextField(blank=True)

    plan = models.TextField(blank=True)

    orders = models.TextField(blank=True)

    next_review = models.DateTimeField(
        null=True,
        blank=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Ward Round #{self.id}"

# ======================================
# NUTRITION ASSESSMENT
# ======================================

class NutritionAssessment(models.Model):

    admission = models.ForeignKey(
        Admission,
        related_name="nutrition_assessments",
        on_delete=models.CASCADE,
    )

    dietitian = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.SET_NULL,
    )

    assessment_date = models.DateTimeField(
        auto_now_add=True,
    )

    weight = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        null=True,
        blank=True,
    )

    height = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
    )

    bmi = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
    )

    muac = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
    )

    appetite = models.CharField(
        max_length=100,
        blank=True,
    )

    swallowing = models.CharField(
        max_length=100,
        blank=True,
    )

    gastrointestinal = models.TextField(
        blank=True,
    )

    biochemical = models.TextField(
        blank=True,
    )

    clinical = models.TextField(
        blank=True,
    )

    dietary = models.TextField(
        blank=True,
    )

    environmental = models.TextField(
        blank=True,
    )

    def __str__(self):
        return f"Nutrition Assessment #{self.id}"


# ======================================
# NUTRITION DIAGNOSIS
# ======================================

class NutritionDiagnosis(models.Model):

    assessment = models.ForeignKey(
        NutritionAssessment,
        related_name="diagnoses",
        on_delete=models.CASCADE,
    )

    pes_statement = models.TextField()

    nutrition_problem = models.CharField(
        max_length=255,
    )

    etiology = models.TextField()

    signs_symptoms = models.TextField()

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    def __str__(self):
        return self.nutrition_problem

# ======================================
# NUTRITION INTERVENTION
# ======================================

class NutritionIntervention(models.Model):

    diagnosis = models.ForeignKey(
        NutritionDiagnosis,
        related_name="interventions",
        on_delete=models.CASCADE,
    )

    intervention_type = models.CharField(
        max_length=150,
    )

    diet_order = models.CharField(
        max_length=255,
        blank=True,
    )

    calorie_goal = models.IntegerField(
        null=True,
        blank=True,
    )

    protein_goal = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        null=True,
        blank=True,
    )

    fluid_goal = models.IntegerField(
        null=True,
        blank=True,
    )

    supplements = models.TextField(
        blank=True,
    )

    education = models.TextField(
        blank=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    def __str__(self):
        return self.intervention_type

# ======================================
# DIET ORDER
# ======================================

class DietOrder(models.Model):

    STATUS_CHOICES = [
        ("ACTIVE", "Active"),
        ("ON_HOLD", "On Hold"),
        ("STOPPED", "Stopped"),
        ("COMPLETED", "Completed"),
    ]

    admission = models.ForeignKey(
        Admission,
        related_name="diet_orders",
        on_delete=models.CASCADE,
    )

    intervention = models.ForeignKey(
        NutritionIntervention,
        related_name="diet_orders",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )

    ordered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.SET_NULL,
    )

    diet_name = models.CharField(
        max_length=200,
    )

    texture = models.CharField(
        max_length=100,
        blank=True,
    )

    fluid_consistency = models.CharField(
        max_length=100,
        blank=True,
    )

    calories = models.IntegerField(
        null=True,
        blank=True,
    )

    protein = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        null=True,
        blank=True,
    )

    restrictions = models.TextField(
        blank=True,
    )

    allergies = models.TextField(
        blank=True,
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="ACTIVE",
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    def __str__(self):
        return self.diet_name

# ======================================
# KITCHEN PRODUCTION
# ======================================

class KitchenProduction(models.Model):

    facility = models.ForeignKey(
        "core.Facility",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="kitchen_productions",
    )

    meal_date = models.DateField()

    meal_time = models.CharField(
        max_length=50,
    )

    generated_at = models.DateTimeField(
        auto_now_add=True,
    )

    generated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.SET_NULL,
    )

    def __str__(self):
        return f"{self.meal_date} {self.meal_time}"

# ======================================
# PATIENT MEAL TICKET
# ======================================

class MealTicket(models.Model):

    STATUS_CHOICES = [
        ("PENDING", "Pending"),
        ("PREPARED", "Prepared"),
        ("DELIVERED", "Delivered"),
        ("SERVED", "Served"),
    ]

    production = models.ForeignKey(
        "KitchenProduction",
        related_name="tickets",
        on_delete=models.CASCADE,
    )

    admission = models.ForeignKey(
        "Admission",
        related_name="meal_tickets",
        on_delete=models.CASCADE,
    )

    diet_order = models.ForeignKey(
        "DietOrder",
        related_name="tickets",
        on_delete=models.CASCADE,
    )

    ward = models.ForeignKey(
        "Ward",
        related_name="meal_tickets",
        on_delete=models.CASCADE,
    )

    room = models.ForeignKey(
        "Room",
        related_name="meal_tickets",
        on_delete=models.CASCADE,
    )

    bed = models.ForeignKey(
        "Bed",
        related_name="meal_tickets",
        on_delete=models.CASCADE,
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="PENDING",
    )

    prepared_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    delivered_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    served_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    def __str__(self):
        return (
            f"{self.admission} - "
            f"{self.diet_order.diet_name} "
            f"({self.status})"
        )


# ======================================
# MEAL INTAKE
# ======================================

class MealIntake(models.Model):

    INTAKE_CHOICES = [
        ("0", "0%"),
        ("25", "25%"),
        ("50", "50%"),
        ("75", "75%"),
        ("100", "100%"),
    ]

    ticket = models.ForeignKey(
        MealTicket,
        related_name="intakes",
        on_delete=models.CASCADE,
    )

    nurse = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.SET_NULL,
    )

    intake = models.CharField(
        max_length=10,
        choices=INTAKE_CHOICES,
    )

    remarks = models.TextField(
        blank=True,
    )

    recorded_at = models.DateTimeField(
        auto_now_add=True,
    )

    def __str__(self):
        return self.intake

# ======================================
# NUTRITION MONITORING
# ======================================

class NutritionMonitoring(models.Model):

    intervention = models.ForeignKey(
        NutritionIntervention,
        related_name="monitoring",
        on_delete=models.CASCADE,
    )

    monitoring_date = models.DateTimeField(
        auto_now_add=True,
    )

    weight = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        null=True,
        blank=True,
    )

    intake_percent = models.IntegerField(
        null=True,
        blank=True,
    )

    tolerance = models.TextField(
        blank=True,
    )

    outcome = models.TextField()

    next_review = models.DateField(
        null=True,
        blank=True,
    )

    def __str__(self):
        return f"Nutrition Review #{self.id}"

class DischargePlan(models.Model):

    STATUS_CHOICES = [
        ("PLANNED", "Planned"),
        ("READY", "Ready"),
        ("DISCHARGED", "Discharged"),
        ("CANCELLED", "Cancelled"),
    ]

    DESTINATION_CHOICES = [
        ("HOME", "Home"),
        ("TRANSFER", "Transfer"),
        ("REHAB", "Rehabilitation"),
        ("NURSING_HOME", "Nursing Home"),
        ("HOSPICE", "Hospice"),
        ("OTHER", "Other"),
    ]

    admission = models.OneToOneField(
        "Admission",
        related_name="discharge_plan",
        on_delete=models.CASCADE,
    )

    expected_discharge_date = models.DateField()

    destination = models.CharField(
        max_length=30,
        choices=DESTINATION_CHOICES,
        default="HOME",
    )

    transport_required = models.BooleanField(default=False)

    caregiver_name = models.CharField(
        max_length=255,
        blank=True,
    )

    caregiver_phone = models.CharField(
        max_length=30,
        blank=True,
    )

    home_support_required = models.BooleanField(default=False)

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="PLANNED",
    )

    notes = models.TextField(blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.SET_NULL,
        related_name="created_discharge_plans",
    )

    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="approved_discharge_plans",
    )

    created_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Discharge Plan - {self.admission}"

class DischargeBarrier(models.Model):

    plan = models.ForeignKey(
        "DischargePlan",
        related_name="barriers",
        on_delete=models.CASCADE,
    )

    description = models.TextField()

    resolved = models.BooleanField(default=False)

    resolved_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.description

class DischargeChecklist(models.Model):

    plan = models.ForeignKey(
        "DischargePlan",
        related_name="checklist",
        on_delete=models.CASCADE,
    )

    item = models.CharField(max_length=255)

    completed = models.BooleanField(default=False)

    completed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )

    completed_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    remarks = models.TextField(blank=True)

    def __str__(self):
        return self.item


class MDTMeeting(models.Model):

    STATUS_CHOICES = [
        ("OPEN", "Open"),
        ("COMPLETED", "Completed"),
    ]

    admission = models.ForeignKey(
        "Admission",
        related_name="mdt_meetings",
        on_delete=models.CASCADE,
    )

    chairperson = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="mdt_chairperson",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    agenda = models.TextField()

    discussion = models.TextField(
        blank=True,
    )

    agreed_plan = models.TextField(
        blank=True,
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="OPEN",
    )

    meeting_date = models.DateTimeField(
        auto_now_add=True,
    )

    next_review = models.DateTimeField(
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["-meeting_date"]

    def __str__(self):
        return f"MDT #{self.id}"

class MDTParticipant(models.Model):

    ROLE_CHOICES = [
        ("CONSULTANT", "Consultant"),
        ("RESIDENT", "Resident"),
        ("NURSE", "Nurse"),
        ("NUTRITIONIST", "Nutritionist"),
        ("PHARMACIST", "Pharmacist"),
        ("PHYSIOTHERAPIST", "Physiotherapist"),
        ("SOCIAL_WORKER", "Social Worker"),
        ("LAB", "Laboratory"),
        ("RADIOLOGY", "Radiology"),
        ("ORTHOTRAUMA","orthotrauma"),
        ("PSYCHOLOGIST","psychologist"),
    ]

    meeting = models.ForeignKey(
        MDTMeeting,
        related_name="participants",
        on_delete=models.CASCADE,
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
    )

    role = models.CharField(
        max_length=30,
        choices=ROLE_CHOICES,
    )

    comments = models.TextField(
        blank=True,
    )

    attended = models.BooleanField(
        default=True,
    )

    class Meta:
        unique_together = (
            "meeting",
            "user",
        )

# =====================================================
# BED
# =====================================================

class Bed(models.Model):

    BED_TYPES = [
        ("GENERAL", "General"),
        ("ICU", "ICU"),
        ("HDU", "HDU"),
        ("NICU", "NICU"),
        ("ISOLATION", "Isolation"),
        ("PRIVATE", "Private"),
        ("VIP", "VIP"),
    ]

    BED_STATUS = [
        ("AVAILABLE", "Available"),
        ("OCCUPIED", "Occupied"),
        ("CLEANING", "Cleaning"),
        ("RESERVED", "Reserved"),
        ("MAINTENANCE", "Maintenance"),
        ("OUT_OF_SERVICE", "Out of Service"),
    ]

    room = models.ForeignKey(
        Room,
        related_name="beds",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    bed_number = models.CharField(
        max_length=30,
    )

    bed_type = models.CharField(
        max_length=30,
        choices=BED_TYPES,
        default="GENERAL",
    )

    status = models.CharField(
        max_length=30,
        choices=BED_STATUS,
        default="AVAILABLE",
    )

    is_occupied = models.BooleanField(
        default=False,
    )

    oxygen_available = models.BooleanField(
        default=False,
    )

    ventilator_available = models.BooleanField(
        default=False,
    )

    monitor_available = models.BooleanField(
        default=False,
    )

    notes = models.TextField(
        blank=True,
    )

    class Meta:
        unique_together = ("room", "bed_number")
        ordering = [
            "room",
            "bed_number",
        ]

    def __str__(self):
        return (
            f"{self.room.ward.name} - "
            f"Room {self.room.room_number} - "
            f"Bed {self.bed_number}"
        )

# =====================================================
# BED ASSIGNMENT
# =====================================================

class BedAssignment(models.Model):

    admission = models.ForeignKey(
        "Admission",
        related_name="bed_assignments",
        on_delete=models.CASCADE,
    )

    bed = models.ForeignKey(
        Bed,
        related_name="assignments",
        on_delete=models.CASCADE,
    )

    assigned_at = models.DateTimeField(
        auto_now_add=True,
    )

    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="bed_assignments_created",
    )

    placed_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    placed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="bed_placements_confirmed",
    )

    released_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    is_active = models.BooleanField(
        default=True,
    )

    transfer_reason = models.CharField(
        max_length=255,
        blank=True,
        default="",
    )

    class Meta:
        ordering = ["-assigned_at"]

    def __str__(self):
        return f"{self.admission} -> {self.bed}"

class InpatientOrder(models.Model):

    ORDER_TYPES = [
        ("MEDICATION", "Medication"),
        ("LAB", "Laboratory"),
        ("RADIOLOGY", "Radiology"),
        ("PROCEDURE", "Procedure"),
        ("NURSING", "Nursing"),
        ("DIET", "Diet"),
        ("CONSULT", "Consult"),
    ]

    STATUS = [
        ("PENDING", "Pending"),
        ("IN_PROGRESS", "In Progress"),
        ("COMPLETED", "Completed"),
        ("CANCELLED", "Cancelled"),
    ]

    admission = models.ForeignKey(
        "Admission",
        related_name="orders",
        on_delete=models.CASCADE,
    )

    encounter = models.ForeignKey(
        Encounter,
        on_delete=models.CASCADE,
    )

    order_type = models.CharField(
        max_length=20,
        choices=ORDER_TYPES,
    )

    title = models.CharField(
        max_length=255,
    )

    description = models.TextField(
        blank=True,
    )

    ordered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
    )

    ordered_at = models.DateTimeField(
        auto_now_add=True,
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS,
        default="PENDING",
    )

    completed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="+",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )

    completed_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["-ordered_at"]

    def __str__(self):
        return self.title  

# =====================================================
# CLINICAL EVENTS
# =====================================================

class ClinicalEvent(models.Model):

    encounter = models.ForeignKey(
        Encounter,
        on_delete=models.CASCADE,
        related_name="events",
    )

    event_type = models.CharField(max_length=50)

    title = models.CharField(max_length=255)

    data = models.JSONField(
        default=dict,
        blank=True,
    )

    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.title


# =====================================================
# ICD10
# =====================================================

class ICD10(models.Model):

    code = models.CharField(
        max_length=20,
        unique=True,
    )

    name = models.CharField(max_length=255)

    description = models.TextField(blank=True)

    def __str__(self):
        return f"{self.code} - {self.name}"


class Procedure(models.Model):
    encounter = models.ForeignKey(
        Encounter,
        on_delete=models.CASCADE,
        related_name="procedures"
    )

    name = models.CharField(max_length=255)

    description = models.TextField(blank=True)

    performed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL
    )

    performed_at = models.DateTimeField(auto_now_add=True)

    status = models.CharField(
        max_length=20,
        default="COMPLETED"
    )

    def __str__(self):
        return self.name

class Referral(models.Model):
    encounter = models.ForeignKey(
        Encounter,
        on_delete=models.CASCADE
    )

    referred_from = models.CharField(max_length=100)

    referred_to = models.CharField(max_length=100)

    reason = models.TextField()

    status = models.CharField(
        max_length=20,
        default="PENDING"
    )

    created_at = models.DateTimeField(auto_now_add=True)

class Immunization(models.Model):
    patient = models.ForeignKey(
        Patient,
        on_delete=models.CASCADE
    )

    vaccine = models.CharField(max_length=255)

    dose = models.CharField(max_length=100)

    date_given = models.DateField()

    next_due = models.DateField(
        null=True,
        blank=True
    )

class ClinicalAttachment(models.Model):

    encounter = models.ForeignKey(
        Encounter,
        on_delete=models.CASCADE
    )

    title = models.CharField(max_length=255)

    file = models.FileField(
        upload_to="clinical/"
    )

    uploaded_at = models.DateTimeField(
        auto_now_add=True
    )

class FollowUp(models.Model):

    encounter = models.ForeignKey(
        Encounter,
        on_delete=models.CASCADE
    )

    next_visit = models.DateField()

    instructions = models.TextField()

    status = models.CharField(
        max_length=20,
        default="PENDING"
    )

# =====================================
# NURSING ASSESSMENT
# =====================================

class NursingAssessment(models.Model):
    encounter = models.OneToOneField(
        Encounter,
        on_delete=models.CASCADE,
        related_name="nursing_assessment",
    )

    general_appearance = models.TextField(blank=True)

    consciousness = models.CharField(
        max_length=50,
        blank=True,
    )

    mobility = models.CharField(
        max_length=100,
        blank=True,
    )

    hydration = models.CharField(
        max_length=100,
        blank=True,
    )

    nutrition_status = models.CharField(
        max_length=100,
        blank=True,
    )

    fall_risk = models.BooleanField(default=False)

    pressure_ulcer_risk = models.BooleanField(default=False)

    infection_risk = models.BooleanField(default=False)

    triage_category = models.CharField(
        max_length=20,
        blank=True,
    )

    assessed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    assessed_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Nursing Assessment - {self.encounter.visit_number}"


class MedicationReconciliation(models.Model):

    STATUS_CHOICES = [
        ("PENDING", "Pending"),
        ("COMPLETED", "Completed"),
        ("APPROVED", "Approved"),
    ]

    admission = models.OneToOneField(
        "Admission",
        related_name="medication_reconciliation",
        on_delete=models.CASCADE,
    )

    completed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="completed_medication_reconciliations",
    )

    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="approved_medication_reconciliations",
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="PENDING",
    )

    notes = models.TextField(blank=True)

    completed_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    approved_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Medication Reconciliation - {self.admission}"


class MedicationChange(models.Model):

    ACTION_CHOICES = [
        ("CONTINUE", "Continue"),
        ("STOP", "Stop"),
        ("CHANGE_DOSE", "Change Dose"),
        ("NEW", "New Medication"),
    ]

    reconciliation = models.ForeignKey(
        "MedicationReconciliation",
        related_name="changes",
        on_delete=models.CASCADE,
    )

    medication_name = models.CharField(
        max_length=255,
    )

    home_dose = models.CharField(
        max_length=255,
        blank=True,
    )

    inpatient_dose = models.CharField(
        max_length=255,
        blank=True,
    )

    discharge_dose = models.CharField(
        max_length=255,
        blank=True,
    )

    action = models.CharField(
        max_length=20,
        choices=ACTION_CHOICES,
    )

    reason = models.TextField(blank=True)

    def __str__(self):
        return self.medication_name


from .models_nursing import *


# ==========================================================
# OUTPATIENT / CLINICAL PRESCRIPTIONS
# ==========================================================

class Prescription(models.Model):
    """
    A structured medicine order authored during a clinical encounter.
    Facility and patient are retained for secure facility-scoped workflows.
    The API must derive and validate both against the linked encounter.
    """

    STATUS_CHOICES = [
        ("PENDING_PHARMACY", "Pending Pharmacy"),
        ("PARTIALLY_DISPENSED", "Partially Dispensed"),
        ("DISPENSED", "Dispensed"),
        ("CANCELLED", "Cancelled"),
    ]

    encounter = models.ForeignKey(
        Encounter,
        on_delete=models.PROTECT,
        related_name="prescriptions",
    )

    patient = models.ForeignKey(
        Patient,
        on_delete=models.PROTECT,
        related_name="prescriptions",
    )

    facility = models.ForeignKey(
        "core.Facility",
        on_delete=models.PROTECT,
        related_name="clinical_prescriptions",
    )

    drug = models.CharField(max_length=255)
    strength = models.CharField(max_length=100, blank=True)
    dose = models.CharField(max_length=100)
    unit = models.CharField(max_length=50)
    route = models.CharField(max_length=50)
    frequency = models.CharField(max_length=100)

    duration_days = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1)],
    )

    quantity = models.PositiveIntegerField(
        validators=[MinValueValidator(1)],
    )

    indication = models.CharField(max_length=255, blank=True)
    instructions = models.TextField(blank=True)

    generic_substitution = models.BooleanField(default=False)

    status = models.CharField(
        max_length=30,
        choices=STATUS_CHOICES,
        default="PENDING_PHARMACY",
    )

    prescribed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="clinical_prescriptions",
    )

    prescribed_at = models.DateTimeField(auto_now_add=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-prescribed_at", "-id"]
        indexes = [
            models.Index(
                fields=["facility", "patient", "status"],
                name="clin_rx_fac_pat_status",
            ),
            models.Index(
                fields=["encounter", "status"],
                name="clin_rx_enc_status",
            ),
        ]

    def __str__(self):
        return f"{self.drug} - {self.patient_id} - {self.status}"


# ==========================================================
# WHO ICD-11 MMS CATALOGUE
# Versioned reference catalogue; separate from patient diagnoses.
# ==========================================================

class ICD11CatalogueEntry(models.Model):
    release = models.CharField(max_length=20)
    code = models.CharField(max_length=20)
    title = models.CharField(max_length=255)
    uri = models.URLField(max_length=500)

    class_kind = models.CharField(max_length=20, default="category")
    is_leaf = models.BooleanField(default=False)

    index_terms = models.JSONField(default=list, blank=True)
    search_text = models.TextField(blank=True)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "clinical_icd11_catalogue"
        ordering = ["release", "code"]
        constraints = [
            models.UniqueConstraint(
                fields=["release", "code"],
                name="clin_icd11_release_code_uniq",
            ),
            models.UniqueConstraint(
                fields=["release", "uri"],
                name="clin_icd11_release_uri_uniq",
            ),
        ]
        indexes = [
            models.Index(
                fields=["release", "is_leaf"],
                name="clin_icd11_release_leaf",
            ),
            GinIndex(
                SearchVector("title", "search_text", config="simple"),
                name="clin_icd11_search_gin",
            ),
        ]

    def __str__(self):
        return f"{self.code} - {self.title} ({self.release})"


# ==========================================================
# STANDARDIZED HEALTHCARE SERVICE REFERRAL CATALOGUE
# National reference catalogue with facility-specific
# service availability configured separately.
# ==========================================================

class HealthcareServiceCategory(models.Model):
    code = models.SlugField(max_length=60, unique=True)
    name = models.CharField(max_length=120, unique=True)
    description = models.TextField(blank=True)
    sort_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["sort_order", "name"]
        verbose_name_plural = "Healthcare service categories"

    def __str__(self):
        return self.name


class HealthcareService(models.Model):
    class CareSetting(models.TextChoices):
        OUTPATIENT = "OUTPATIENT", "Outpatient"
        INPATIENT = "INPATIENT", "Inpatient"
        EMERGENCY = "EMERGENCY", "Emergency"
        THEATRE = "THEATRE", "Theatre"
        COMMUNITY = "COMMUNITY", "Community"
        ALL = "ALL", "All care settings"

    category = models.ForeignKey(
        HealthcareServiceCategory,
        on_delete=models.PROTECT,
        related_name="services",
    )
    parent = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="subservices",
    )
    code = models.SlugField(max_length=100, unique=True)
    name = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    care_settings = models.JSONField(default=list, blank=True)
    applicable_facility_levels = models.JSONField(default=list, blank=True)
    is_referral_destination = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["category__sort_order", "sort_order", "name"]
        indexes = [
            models.Index(
                fields=["category", "is_active"],
                name="clin_srv_category_active",
            ),
            models.Index(
                fields=["is_referral_destination", "is_active"],
                name="clin_srv_referral_active",
            ),
        ]

    def __str__(self):
        return self.name


class FacilityHealthcareService(models.Model):
    facility = models.ForeignKey(
        "core.Facility",
        on_delete=models.PROTECT,
        related_name="healthcare_service_configurations",
    )
    service = models.ForeignKey(
        HealthcareService,
        on_delete=models.PROTECT,
        related_name="facility_configurations",
    )
    department = models.ForeignKey(
        "hr.Department",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="healthcare_service_configurations",
    )
    local_display_name = models.CharField(max_length=160, blank=True)
    is_available = models.BooleanField(default=True)
    accepts_referrals = models.BooleanField(default=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["facility_id", "service__name"]
        constraints = [
            models.UniqueConstraint(
                fields=["facility", "service"],
                name="clin_facility_service_uniq",
            ),
        ]
        indexes = [
            models.Index(
                fields=["facility", "is_available"],
                name="clin_fac_srv_available",
            ),
            models.Index(
                fields=["service", "is_available"],
                name="clin_srv_fac_available",
            ),
        ]

    def __str__(self):
        return (
            f"{self.facility} - "
            f"{self.local_display_name or self.service.name}"
        )
