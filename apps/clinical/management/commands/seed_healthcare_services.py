from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from apps.clinical.models import (
    HealthcareService,
    HealthcareServiceCategory,
)
from apps.clinical.service_catalogue_serializers import (
    HealthcareServiceCategorySerializer,
    HealthcareServiceSerializer,
)


EXPECTED_DATABASE = "test_hmis_lab_age_20261018"

CATEGORIES = [
    ("COMMUNITY_PUBLIC_HEALTH", "Community and Public Health", "Community-based, preventive and population health services."),
    ("PRIMARY_GENERAL_CARE", "Primary Care and General Outpatient", "General outpatient, preventive and primary medical services."),
    ("EMERGENCY_CRITICAL_CARE", "Emergency, Trauma and Critical Care", "Emergency assessment, stabilization, trauma and critical care."),
    ("INTERNAL_MEDICINE", "Internal Medicine and Medical Specialties", "General medicine and medical specialist services."),
    ("SURGERY_PROCEDURES", "Surgery and Procedural Services", "Surgical consultations, procedures, theatre and perioperative care."),
    ("MATERNAL_NEWBORN_HEALTH", "Maternal, Reproductive and Newborn Health", "Maternal, reproductive, obstetric and newborn services."),
    ("CHILD_ADOLESCENT_HEALTH", "Child and Adolescent Health", "Child health, paediatrics, adolescent and developmental services."),
    ("LABORATORY_PATHOLOGY", "Diagnostic Laboratory and Pathology", "Specimen collection, laboratory diagnostics and pathology."),
    ("RADIOLOGY_IMAGING", "Radiology and Medical Imaging", "Diagnostic imaging, image interpretation and image-guided procedures."),
    ("PHARMACY_MEDICINES", "Pharmacy and Medicines Management", "Dispensing, medication review and clinical pharmacy."),
    ("DENTAL_ORAL_HEALTH", "Dental and Oral Health", "Preventive, restorative and specialist oral healthcare."),
    ("REHABILITATION_ALLIED_HEALTH", "Rehabilitation and Allied Health", "Physiotherapy, occupational therapy and allied health services."),
    ("MENTAL_HEALTH", "Mental Health and Psychosocial Care", "Mental health assessment, treatment and psychosocial support."),
    ("NUTRITION_PALLIATIVE_CARE", "Nutrition, Dietetics and Palliative Care", "Nutrition services, dietetics, palliative and supportive care."),
    ("INPATIENT_NURSING", "Inpatient, Nursing and Ward Services", "Nursing, ward, admission, monitoring and discharge services."),
    ("SPECIALIST_REFERRAL_RESEARCH", "Specialist Referral, Teaching and Research", "Specialist referral, multidisciplinary, teaching and research services."),
]

# category, code, name, care settings, levels, referral eligible, parent code
SERVICES = [
    # 01 Community and public health
    ("COMMUNITY_PUBLIC_HEALTH", "COMMUNITY_HEALTH_PROMOTION", "Community health promotion and education", ["COMMUNITY"], ["L1", "L2", "L3", "L4", "L5", "L6"], True, None),
    ("COMMUNITY_PUBLIC_HEALTH", "HOUSEHOLD_HEALTH_ASSESSMENT", "Household health assessment", ["COMMUNITY"], ["L1", "L2", "L3", "L4", "L5", "L6"], True, None),
    ("COMMUNITY_PUBLIC_HEALTH", "COMMUNITY_HEALTH_SCREENING", "Community health screening", ["COMMUNITY"], ["L1", "L2", "L3", "L4", "L5", "L6"], True, None),
    ("COMMUNITY_PUBLIC_HEALTH", "COMMUNITY_DISEASE_SURVEILLANCE", "Community disease surveillance", ["COMMUNITY"], ["L1", "L2", "L3", "L4", "L5", "L6"], True, None),
    ("COMMUNITY_PUBLIC_HEALTH", "COMMUNITY_IMMUNIZATION", "Community immunization outreach", ["COMMUNITY"], ["L1", "L2", "L3", "L4", "L5", "L6"], True, None),
    ("COMMUNITY_PUBLIC_HEALTH", "SCHOOL_HEALTH", "School health services", ["COMMUNITY"], ["L1", "L2", "L3", "L4", "L5", "L6"], True, None),
    ("COMMUNITY_PUBLIC_HEALTH", "COMMUNITY_NUTRITION", "Community nutrition assessment", ["COMMUNITY"], ["L1", "L2", "L3", "L4", "L5", "L6"], True, None),
    ("COMMUNITY_PUBLIC_HEALTH", "COMMUNITY_REHABILITATION", "Community-based rehabilitation", ["COMMUNITY"], ["L1", "L2", "L3", "L4", "L5", "L6"], True, None),
    ("COMMUNITY_PUBLIC_HEALTH", "ENVIRONMENTAL_HEALTH", "Environmental health and sanitation", ["COMMUNITY"], ["L1", "L2", "L3", "L4", "L5", "L6"], True, None),
    ("COMMUNITY_PUBLIC_HEALTH", "COMMUNITY_REFERRAL", "Community health referral and follow-up", ["COMMUNITY"], ["L1", "L2", "L3", "L4", "L5", "L6"], True, None),

    # 02 Primary and outpatient care
    ("PRIMARY_GENERAL_CARE", "GENERAL_OUTPATIENT", "General outpatient consultation", ["OUTPATIENT"], ["L2", "L3", "L4", "L5", "L6"], True, None),
    ("PRIMARY_GENERAL_CARE", "CLINICAL_OFFICER_CONSULT", "Clinical officer consultation", ["OUTPATIENT"], ["L2", "L3", "L4", "L5", "L6"], True, "GENERAL_OUTPATIENT"),
    ("PRIMARY_GENERAL_CARE", "MEDICAL_OFFICER_CONSULT", "Medical officer consultation", ["OUTPATIENT"], ["L3", "L4", "L5", "L6"], True, "GENERAL_OUTPATIENT"),
    ("PRIMARY_GENERAL_CARE", "NURSE_LED_CONSULT", "Nurse-led consultation", ["OUTPATIENT"], ["L2", "L3", "L4", "L5", "L6"], True, "GENERAL_OUTPATIENT"),
    ("PRIMARY_GENERAL_CARE", "CHRONIC_DISEASE_CLINIC", "Chronic disease follow-up clinic", ["OUTPATIENT"], ["L2", "L3", "L4", "L5", "L6"], True, None),
    ("PRIMARY_GENERAL_CARE", "HYPERTENSION_CLINIC", "Hypertension clinic", ["OUTPATIENT"], ["L2", "L3", "L4", "L5", "L6"], True, "CHRONIC_DISEASE_CLINIC"),
    ("PRIMARY_GENERAL_CARE", "DIABETES_CLINIC", "Diabetes clinic", ["OUTPATIENT"], ["L2", "L3", "L4", "L5", "L6"], True, "CHRONIC_DISEASE_CLINIC"),
    ("PRIMARY_GENERAL_CARE", "ASTHMA_CLINIC", "Asthma and chronic respiratory clinic", ["OUTPATIENT"], ["L2", "L3", "L4", "L5", "L6"], True, "CHRONIC_DISEASE_CLINIC"),
    ("PRIMARY_GENERAL_CARE", "PREVENTIVE_HEALTH_ASSESSMENT", "Preventive health assessment", ["OUTPATIENT"], ["L2", "L3", "L4", "L5", "L6"], True, None),
    ("PRIMARY_GENERAL_CARE", "MEDICATION_REVIEW", "Medication review", ["OUTPATIENT"], ["L2", "L3", "L4", "L5", "L6"], True, None),

    # 03 Emergency and critical care
    ("EMERGENCY_CRITICAL_CARE", "EMERGENCY_TRIAGE", "Emergency triage", ["EMERGENCY"], ["L2", "L3", "L4", "L5", "L6"], True, None),
    ("EMERGENCY_CRITICAL_CARE", "EMERGENCY_ASSESSMENT", "Emergency medical assessment", ["EMERGENCY"], ["L2", "L3", "L4", "L5", "L6"], True, None),
    ("EMERGENCY_CRITICAL_CARE", "BASIC_EMERGENCY_STABILIZATION", "Basic emergency stabilization", ["EMERGENCY"], ["L2", "L3", "L4", "L5", "L6"], True, None),
    ("EMERGENCY_CRITICAL_CARE", "TRAUMA_ASSESSMENT", "Trauma assessment", ["EMERGENCY"], ["L3", "L4", "L5", "L6"], True, None),
    ("EMERGENCY_CRITICAL_CARE", "WOUND_MANAGEMENT", "Wound management", ["OUTPATIENT", "EMERGENCY"], ["L2", "L3", "L4", "L5", "L6"], True, None),
    ("EMERGENCY_CRITICAL_CARE", "EMERGENCY_RESUSCITATION", "Emergency resuscitation", ["EMERGENCY"], ["L3", "L4", "L5", "L6"], True, None),
    ("EMERGENCY_CRITICAL_CARE", "AMBULANCE_RESPONSE", "Ambulance and emergency response", ["EMERGENCY", "COMMUNITY"], ["L2", "L3", "L4", "L5", "L6"], True, None),
    ("EMERGENCY_CRITICAL_CARE", "HIGH_DEPENDENCY_CARE", "High-dependency care", ["INPATIENT", "EMERGENCY"], ["L4", "L5", "L6"], True, None),
    ("EMERGENCY_CRITICAL_CARE", "INTENSIVE_CARE", "Intensive care", ["INPATIENT", "EMERGENCY"], ["L5", "L6"], True, None),

    # 04 Internal medicine
    ("INTERNAL_MEDICINE", "GENERAL_INTERNAL_MEDICINE", "General internal medicine", ["OUTPATIENT", "INPATIENT"], ["L4", "L5", "L6"], True, None),
    ("INTERNAL_MEDICINE", "CARDIOLOGY", "Cardiology", ["OUTPATIENT", "INPATIENT"], ["L4", "L5", "L6"], True, None),
    ("INTERNAL_MEDICINE", "RESPIRATORY_MEDICINE", "Respiratory medicine", ["OUTPATIENT", "INPATIENT"], ["L4", "L5", "L6"], True, None),
    ("INTERNAL_MEDICINE", "GASTROENTEROLOGY", "Gastroenterology", ["OUTPATIENT", "INPATIENT"], ["L5", "L6"], True, None),
    ("INTERNAL_MEDICINE", "NEPHROLOGY", "Nephrology", ["OUTPATIENT", "INPATIENT"], ["L5", "L6"], True, None),
    ("INTERNAL_MEDICINE", "NEUROLOGY", "Neurology", ["OUTPATIENT", "INPATIENT"], ["L5", "L6"], True, None),
    ("INTERNAL_MEDICINE", "ENDOCRINOLOGY", "Endocrinology", ["OUTPATIENT", "INPATIENT"], ["L5", "L6"], True, None),
    ("INTERNAL_MEDICINE", "INFECTIOUS_DISEASES", "Infectious diseases", ["OUTPATIENT", "INPATIENT"], ["L4", "L5", "L6"], True, None),
    ("INTERNAL_MEDICINE", "DERMATOLOGY", "Dermatology", ["OUTPATIENT"], ["L4", "L5", "L6"], True, None),
    ("INTERNAL_MEDICINE", "HAEMATOLOGY", "Haematology", ["OUTPATIENT", "INPATIENT"], ["L5", "L6"], True, None),
    ("INTERNAL_MEDICINE", "ONCOLOGY", "Oncology", ["OUTPATIENT", "INPATIENT"], ["L5", "L6"], True, None),
    ("INTERNAL_MEDICINE", "RHEUMATOLOGY", "Rheumatology", ["OUTPATIENT", "INPATIENT"], ["L5", "L6"], True, None),

    # 05 Surgery and procedures
    ("SURGERY_PROCEDURES", "GENERAL_SURGERY", "General surgery", ["OUTPATIENT", "INPATIENT", "THEATRE"], ["L4", "L5", "L6"], True, None),
    ("SURGERY_PROCEDURES", "ORTHOPAEDIC_SURGERY", "Orthopaedic surgery", ["OUTPATIENT", "INPATIENT", "THEATRE"], ["L4", "L5", "L6"], True, None),
    ("SURGERY_PROCEDURES", "UROLOGY", "Urology", ["OUTPATIENT", "INPATIENT", "THEATRE"], ["L4", "L5", "L6"], True, None),
    ("SURGERY_PROCEDURES", "NEUROSURGERY", "Neurosurgery", ["OUTPATIENT", "INPATIENT", "THEATRE"], ["L5", "L6"], True, None),
    ("SURGERY_PROCEDURES", "ENT_SURGERY", "Ear, nose and throat surgery", ["OUTPATIENT", "INPATIENT", "THEATRE"], ["L4", "L5", "L6"], True, None),
    ("SURGERY_PROCEDURES", "OPHTHALMIC_SURGERY", "Ophthalmic surgery", ["OUTPATIENT", "INPATIENT", "THEATRE"], ["L4", "L5", "L6"], True, None),
    ("SURGERY_PROCEDURES", "PLASTIC_SURGERY", "Plastic and reconstructive surgery", ["OUTPATIENT", "INPATIENT", "THEATRE"], ["L5", "L6"], True, None),
    ("SURGERY_PROCEDURES", "MINOR_SURGICAL_PROCEDURES", "Minor surgical procedures", ["OUTPATIENT", "EMERGENCY"], ["L2", "L3", "L4", "L5", "L6"], True, None),
    ("SURGERY_PROCEDURES", "PREOPERATIVE_ASSESSMENT", "Preoperative assessment", ["OUTPATIENT", "INPATIENT"], ["L4", "L5", "L6"], True, None),
    ("SURGERY_PROCEDURES", "THEATRE_SERVICES", "Operating theatre services", ["THEATRE"], ["L4", "L5", "L6"], True, None),
    ("SURGERY_PROCEDURES", "ANAESTHESIA_SERVICES", "Anaesthesia services", ["THEATRE", "INPATIENT"], ["L4", "L5", "L6"], True, None),
    ("SURGERY_PROCEDURES", "POSTOPERATIVE_REVIEW", "Postoperative review", ["OUTPATIENT", "INPATIENT"], ["L4", "L5", "L6"], True, None),

    # 06 Maternal, reproductive and newborn
    ("MATERNAL_NEWBORN_HEALTH", "ANTENATAL_CARE", "Antenatal care", ["OUTPATIENT"], ["L2", "L3", "L4", "L5", "L6"], True, None),
    ("MATERNAL_NEWBORN_HEALTH", "HIGH_RISK_ANTENATAL", "High-risk antenatal assessment", ["OUTPATIENT", "INPATIENT"], ["L3", "L4", "L5", "L6"], True, "ANTENATAL_CARE"),
    ("MATERNAL_NEWBORN_HEALTH", "NORMAL_DELIVERY", "Normal labour and delivery", ["INPATIENT", "EMERGENCY"], ["L3", "L4", "L5", "L6"], True, None),
    ("MATERNAL_NEWBORN_HEALTH", "EMERGENCY_OBSTETRIC_CARE", "Emergency obstetric care", ["EMERGENCY", "INPATIENT", "THEATRE"], ["L3", "L4", "L5", "L6"], True, None),
    ("MATERNAL_NEWBORN_HEALTH", "CAESAREAN_SECTION", "Caesarean section", ["THEATRE", "INPATIENT", "EMERGENCY"], ["L4", "L5", "L6"], True, None),
    ("MATERNAL_NEWBORN_HEALTH", "POSTNATAL_CARE", "Postnatal care", ["OUTPATIENT", "INPATIENT"], ["L2", "L3", "L4", "L5", "L6"], True, None),
    ("MATERNAL_NEWBORN_HEALTH", "FAMILY_PLANNING", "Family planning", ["OUTPATIENT", "COMMUNITY"], ["L1", "L2", "L3", "L4", "L5", "L6"], True, None),
    ("MATERNAL_NEWBORN_HEALTH", "GYNAECOLOGY", "Gynaecology consultation", ["OUTPATIENT", "INPATIENT"], ["L3", "L4", "L5", "L6"], True, None),
    ("MATERNAL_NEWBORN_HEALTH", "CERVICAL_CANCER_SCREENING", "Cervical cancer screening", ["OUTPATIENT"], ["L2", "L3", "L4", "L5", "L6"], True, None),
    ("MATERNAL_NEWBORN_HEALTH", "NEWBORN_ASSESSMENT", "Newborn assessment", ["OUTPATIENT", "INPATIENT"], ["L2", "L3", "L4", "L5", "L6"], True, None),
    ("MATERNAL_NEWBORN_HEALTH", "NEONATAL_CARE", "Neonatal inpatient care", ["INPATIENT", "EMERGENCY"], ["L3", "L4", "L5", "L6"], True, None),
    ("MATERNAL_NEWBORN_HEALTH", "KANGAROO_MOTHER_CARE", "Kangaroo mother care", ["INPATIENT", "OUTPATIENT"], ["L3", "L4", "L5", "L6"], True, None),

    # 07 Child and adolescent
    ("CHILD_ADOLESCENT_HEALTH", "WELL_CHILD_ASSESSMENT", "Well-child assessment", ["OUTPATIENT"], ["L1", "L2", "L3", "L4", "L5", "L6"], True, None),
    ("CHILD_ADOLESCENT_HEALTH", "GROWTH_MONITORING", "Growth monitoring", ["OUTPATIENT", "COMMUNITY"], ["L1", "L2", "L3", "L4", "L5", "L6"], True, None),
    ("CHILD_ADOLESCENT_HEALTH", "CHILDHOOD_IMMUNIZATION", "Childhood immunization", ["OUTPATIENT", "COMMUNITY"], ["L1", "L2", "L3", "L4", "L5", "L6"], True, None),
    ("CHILD_ADOLESCENT_HEALTH", "PAEDIATRIC_OUTPATIENT", "Paediatric outpatient consultation", ["OUTPATIENT"], ["L2", "L3", "L4", "L5", "L6"], True, None),
    ("CHILD_ADOLESCENT_HEALTH", "PAEDIATRIC_INPATIENT", "Paediatric inpatient care", ["INPATIENT"], ["L3", "L4", "L5", "L6"], True, None),
    ("CHILD_ADOLESCENT_HEALTH", "PAEDIATRIC_EMERGENCY", "Paediatric emergency care", ["EMERGENCY"], ["L3", "L4", "L5", "L6"], True, None),
    ("CHILD_ADOLESCENT_HEALTH", "ADOLESCENT_HEALTH", "Adolescent health consultation", ["OUTPATIENT", "COMMUNITY"], ["L2", "L3", "L4", "L5", "L6"], True, None),
    ("CHILD_ADOLESCENT_HEALTH", "DEVELOPMENTAL_ASSESSMENT", "Child developmental assessment", ["OUTPATIENT"], ["L3", "L4", "L5", "L6"], True, None),
    ("CHILD_ADOLESCENT_HEALTH", "PAEDIATRIC_SPECIALIST", "Paediatric specialist consultation", ["OUTPATIENT", "INPATIENT"], ["L4", "L5", "L6"], True, None),

    # 08 Laboratory and pathology
    ("LABORATORY_PATHOLOGY", "SPECIMEN_COLLECTION", "Specimen collection", ["OUTPATIENT", "INPATIENT"], ["L2", "L3", "L4", "L5", "L6"], True, None),
    ("LABORATORY_PATHOLOGY", "POINT_OF_CARE_TESTING", "Point-of-care testing", ["OUTPATIENT", "EMERGENCY"], ["L2", "L3", "L4", "L5", "L6"], True, None),
    ("LABORATORY_PATHOLOGY", "LAB_HAEMATOLOGY", "Haematology", ["OUTPATIENT", "INPATIENT", "EMERGENCY"], ["L3", "L4", "L5", "L6"], True, None),
    ("LABORATORY_PATHOLOGY", "CLINICAL_CHEMISTRY", "Clinical chemistry", ["OUTPATIENT", "INPATIENT", "EMERGENCY"], ["L3", "L4", "L5", "L6"], True, None),
    ("LABORATORY_PATHOLOGY", "MICROBIOLOGY", "Microbiology", ["OUTPATIENT", "INPATIENT"], ["L3", "L4", "L5", "L6"], True, None),
    ("LABORATORY_PATHOLOGY", "PARASITOLOGY", "Parasitology", ["OUTPATIENT", "INPATIENT"], ["L2", "L3", "L4", "L5", "L6"], True, None),
    ("LABORATORY_PATHOLOGY", "SEROLOGY_IMMUNOLOGY", "Serology and immunology", ["OUTPATIENT", "INPATIENT"], ["L3", "L4", "L5", "L6"], True, None),
    ("LABORATORY_PATHOLOGY", "MOLECULAR_DIAGNOSTICS", "Molecular diagnostics", ["OUTPATIENT", "INPATIENT"], ["L4", "L5", "L6"], True, None),
    ("LABORATORY_PATHOLOGY", "HISTOPATHOLOGY", "Histopathology", ["OUTPATIENT", "INPATIENT"], ["L4", "L5", "L6"], True, None),
    ("LABORATORY_PATHOLOGY", "BLOOD_TRANSFUSION_TESTING", "Blood grouping and crossmatching", ["INPATIENT", "EMERGENCY"], ["L3", "L4", "L5", "L6"], True, None),

    # 09 Imaging
    ("RADIOLOGY_IMAGING", "GENERAL_XRAY", "General X-ray", ["OUTPATIENT", "INPATIENT", "EMERGENCY"], ["L3", "L4", "L5", "L6"], True, None),
    ("RADIOLOGY_IMAGING", "PORTABLE_XRAY", "Portable X-ray", ["INPATIENT", "EMERGENCY"], ["L4", "L5", "L6"], True, None),
    ("RADIOLOGY_IMAGING", "ULTRASOUND", "Ultrasound", ["OUTPATIENT", "INPATIENT", "EMERGENCY"], ["L3", "L4", "L5", "L6"], True, None),
    ("RADIOLOGY_IMAGING", "OBSTETRIC_ULTRASOUND", "Obstetric ultrasound", ["OUTPATIENT", "INPATIENT"], ["L3", "L4", "L5", "L6"], True, "ULTRASOUND"),
    ("RADIOLOGY_IMAGING", "CT_IMAGING", "Computed tomography", ["OUTPATIENT", "INPATIENT", "EMERGENCY"], ["L4", "L5", "L6"], True, None),
    ("RADIOLOGY_IMAGING", "MRI_IMAGING", "Magnetic resonance imaging", ["OUTPATIENT", "INPATIENT"], ["L5", "L6"], True, None),
    ("RADIOLOGY_IMAGING", "MAMMOGRAPHY", "Mammography", ["OUTPATIENT"], ["L4", "L5", "L6"], True, None),
    ("RADIOLOGY_IMAGING", "RADIOLOGY_REPORTING", "Radiology reporting", ["OUTPATIENT", "INPATIENT", "EMERGENCY"], ["L3", "L4", "L5", "L6"], True, None),

    # 10 Pharmacy
    ("PHARMACY_MEDICINES", "OUTPATIENT_DISPENSING", "Outpatient dispensing", ["OUTPATIENT"], ["L2", "L3", "L4", "L5", "L6"], True, None),
    ("PHARMACY_MEDICINES", "INPATIENT_DISPENSING", "Inpatient dispensing", ["INPATIENT"], ["L3", "L4", "L5", "L6"], True, None),
    ("PHARMACY_MEDICINES", "MEDICATION_RECONCILIATION", "Medication reconciliation", ["OUTPATIENT", "INPATIENT"], ["L3", "L4", "L5", "L6"], True, None),
    ("PHARMACY_MEDICINES", "CLINICAL_PHARMACY", "Clinical pharmacy review", ["OUTPATIENT", "INPATIENT"], ["L4", "L5", "L6"], True, None),
    ("PHARMACY_MEDICINES", "MEDICATION_COUNSELLING", "Medication counselling", ["OUTPATIENT", "INPATIENT"], ["L2", "L3", "L4", "L5", "L6"], True, None),
    ("PHARMACY_MEDICINES", "PHARMACOVIGILANCE", "Pharmacovigilance", ["OUTPATIENT", "INPATIENT"], ["L3", "L4", "L5", "L6"], True, None),
    ("PHARMACY_MEDICINES", "ANTIMICROBIAL_STEWARDSHIP", "Antimicrobial stewardship", ["INPATIENT", "OUTPATIENT"], ["L4", "L5", "L6"], True, None),

    # 11 Dental
    ("DENTAL_ORAL_HEALTH", "DENTAL_CONSULTATION", "Dental consultation", ["OUTPATIENT"], ["L2", "L3", "L4", "L5", "L6"], True, None),
    ("DENTAL_ORAL_HEALTH", "ORAL_HEALTH_SCREENING", "Oral health screening", ["OUTPATIENT", "COMMUNITY"], ["L1", "L2", "L3", "L4", "L5", "L6"], True, None),
    ("DENTAL_ORAL_HEALTH", "DENTAL_SCALING", "Dental cleaning and scaling", ["OUTPATIENT"], ["L2", "L3", "L4", "L5", "L6"], True, None),
    ("DENTAL_ORAL_HEALTH", "DENTAL_FILLINGS", "Dental fillings", ["OUTPATIENT"], ["L2", "L3", "L4", "L5", "L6"], True, None),
    ("DENTAL_ORAL_HEALTH", "TOOTH_EXTRACTION", "Tooth extraction", ["OUTPATIENT", "EMERGENCY"], ["L2", "L3", "L4", "L5", "L6"], True, None),
    ("DENTAL_ORAL_HEALTH", "PAEDIATRIC_DENTISTRY", "Paediatric dentistry", ["OUTPATIENT"], ["L3", "L4", "L5", "L6"], True, None),
    ("DENTAL_ORAL_HEALTH", "ORTHODONTICS", "Orthodontics", ["OUTPATIENT"], ["L4", "L5", "L6"], True, None),
    ("DENTAL_ORAL_HEALTH", "ORAL_MAXILLOFACIAL_SURGERY", "Oral and maxillofacial surgery", ["OUTPATIENT", "INPATIENT", "THEATRE"], ["L5", "L6"], True, None),

    # 12 Rehabilitation
    ("REHABILITATION_ALLIED_HEALTH", "PHYSIOTHERAPY", "Physiotherapy", ["OUTPATIENT", "INPATIENT"], ["L2", "L3", "L4", "L5", "L6"], True, None),
    ("REHABILITATION_ALLIED_HEALTH", "OCCUPATIONAL_THERAPY", "Occupational therapy", ["OUTPATIENT", "INPATIENT"], ["L3", "L4", "L5", "L6"], True, None),
    ("REHABILITATION_ALLIED_HEALTH", "SPEECH_LANGUAGE_THERAPY", "Speech and language therapy", ["OUTPATIENT", "INPATIENT"], ["L3", "L4", "L5", "L6"], True, None),
    ("REHABILITATION_ALLIED_HEALTH", "AUDIOLOGY", "Audiology", ["OUTPATIENT"], ["L3", "L4", "L5", "L6"], True, None),
    ("REHABILITATION_ALLIED_HEALTH", "PROSTHETICS_ORTHOTICS", "Prosthetics and orthotics", ["OUTPATIENT"], ["L4", "L5", "L6"], True, None),
    ("REHABILITATION_ALLIED_HEALTH", "NEUROLOGICAL_REHABILITATION", "Neurological rehabilitation", ["OUTPATIENT", "INPATIENT"], ["L4", "L5", "L6"], True, None),
    ("REHABILITATION_ALLIED_HEALTH", "CARDIAC_REHABILITATION", "Cardiac rehabilitation", ["OUTPATIENT"], ["L4", "L5", "L6"], True, None),

    # 13 Mental health
    ("MENTAL_HEALTH", "MENTAL_HEALTH_SCREENING", "Mental health screening", ["OUTPATIENT", "COMMUNITY"], ["L1", "L2", "L3", "L4", "L5", "L6"], True, None),
    ("MENTAL_HEALTH", "PSYCHOLOGICAL_ASSESSMENT", "Psychological assessment", ["OUTPATIENT"], ["L3", "L4", "L5", "L6"], True, None),
    ("MENTAL_HEALTH", "COUNSELLING", "Counselling", ["OUTPATIENT", "COMMUNITY"], ["L1", "L2", "L3", "L4", "L5", "L6"], True, None),
    ("MENTAL_HEALTH", "PSYCHIATRY", "Psychiatry consultation", ["OUTPATIENT", "INPATIENT"], ["L4", "L5", "L6"], True, None),
    ("MENTAL_HEALTH", "CHILD_ADOLESCENT_PSYCHIATRY", "Child and adolescent psychiatry", ["OUTPATIENT", "INPATIENT"], ["L5", "L6"], True, None),
    ("MENTAL_HEALTH", "ADDICTION_ASSESSMENT", "Addiction assessment", ["OUTPATIENT", "INPATIENT"], ["L3", "L4", "L5", "L6"], True, None),
    ("MENTAL_HEALTH", "CRISIS_MENTAL_HEALTH", "Crisis mental health assessment", ["EMERGENCY", "OUTPATIENT"], ["L3", "L4", "L5", "L6"], True, None),
    ("MENTAL_HEALTH", "PSYCHOSOCIAL_SUPPORT", "Psychosocial support", ["OUTPATIENT", "COMMUNITY"], ["L1", "L2", "L3", "L4", "L5", "L6"], True, None),

    # 14 Nutrition and palliative care
    ("NUTRITION_PALLIATIVE_CARE", "NUTRITION_SCREENING", "Nutrition screening", ["OUTPATIENT", "INPATIENT", "COMMUNITY"], ["L1", "L2", "L3", "L4", "L5", "L6"], True, None),
    ("NUTRITION_PALLIATIVE_CARE", "DIETETIC_ASSESSMENT", "Dietetic assessment", ["OUTPATIENT", "INPATIENT"], ["L3", "L4", "L5", "L6"], True, None),
    ("NUTRITION_PALLIATIVE_CARE", "THERAPEUTIC_NUTRITION", "Therapeutic nutrition", ["OUTPATIENT", "INPATIENT"], ["L3", "L4", "L5", "L6"], True, None),
    ("NUTRITION_PALLIATIVE_CARE", "SEVERE_ACUTE_MALNUTRITION", "Severe acute malnutrition management", ["OUTPATIENT", "INPATIENT"], ["L2", "L3", "L4", "L5", "L6"], True, None),
    ("NUTRITION_PALLIATIVE_CARE", "PALLIATIVE_CARE", "Palliative care assessment", ["OUTPATIENT", "INPATIENT", "COMMUNITY"], ["L2", "L3", "L4", "L5", "L6"], True, None),
    ("NUTRITION_PALLIATIVE_CARE", "PAIN_SYMPTOM_MANAGEMENT", "Pain and symptom management", ["OUTPATIENT", "INPATIENT"], ["L3", "L4", "L5", "L6"], True, None),
    ("NUTRITION_PALLIATIVE_CARE", "HOME_BASED_PALLIATIVE", "Home-based palliative care", ["COMMUNITY"], ["L2", "L3", "L4", "L5", "L6"], True, None),

    # 15 Inpatient and nursing
    ("INPATIENT_NURSING", "GENERAL_INPATIENT_ADMISSION", "General inpatient admission", ["INPATIENT"], ["L4", "L5", "L6"], True, None),
    ("INPATIENT_NURSING", "MEDICAL_WARD_CARE", "Medical ward care", ["INPATIENT"], ["L4", "L5", "L6"], True, None),
    ("INPATIENT_NURSING", "SURGICAL_WARD_CARE", "Surgical ward care", ["INPATIENT"], ["L4", "L5", "L6"], True, None),
    ("INPATIENT_NURSING", "MATERNITY_WARD_CARE", "Maternity ward care", ["INPATIENT"], ["L3", "L4", "L5", "L6"], True, None),
    ("INPATIENT_NURSING", "PAEDIATRIC_WARD_CARE", "Paediatric ward care", ["INPATIENT"], ["L3", "L4", "L5", "L6"], True, None),
    ("INPATIENT_NURSING", "NURSING_ASSESSMENT", "Nursing assessment", ["OUTPATIENT", "INPATIENT", "EMERGENCY"], ["L2", "L3", "L4", "L5", "L6"], True, None),
    ("INPATIENT_NURSING", "INPATIENT_MONITORING", "Inpatient monitoring", ["INPATIENT"], ["L3", "L4", "L5", "L6"], True, None),
    ("INPATIENT_NURSING", "DISCHARGE_PLANNING", "Discharge planning", ["INPATIENT"], ["L3", "L4", "L5", "L6"], True, None),

    # 16 Specialist referral, teaching and research
    ("SPECIALIST_REFERRAL_RESEARCH", "SPECIALIST_REFERRAL_ASSESSMENT", "Specialist referral assessment", ["OUTPATIENT"], ["L2", "L3", "L4", "L5", "L6"], True, None),
    ("SPECIALIST_REFERRAL_RESEARCH", "MULTIDISCIPLINARY_CASE_CONFERENCE", "Multidisciplinary case conference", ["OUTPATIENT", "INPATIENT"], ["L4", "L5", "L6"], True, None),
    ("SPECIALIST_REFERRAL_RESEARCH", "COMPLEX_CASE_REVIEW", "Complex case review", ["OUTPATIENT", "INPATIENT"], ["L4", "L5", "L6"], True, None),
    ("SPECIALIST_REFERRAL_RESEARCH", "TELEMEDICINE_SPECIALIST", "Telemedicine specialist consultation", ["OUTPATIENT"], ["L2", "L3", "L4", "L5", "L6"], True, None),
    ("SPECIALIST_REFERRAL_RESEARCH", "SPECIALIST_COUNTER_REFERRAL", "Specialist counter-referral", ["OUTPATIENT", "INPATIENT"], ["L2", "L3", "L4", "L5", "L6"], True, None),
    ("SPECIALIST_REFERRAL_RESEARCH", "CLINICAL_TEACHING", "Clinical teaching and supervision", ["OUTPATIENT", "INPATIENT"], ["L4", "L5", "L6"], False, None),
    ("SPECIALIST_REFERRAL_RESEARCH", "CLINICAL_RESEARCH", "Clinical research services", ["OUTPATIENT", "INPATIENT"], ["L5", "L6"], False, None),
]


class Command(BaseCommand):
    help = (
        "Validate or seed the central healthcare service catalogue. "
        "Default is dry-run; --apply writes to the isolated test database."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--apply",
            action="store_true",
            help="Apply validated categories and services to the test database.",
        )

    def handle(self, *args, **options):
        database = connection.settings_dict.get("NAME")
        if database != EXPECTED_DATABASE:
            raise CommandError(
                f"Refusing to run. Expected database {EXPECTED_DATABASE!r}; "
                f"connected database is {database!r}."
            )

        self.validate_seed()

        if not options["apply"]:
            self.stdout.write(self.style.SUCCESS("DRY RUN PASSED"))
            self.stdout.write(f"Database: {database}")
            self.stdout.write(f"Categories in seed: {len(CATEGORIES)}")
            self.stdout.write(f"Services in seed: {len(SERVICES)}")
            self.stdout.write("No database records were written.")
            self.stdout.write("Run with --apply only after reviewing the catalogue.")
            return

        created_categories = skipped_categories = 0
        created_services = skipped_services = 0
        skipped_inactive_category_services = 0

        with transaction.atomic():
            category_objects = {}

            for index, (code, name, description) in enumerate(CATEGORIES, start=1):
                instance = HealthcareServiceCategory.objects.filter(
                    code=code
                ).first()

                if instance is not None:
                    category_objects[code] = instance
                    skipped_categories += 1
                    continue

                payload = {
                    "code": code,
                    "name": name,
                    "description": description,
                    "sort_order": index * 10,
                    "is_active": True,
                }

                serializer = HealthcareServiceCategorySerializer(data=payload)
                serializer.is_valid(raise_exception=True)
                category_objects[code] = serializer.save()
                created_categories += 1

            service_objects = {}
            pending = list(SERVICES)

            while pending:
                progressed = False
                remaining = []

                for row in pending:
                    category_code, code, name, settings, levels, referral, parent_code = row

                    instance = HealthcareService.objects.filter(
                        code=code
                    ).first()

                    if instance is not None:
                        service_objects[code] = instance
                        skipped_services += 1
                        progressed = True
                        continue

                    category = category_objects[category_code]

                    if not category.is_active:
                        skipped_inactive_category_services += 1
                        progressed = True
                        continue

                    parent = None
                    if parent_code:
                        parent = service_objects.get(parent_code)

                        if parent is None:
                            parent = HealthcareService.objects.filter(
                                code=parent_code
                            ).first()

                        if parent is None:
                            remaining.append(row)
                            continue

                        service_objects[parent_code] = parent

                    payload = {
                        "category": category.pk,
                        "parent": parent.pk if parent else None,
                        "code": code,
                        "name": name,
                        "description": (
                            f"{name}. Configure actual service availability "
                            "and operational capability at facility level."
                        ),
                        "care_settings": settings,
                        "applicable_facility_levels": levels,
                        "is_referral_destination": referral,
                        "sort_order": (len(service_objects) + 1) * 10,
                        "is_active": True,
                    }

                    serializer = HealthcareServiceSerializer(data=payload)
                    serializer.is_valid(raise_exception=True)
                    service_objects[code] = serializer.save()
                    created_services += 1
                    progressed = True

                if remaining and not progressed:
                    missing = [row[1] for row in remaining]
                    raise CommandError(
                        "Unable to resolve parent service codes: "
                        + ", ".join(missing)
                    )

                pending = remaining

        self.stdout.write(self.style.SUCCESS("CATALOGUE SEED APPLIED"))
        self.stdout.write(f"Database: {database}")
        self.stdout.write(
            f"Categories created: {created_categories}; existing preserved: {skipped_categories}"
        )
        self.stdout.write(
            f"Services created: {created_services}; existing preserved: {skipped_services}"
        )
        self.stdout.write(f"New services skipped due to inactive categories: {skipped_inactive_category_services}")
        self.stdout.write("Existing catalogue records were preserved; no records were deleted.")
        self.stdout.write("No facility configurations, Finance records, tariffs or clinical encounters were changed.")

    def validate_seed(self):
        category_codes = [row[0] for row in CATEGORIES]
        service_codes = [row[1] for row in SERVICES]

        if len(category_codes) != len(set(category_codes)):
            raise CommandError("Duplicate category codes in seed.")

        if len(service_codes) != len(set(service_codes)):
            raise CommandError("Duplicate service codes in seed.")

        category_set = set(category_codes)
        service_set = set(service_codes)

        for category_code, code, name, settings, levels, referral, parent in SERVICES:
            if category_code not in category_set:
                raise CommandError(f"Unknown category for service {code}.")
            if not code or not name:
                raise CommandError("Every service must have a code and name.")
            if not settings or not set(settings).issubset(
                {"OUTPATIENT", "INPATIENT", "EMERGENCY", "THEATRE", "COMMUNITY", "ALL"}
            ):
                raise CommandError(f"Invalid care settings for {code}.")
            if "ALL" in settings and len(settings) != 1:
                raise CommandError(f"ALL cannot be combined with other settings: {code}.")
            if not set(levels).issubset({f"L{i}" for i in range(1, 7)}):
                raise CommandError(f"Invalid facility levels for {code}.")
            if parent and parent not in service_set:
                raise CommandError(f"Unknown parent {parent} for {code}.")

        self.stdout.write(
            self.style.SUCCESS(
                f"Seed structure valid: {len(CATEGORIES)} categories, "
                f"{len(SERVICES)} services."
            )
        )


