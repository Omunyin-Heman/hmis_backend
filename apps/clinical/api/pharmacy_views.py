from rest_framework.decorators import api_view
from rest_framework.response import Response
from django.shortcuts import get_object_or_404

from apps.clinical.models import ClinicalOrder
from apps.pharmacy.models import Dispense


# =========================
# 💊 PHARMACY QUEUE
# =========================
@api_view(["GET"])
def pharmacy_queue(request):
    orders = ClinicalOrder.objects.filter(
        order_type="DRUG",
        status="PENDING"
    )

    return Response([
        {
            "id": o.id,
            "patient": str(o.encounter.patient),
            "drug": o.item_name,
            "created_at": o.created_at
        }
        for o in orders
    ])


# =========================
# 💊 DISPENSE DRUG
# =========================
@api_view(["POST"])
def dispense_drug(request, order_id):
    order = get_object_or_404(ClinicalOrder, id=order_id)

    Dispense.objects.create(
        order=order,
        quantity=request.data.get("quantity"),
        dispensed_by=request.user
    )

    order.status = "COMPLETED"
    order.save()

    return Response({"message": "Drug dispensed"})