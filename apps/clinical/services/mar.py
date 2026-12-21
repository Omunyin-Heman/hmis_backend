from datetime import timedelta

from django.utils import timezone

from apps.clinical.models import MedicationAdministration


def generate_mar_schedule(order):
    """
    Automatically generate Medication Administration Records
    from a medication order.
    """

    if order.order_type != "MED":
        return

    if not order.admission:
        return

    MedicationAdministration.objects.create(
        admission=order.admission,
        order=order,
        scheduled_time=timezone.now(),
        status="PENDING",
    )