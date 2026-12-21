from datetime import timedelta

from django.utils import timezone

from apps.clinical.models import (
    ClinicalOrder,
    MedicationAdministration,
)


def generate_mar_schedule(
    order: ClinicalOrder,
    hours: int = 24,
    interval: int = 8,
):
    """
    Automatically generate Medication Administration
    records for a medication order.
    """

    if order.order_type != "MED":
        return

    # Prevent duplicate schedules
    if MedicationAdministration.objects.filter(order=order).exists():
        return

    admission = getattr(order, "admission", None)

    if admission is None:
        return

    now = timezone.now()

    total_doses = hours // interval

    for dose_number in range(total_doses):

        MedicationAdministration.objects.create(
            order=order,
            admission=admission,
            scheduled_time=now + timedelta(
                hours=dose_number * interval,
            ),
            dose="1 Dose",
            route="PO",
            status="DUE",
        )