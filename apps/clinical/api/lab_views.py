from rest_framework.decorators import api_view
from rest_framework.response import Response
from django.shortcuts import get_object_or_404

from apps.clinical.models import ClinicalOrder
from apps.clinical.models import LabResult


# =========================
# ðŸ§ª GET LAB QUEUE
# =========================
@api_view(["GET"])
def lab_queue(request):
    if request.user.role not in ["lab", "admin"]:
        return Response(
            {"detail": "You do not have permission to access the laboratory queue."},
            status=403,
        )

    facility_id = request.user.facility_id
    if not facility_id:
        return Response(
            {"detail": "Your user account has no assigned facility."},
            status=403,
        )

    orders = (
        ClinicalOrder.objects.filter(
            order_type="LAB",
            status="PENDING",
            encounter__doctor__facility_id=facility_id,
        )
        .select_related("encounter__patient")
        .order_by("-created_at")
    )

    return Response([
        {
            "id": o.id,
            "patient": str(o.encounter.patient),
            "test": o.item_name,
            "priority": o.priority,
            "created_at": o.created_at,
        }
        for o in orders
    ])
# =========================
# ðŸ”¬ START PROCESSING
# =========================
@api_view(["POST"])
def start_lab_test(request, order_id):
    order = get_object_or_404(ClinicalOrder, id=order_id)

    order.status = "IN_PROGRESS"
    order.save()

    return Response({"message": "Lab test started"})


# =========================
# ðŸ§¾ ENTER RESULT
# =========================
@api_view(["POST"])
def enter_lab_result(request, order_id):
    order = get_object_or_404(ClinicalOrder, id=order_id)

    result = LabResult.objects.create(
        order=order,
        result_data=request.data.get("results"),
        entered_by=request.user
    )

    order.status = "COMPLETED"
    order.save()

    return Response({
        "message": "Result saved",
        "result_id": result.id
    })
