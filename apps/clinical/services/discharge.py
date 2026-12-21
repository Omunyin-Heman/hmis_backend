from apps.clinical.models import (
    DischargePlan,
    DischargeChecklist,
)

DEFAULT_CHECKLIST = [
    "Discharge summary completed",
    "Medications prescribed",
    "Patient counseling completed",
    "Follow-up appointment scheduled",
    "Transport arranged",
    "Patient understands instructions",
    "Family informed",
]


def create_default_discharge_checklist(plan: DischargePlan):
    """
    Automatically creates the standard discharge checklist
    whenever a discharge plan is created.
    """
    for item in DEFAULT_CHECKLIST:
        DischargeChecklist.objects.get_or_create(
            plan=plan,
            item=item,
            defaults={
                "completed": False,
            },
        )

    return plan