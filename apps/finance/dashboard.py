from decimal import Decimal

from django.db.models import DecimalField, ExpressionWrapper, F, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone

from apps.finance.models import Bill, BillItem, Payment
from apps.supply_chain.models import StockLedger


MONEY_FIELD = DecimalField(max_digits=14, decimal_places=2)
ZERO = Decimal("0.00")


def _line_total():
    return ExpressionWrapper(
        F("quantity") * F("unit_price"),
        output_field=MONEY_FIELD,
    )


def _paid_items(facility_id):
    """Return paid-bill items for one facility; fail closed without a facility."""
    if facility_id is None:
        return BillItem.objects.none()

    return BillItem.objects.filter(
        bill__status=Bill.Status.PAID,
        bill__facility_id=facility_id,
    )


def get_department_revenue(facility_id=None):
    rows = (
        _paid_items(facility_id)
        .values("department")
        .annotate(total=Sum(_line_total()))
    )
    amounts = {
        row["department"]: row["total"] or ZERO
        for row in rows
    }

    pharmacy = amounts.get("pharmacy", ZERO)
    lab = amounts.get("lab", ZERO)
    consultation = amounts.get("consultation", ZERO)

    return {
        "pharmacy": pharmacy,
        "lab": lab,
        "consultation": consultation,
        "total": pharmacy + lab + consultation,
    }


def get_department_summary(facility_id=None):
    data = get_department_revenue(facility_id)
    total = data["total"]
    denominator = total if total else Decimal("1.00")

    return {
        key: {
            "amount": data[key],
            "percent": float(data[key] / denominator * 100),
        }
        for key in ("pharmacy", "lab", "consultation")
    }


def _empty_dashboard():
    return {
        "total_revenue": ZERO,
        "total_collections": ZERO,
        "total_bills": 0,
        "insurance_paid": ZERO,
        "cash_paid": ZERO,
        "card_paid": ZERO,
        "mobile_paid": ZERO,
        "today_revenue": ZERO,
        "total_cost": ZERO,
        "profit": ZERO,
        "profit_is_estimate": True,
        "daily_revenue": [],
        "departments": get_department_summary(None),
        "revenue_by_department": [],
        "top_services": [],
    }


def get_dashboard_data(facility_id=None):
    """
    Summarize collections and paid-bill reporting for one facility.

    total_revenue/total_collections are recorded payments, not the value
    of bills merely marked paid. Department/service figures remain based
    on items belonging to paid bills. Profit is only an estimate of
    collections less recorded stock issue costs, not full accounting profit.
    """
    if facility_id is None:
        return _empty_dashboard()

    payments = Payment.objects.filter(bill__facility_id=facility_id)
    bills = Bill.objects.filter(
        facility_id=facility_id,
        status=Bill.Status.PAID,
    )
    paid_items = _paid_items(facility_id)

    total_collections = (
        payments.aggregate(total=Sum("amount"))["total"] or ZERO
    )
    cash_paid = (
        payments.filter(method=Payment.Method.CASH)
        .aggregate(total=Sum("amount"))["total"] or ZERO
    )
    card_paid = (
        payments.filter(method=Payment.Method.CARD)
        .aggregate(total=Sum("amount"))["total"] or ZERO
    )
    mobile_paid = (
        payments.filter(method=Payment.Method.MOBILE)
        .aggregate(total=Sum("amount"))["total"] or ZERO
    )
    insurance_paid = (
        payments.filter(method=Payment.Method.INSURANCE)
        .aggregate(total=Sum("amount"))["total"] or ZERO
    )

    today = timezone.localdate()
    today_revenue = (
        payments.filter(paid_at__date=today)
        .aggregate(total=Sum("amount"))["total"] or ZERO
    )

    daily_revenue = list(
        payments.annotate(day=TruncDate("paid_at"))
        .values("day")
        .annotate(total=Sum("amount"))
        .order_by("day")
    )

    issue_ledger = StockLedger.objects.filter(
        facility_id=facility_id,
        transaction_type="issue",
    )
    issue_cost = ExpressionWrapper(
        -F("quantity") * F("cost_price"),
        output_field=MONEY_FIELD,
    )
    total_cost = (
        issue_ledger.aggregate(total=Sum(issue_cost))["total"] or ZERO
    )

    department_data = get_department_revenue(facility_id)
    departments = get_department_summary(facility_id)
    top_services = list(
        paid_items.values("description")
        .annotate(total=Sum(_line_total()))
        .order_by("-total")[:10]
    )

    return {
        "total_revenue": total_collections,
        "total_collections": total_collections,
        "total_bills": bills.count(),
        "insurance_paid": insurance_paid,
        "cash_paid": cash_paid,
        "card_paid": card_paid,
        "mobile_paid": mobile_paid,
        "today_revenue": today_revenue,
        "total_cost": total_cost,
        "profit": total_collections - total_cost,
        "profit_is_estimate": True,
        "daily_revenue": daily_revenue,
        "departments": departments,
        "revenue_by_department": [
            {"department": key, "total": value}
            for key, value in department_data.items()
            if key != "total"
        ],
        "top_services": top_services,
    }
