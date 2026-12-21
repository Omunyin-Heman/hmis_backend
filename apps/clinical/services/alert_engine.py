from apps.clinical.models import ClinicalEvent


def trigger_alert(encounter, patient, title, message, severity="HIGH"):
    """
    Temporary alert implementation.

    Alerts are stored as ClinicalEvent until a dedicated
    PatientAlert model is added back.
    """

    event = ClinicalEvent.objects.create(
        encounter=encounter,
        event_type="ALERT",
        title=title,
        description=message,
        data={
            "severity": severity,
            "patient_id": getattr(patient, "id", None),
        },
    )

    return event