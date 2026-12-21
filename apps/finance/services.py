from decimal import Decimal, InvalidOperation
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import DecimalField, ExpressionWrapper, F, Sum

from apps.finance.models import Bill, BillItem, Payment
from apps.insurance.services import generate_claim_from_bill
from apps.supply_chain.models import StockLedger


def settle_claim(claim):
    bill = claim.bill
    insurance_payment = claim.total_approved
    patient_payment = bill.total_amount - insurance_payment

    Payment.objects.create(
        bill=bill,
        amount=insurance_payment,
        method="insurance",
    )

    if patient_payment > 0:
        Payment.objects.create(
            bill=bill,
            amount=patient_payment,
            method="cash",
        )

    claim.status = "paid"
    claim.save(update_fields=["status"])


def _normalize_bill_item(item):
    if not isinstance(item, dict):
        raise ValidationError("Each bill item must be an object.")

    description = str(item.get("description", "")).strip()
    if not description:
        raise ValidationError("Each bill item requires a description.")
    if len(description) > 255:
        raise ValidationError("Item descriptions cannot exceed 255 characters.")

    try:
        raw_quantity = item["qty"]
        if isinstance(raw_quantity, bool):
            raise ValueError
        quantity = int(raw_quantity)
        if str(raw_quantity).strip() != str(quantity):
            raise ValueError
        if quantity <= 0:
            raise ValueError
    except (KeyError, TypeError, ValueError):
        raise ValidationError("Item quantity must be a positive whole number.")

    try:
        price = Decimal(str(item["price"]))
        if not price.is_finite() or price < 0:
            raise ValueError
        price = price.quantize(Decimal("0.01"))
    except (KeyError, InvalidOperation, TypeError, ValueError):
        raise ValidationError("Item price must be a valid non-negative amount.")

    explicit_source = item.get("source")
    if explicit_source:
        source = str(explicit_source).strip().lower()
    else:
        lowered = description.lower()
        if "lab" in lowered or "laboratory" in lowered:
            source = BillItem.Source.LAB
        elif "drug" in lowered or "pharmacy" in lowered:
            source = BillItem.Source.PHARMACY
        elif "consultation" in lowered:
            source = BillItem.Source.CONSULTATION
        else:
            source = BillItem.Source.OTHER

    valid_sources = {choice for choice, _ in BillItem.Source.choices}
    if source not in valid_sources:
        raise ValidationError({"source": "Unsupported bill item source."})

    explicit_department = item.get("department")
    if explicit_department:
        department = str(explicit_department).strip().lower()
    elif source in (BillItem.Source.LAB, BillItem.Source.PHARMACY):
        department = source
    else:
        department = "consultation"

    valid_departments = {"lab", "pharmacy", "consultation"}
    if department not in valid_departments:
        raise ValidationError({"department": "Unsupported bill item department."})

    return {
        "description": description,
        "quantity": quantity,
        "unit_price": price,
        "source": source,
        "department": department,
    }


@transaction.atomic
def create_bill(patient_id, encounter_id, items):
    from apps.clinical.models import Encounter
    from apps.patients.models import Patient

    try:
        patient = Patient.objects.get(pk=patient_id)
    except Patient.DoesNotExist:
        raise ValidationError({"patient_id": "Patient does not exist."})

    encounter = None
    if encounter_id is not None:
        try:
            encounter = Encounter.objects.select_related(
                "patient", "doctor"
            ).get(pk=encounter_id)
        except Encounter.DoesNotExist:
            raise ValidationError({"encounter_id": "Encounter does not exist."})

        if encounter.patient_id != patient.pk:
            raise ValidationError(
                {"encounter_id": "Encounter does not belong to this patient."}
            )

    if encounter is None:
        raise ValidationError({
            "encounter_id": (
                "Direct billing is unavailable until an authorized facility "
                "workflow is implemented."
            )
        })

    if not encounter.doctor_id:
        raise ValidationError({
            "encounter_id": "The encounter must have an assigned doctor."
        })

    facility_id = encounter.doctor.facility_id
    if facility_id is None:
        raise ValidationError({
            "encounter_id": (
                "The assigned doctor must belong to a facility before billing."
            )
        })

    if not isinstance(items, (list, tuple)) or not items:
        raise ValidationError("A bill must contain at least one item.")

    normalized_items = [_normalize_bill_item(item) for item in items]

    bill = Bill.objects.create(
        facility_id=facility_id,
        patient=patient,
        encounter=encounter,
        bill_no=f"BILL-{encounter_id or 'DIRECT'}-{uuid4().hex[:12].upper()}",
    )

    BillItem.objects.bulk_create([
        BillItem(bill=bill, **item)
        for item in normalized_items
    ])

    return bill


@transaction.atomic
def finalize_bill_and_claim(bill, policy):
    bill.status = "finalized"
    bill.save(update_fields=["status"])
    claim = generate_claim_from_bill(bill, policy)
    return {"bill": bill, "claim": claim}


def _line_total_expression():
    return ExpressionWrapper(
        F("quantity") * F("unit_price"),
        output_field=DecimalField(max_digits=14, decimal_places=2),
    )


def get_total_revenue():
    result = BillItem.objects.filter(
        bill__status=Bill.Status.PAID
    ).aggregate(total=Sum(_line_total_expression()))["total"]
    return result or Decimal("0.00")


def get_total_cost():
    result = StockLedger.objects.aggregate(
        total=Sum(
            ExpressionWrapper(
                F("quantity") * F("cost_price"),
                output_field=DecimalField(max_digits=14, decimal_places=2),
            )
        )
    )["total"]
    return result or Decimal("0.00")


def get_profit():
    return get_total_revenue() - get_total_cost()


def revenue_by_department():
    return list(
        BillItem.objects.filter(
            bill__status=Bill.Status.PAID
        ).values("department").annotate(
            total=Sum(_line_total_expression())
        ).order_by("department")
    )


def top_services():
    return list(
        BillItem.objects.filter(
            bill__status=Bill.Status.PAID
        ).values("description").annotate(
            total=Sum(_line_total_expression())
        ).order_by("-total")[:10]
    )
