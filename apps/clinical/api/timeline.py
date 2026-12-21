from django.shortcuts import get_object_or_404

from rest_framework.decorators import api_view
from rest_framework.response import Response

from apps.patients.models import Patient
from apps.clinical.models import (
    Encounter,
    Vital,
    ClinicalNote,
    Diagnosis,
    Treatment,
    Admission,
    ClinicalOrder,
    WardRound,
)


@api_view(["GET"])
def patient_timeline(request, patient_id):

    patient = get_object_or_404(Patient, pk=patient_id)

    encounters = Encounter.objects.filter(
        patient=patient
    )

    timeline = []

    # =====================================================
    # VITALS
    # =====================================================

    for vital in Vital.objects.filter(
        encounter__in=encounters
    ):
        timeline.append({
            "type": "Vitals",
            "title": "Vital Signs Recorded",
            "description": (
                f"BP {vital.systolic_bp}/{vital.diastolic_bp}"
            ),
            "time": vital.recorded_at,
            "data": {
                "temperature": vital.temperature,
                "pulse_rate": vital.pulse_rate,
                "respiratory_rate": vital.respiratory_rate,
                "systolic_bp": vital.systolic_bp,
                "diastolic_bp": vital.diastolic_bp,
                "spo2": vital.spo2,
                "weight": vital.weight,
                "height": vital.height,
                "bmi": vital.bmi,
                "blood_sugar": vital.blood_sugar,
                "pain_score": vital.pain_score,
                "chief_complaint": vital.chief_complaint,
            },
        })

    # =====================================================
    # CLINICAL NOTES
    # =====================================================

    for note in ClinicalNote.objects.filter(
        encounter__in=encounters
    ):
        timeline.append({
            "type": "Notes",
            "title": "Clinical Note",
            "description": note.note,
            "time": note.created_at,
            "data": {
                "author": (
                    str(note.author)
                    if note.author
                    else None
                ),
            },
        })

    # =====================================================
    # DIAGNOSIS
    # =====================================================

    for diagnosis in Diagnosis.objects.filter(
        encounter__in=encounters
    ):
        timeline.append({
            "type": "Diagnosis",
            "title": diagnosis.name,
            "description": diagnosis.code,
            "time": diagnosis.created_at,
            "data": {
                "code": diagnosis.code,
                "name": diagnosis.name,
                "is_primary": diagnosis.is_primary,
                "description": diagnosis.description,
            },
        })

    # =====================================================
    # TREATMENT
    # =====================================================

    for treatment in Treatment.objects.filter(
        encounter__in=encounters
    ):
        timeline.append({
            "type": "Treatment",
            "title": treatment.drug,
            "description": treatment.instructions,
            "time": treatment.prescribed_at,
            "data": {
                "drug": treatment.drug,
                "dosage": treatment.dosage,
                "frequency": treatment.frequency,
                "duration": treatment.duration,
                "instructions": treatment.instructions,
            },
        })

    # =====================================================
    # CLINICAL ORDERS
    # =====================================================

    for order in ClinicalOrder.objects.filter(
        encounter__in=encounters
    ):
        timeline.append({
            "type": "Order",
            "title": order.item_name,
            "description": (
                f"{order.order_type} | "
                f"{order.priority} | "
                f"{order.status}"
            ),
            "time": order.created_at,
            "data": {
                "order_type": order.order_type,
                "priority": order.priority,
                "status": order.status,
                "ordered_by": (
                    str(order.ordered_by)
                    if order.ordered_by
                    else None
                ),
            },
        })

    # =====================================================
    # ADMISSIONS
    # =====================================================

    for admission in Admission.objects.filter(
        encounter__in=encounters
    ):
        timeline.append({
            "type": "Admission",
            "title": "Patient Admitted",
            "description": (
                f"Admission #{admission.id}"
            ),
            "time": admission.admission_date,
            "data": {
                "admission_id": admission.id,
                "status": admission.status,
                "admission_date": admission.admission_date,
                "discharge_date": admission.discharge_date,
            },
        })

    # =====================================================
    # WARD ROUNDS
    # =====================================================

    for ward_round in WardRound.objects.filter(
        admission__encounter__in=encounters
    ):
        timeline.append({
            "type": "Ward Round",
            "title": ward_round.round_type,
            "description": ward_round.assessment,
            "time": ward_round.created_at,
            "data": {
                "clinician": (
                    str(ward_round.clinician)
                    if ward_round.clinician
                    else None
                ),
                "subjective": ward_round.subjective,
                "objective": ward_round.objective,
                "assessment": ward_round.assessment,
                "plan": ward_round.plan,
                "next_review": ward_round.next_review,
            },
        })

    # =====================================================
    # SORT TIMELINE
    # =====================================================

    timeline.sort(
        key=lambda x: x["time"],
        reverse=True,
    )

    return Response(timeline)