from rest_framework.decorators import api_view
from rest_framework.response import Response
from django.shortcuts import get_object_or_404

from apps.clinical.models import ClinicalOrder
from apps.finance.models import BillingItem
from apps.clinical.models import Encounter


# =========================
# 💰 GENERATE BILL FROM ORDER
# =========================
def calculate_price(item_name):
    # simple demo pricing
    price_list = {
        "Full Blood Count": 500,
        "X-Ray": 1500,
        "Paracetamol": 100,
    }
    return price_list.get(item_name, 200)


@api_view(["POST"])
def generate_bill_item(request, order_id):
    order = get_object_or_404(ClinicalOrder, id=order_id)

    bill = BillingItem.objects.create(
        encounter=order.encounter,
        order=order,
        description=order.item_name,
        amount=calculate_price(order.item_name)
    )

    return Response({
        "message": "Bill created",
        "bill_id": bill.id
    })


# =========================
# 📄 GET ENCOUNTER BILL
# =========================
@api_view(["GET"])
def get_bill(request, encounter_id):
    bills = BillingItem.objects.filter(encounter_id=encounter_id)

    total = sum(b.amount for b in bills)
    paid = sum(b.amount for b in bills if b.is_paid)

    return Response({
        "items": [
            {
                "id": b.id,
                "description": b.description,
                "amount": b.amount,
                "is_paid": b.is_paid
            }
            for b in bills
        ],
        "total": total,
        "paid": paid,
        "balance": total - paid
    })


# =========================
# 💳 PAY BILL
# =========================
@api_view(["POST"])
def pay_bill(request, encounter_id):
    bills = BillingItem.objects.filter(
        encounter_id=encounter_id,
        is_paid=False
    )

    for bill in bills:
        bill.is_paid = True
        bill.save()

    return Response({"message": "Payment successful"})