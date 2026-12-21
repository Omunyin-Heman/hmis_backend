from django.db.models import Sum, Avg
from .models import Claim


def get_insurance_analytics(facility_id=None):
    """
    Return insurance metrics for one facility.
    A missing facility ID must never expose cross-facility totals.
    """
    claims = (
        Claim.objects.filter(facility_id=facility_id)
        if facility_id is not None
        else Claim.objects.none()
    )

    total_claims = claims.count()
    approved_claims = claims.filter(status="approved").count()
    rejected_claims = claims.filter(status="rejected").count()
    paid_claims = claims.filter(status="paid").count()

    total_claimed = claims.aggregate(
        total=Sum("total_claimed")
    )["total"] or 0

    total_approved = claims.aggregate(
        total=Sum("total_approved")
    )["total"] or 0

    total_paid = claims.filter(status="paid").aggregate(
        total=Sum("total_approved")
    )["total"] or 0

    # Preserve existing response semantics for compatibility.
    rejected_amount = total_claimed - total_approved

    approval_rate = (
        approved_claims / total_claims * 100 if total_claims else 0
    )
    rejection_rate = (
        rejected_claims / total_claims * 100 if total_claims else 0
    )
    avg_claim = claims.aggregate(
        avg=Avg("total_claimed")
    )["avg"] or 0

    return {
        "total_claims": total_claims,
        "approved_claims": approved_claims,
        "rejected_claims": rejected_claims,
        "paid_claims": paid_claims,
        "total_claimed": total_claimed,
        "total_approved": total_approved,
        "total_paid": total_paid,
        "rejected_amount": rejected_amount,
        "approval_rate": approval_rate,
        "rejection_rate": rejection_rate,
        "average_claim": avg_claim,
    }
