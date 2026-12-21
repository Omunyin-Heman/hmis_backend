from django.db.models import Avg
from apps.finance.models import Bill
from django.db.models import Count
from apps.clinical.models import Encounter
from django.db.models import Sum
from apps.supply_chain.models import StockLedger
from apps.insurance.models import Claim




def detect_abnormal_bills():
    """
    Flag bills that are unusually high
    """

    avg_bill = Bill.objects.aggregate(avg=Avg("total_amount"))["avg"] or 0

    # threshold: 2x average
    threshold = avg_bill * 2

    return Bill.objects.filter(total_amount__gt=threshold)


def doctor_workload():
    """
    Number of encounters per doctor
    """

    return Encounter.objects.values("doctor").annotate(
        total=Count("id")
    ).order_by("-total")

def detect_overactive_doctors():
    workload = doctor_workload()

    # Example rule: > 50 patients/day (simplified)
    return [doc for doc in workload if doc["total"] > 50]


def detect_stock_anomalies():
    """
    Detect unusual stock usage
    """

    usage = StockLedger.objects.values("item").annotate(
        total_used=Sum("quantity")
    )

    # Example: excessive negative usage
    return [u for u in usage if u["total_used"] and u["total_used"] < -1000]


def detect_suspicious_claims():
    """
    Claims with unusually high amounts
    """

    avg_claim = Claim.objects.aggregate(avg=Avg("total_claimed"))["avg"] or 0
    threshold = avg_claim * 2

    return Claim.objects.filter(total_claimed__gt=threshold)