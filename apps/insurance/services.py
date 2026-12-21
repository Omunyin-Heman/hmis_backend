from apps.insurance.models import Claim, ClaimItem
from django.db import transaction
from django.db.models import F, ExpressionWrapper, DurationField, Avg, Sum
from datetime import timedelta
from django.utils import timezone


@transaction.atomic
def generate_claim_from_bill(bill, policy):
    """
    Generate a claim only for the billed patient and facility when the
    policy is active and covers the date of service.
    """
    from django.core.exceptions import ValidationError

    if bill.patient_id != policy.patient_id:
        raise ValidationError(
            {"policy": "The insurance policy does not belong to the billed patient."}
        )

    if (
        bill.facility_id is None
        or policy.facility_id is None
        or bill.facility_id != policy.facility_id
    ):
        raise ValidationError(
            {"facility": "The bill and insurance policy must belong to the same facility."}
        )

    provider_facility_id = policy.provider.facility_id
    if (
        provider_facility_id is not None
        and provider_facility_id != policy.facility_id
    ):
        raise ValidationError(
            {"policy": "The insurance provider belongs to a different facility."}
        )

    if policy.status != policy.Status.ACTIVE:
        raise ValidationError(
            {"policy": "Only active insurance policies may be used to generate claims."}
        )

    # Use the encounter's service date when available. For bills without
    # an encounter, use the bill creation date as the documented fallback.
    if bill.encounter_id:
        if bill.encounter.patient_id != bill.patient_id:
            raise ValidationError(
                {"encounter": "The encounter does not belong to the billed patient."}
            )
        service_date = timezone.localdate(bill.encounter.visit_date)
    else:
        service_date = timezone.localdate(bill.created_at)

    if service_date < policy.start_date or service_date > policy.end_date:
        raise ValidationError(
            {"policy": "The policy was not active on the date of service."}
        )

    claim = Claim.objects.create(
        facility_id=bill.facility_id,
        bill_id=bill.id,
        policy=policy,
        claim_no=f"CLM-{bill.bill_no}",
        total_claimed=bill.total_amount
    )

    for item in bill.items.all():
        ClaimItem.objects.create(
            claim=claim,
            description=item.description,
            original_amount=item.total_price,
            approved_amount=0
        )

    return claim


def auto_review_claim(claim):
    policy = claim.policy
    total = 0

    for item in claim.items.all():
        if "drug" in item.description.lower():
            item.approved_amount = (
                item.original_amount * (policy.coverage_percent / 100)
            )
        elif "lab" in item.description.lower():
            item.approved_amount = item.original_amount * 0.7
        else:
            item.approved_amount = item.original_amount * 0.5

        item.save()
        total += item.approved_amount

    claim.total_approved = total
    claim.status = "approved"
    claim.save()

    return claim


def approve_claim(claim, user):
    claim.status = "approved"
    claim.approved_by_id = user.id if hasattr(claim, "approved_by_id") else None
    claim.save()
    return claim


def reject_claim(claim, reason):
    claim.status = "rejected"
    claim.rejection_reason = reason
    claim.save()
    return claim


def _facility_claims(facility_id):
    """
    Never fall back to global claim data when facility is unspecified.
    """
    if facility_id is None:
        return Claim.objects.none()
    return Claim.objects.filter(facility_id=facility_id)


def get_avg_settlement_time(facility_id=None):
    return _facility_claims(facility_id).filter(
        paid_at__isnull=False
    ).annotate(
        duration=ExpressionWrapper(
            F("paid_at") - F("submitted_at"),
            output_field=DurationField()
        )
    ).aggregate(avg=Avg("duration"))["avg"]


def get_overdue_claims(days=30, facility_id=None):
    """
    Claims awaiting review beyond the specified SLA, within one facility.
    """
    threshold_date = timezone.now() - timedelta(days=days)

    return _facility_claims(facility_id).filter(
        submitted_at__lte=threshold_date,
        status__in=["submitted", "under_review"]
    )


def insurer_performance(facility_id=None):
    """
    Average settlement time per insurer within one facility.
    """
    return _facility_claims(facility_id).filter(
        paid_at__isnull=False
    ).values(
        "policy__provider__name"
    ).annotate(
        avg_time=Avg(
            ExpressionWrapper(
                F("paid_at") - F("submitted_at"),
                output_field=DurationField()
            )
        )
    )


def expected_payout(facility_id=None):
    """
    Approved claim amounts awaiting payment within one facility.
    """
    return _facility_claims(facility_id).filter(
        status="approved"
    ).aggregate(
        total=Sum("total_approved")
    )["total"] or 0
