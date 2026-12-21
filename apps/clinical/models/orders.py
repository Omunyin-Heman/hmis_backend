from django.db import models
from apps.clinical.models import Encounter


class Order(models.Model):
    ORDER_TYPES = [
        ("LAB", "Laboratory"),
        ("RAD", "Radiology"),
        ("RX", "Pharmacy"),
        ("PROC", "Procedure"),
    ]

    STATUS = [
        ("PENDING", "Pending"),
        ("IN_PROGRESS", "In Progress"),
        ("COMPLETED", "Completed"),
        ("CANCELLED", "Cancelled"),
    ]

    encounter = models.ForeignKey(Encounter, on_delete=models.CASCADE, related_name="orders")

    order_type = models.CharField(max_length=10, choices=ORDER_TYPES)
    name = models.CharField(max_length=255)

    instructions = models.TextField(blank=True)
    status = models.CharField(max_length=15, default="PENDING", choices=STATUS)

    created_at = models.DateTimeField(auto_now_add=True)

# apps/clinical/models/orders.py

class ClinicalOrder(models.Model):
    ORDER_TYPES = [
        ("LAB", "Lab"),
        ("RADIOLOGY", "Radiology"),
        ("PHARMACY", "Pharmacy"),
        ("PROCEDURE", "Procedure"),
    ]

    encounter = models.ForeignKey("Encounter", on_delete=models.CASCADE)
    order_type = models.CharField(max_length=20, choices=ORDER_TYPES)

    item_name = models.CharField(max_length=255)
    status = models.CharField(max_length=20, default="PENDING")

    created_at = models.DateTimeField(auto_now_add=True)