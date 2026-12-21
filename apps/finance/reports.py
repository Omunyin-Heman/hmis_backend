from django.db.models import Sum
from .models import Bill


def get_revenue_summary():
    total = Bill.objects.filter(status="paid").aggregate(
        total_revenue=Sum("total_amount")
    )

    insurance = Bill.objects.filter(
        status="paid"
    ).filter().aggregate(Sum("total_amount"))

    return {
        "total_revenue": total["total_revenue"] or 0,
    }

def calculate_margin(bill):
    from apps.supply_chain.models import StockLedger

    cost = StockLedger.objects.filter().aggregate(
        total_cost=Sum("cost_price")
    )["total_cost"] or 0

    revenue = bill.total_amount

    return revenue - cost