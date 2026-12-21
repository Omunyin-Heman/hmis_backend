from django.urls import path

from . import views


urlpatterns = [
    path(
        "queue/",
        views.pharmacy_queue,
        name="pharmacy-queue",
    ),
    path(
        "stock/",
        views.pharmacy_stock,
        name="pharmacy-stock",
    ),
    path(
        "history/",
        views.dispensing_history,
        name="dispensing-history",
    ),
    path(
        "dispense/",
        views.dispense_drug,
        name="dispense-drug",
    ),
    path(
        "prescriptions/<int:prescription_id>/review/",
        views.review_prescription,
        name="review-prescription",
    ),
    path(
        "drugs/",
        views.pharmacy_drug_catalogue,
        name="pharmacy-drug-catalogue",
    ),
    path(
        "inventory-items/",
        views.pharmacy_mapping_inventory_items,
        name="pharmacy-mapping-inventory-items",
    ),
    path(
        "mappings/",
        views.pharmacy_drug_mappings,
        name="pharmacy-drug-mappings",
    ),
    path(
        "mappings/<int:mapping_id>/deactivate/",
        views.deactivate_drug_mapping,
        name="pharmacy-drug-mapping-deactivate",
    ),
    path(
        "mappings/<int:mapping_id>/approve/",
        views.approve_drug_mapping,
        name="pharmacy-drug-mapping-approve",
    ),
    path(
        "generic-substitution/",
        views.generic_substitution,
        name="generic-substitution",
    ),
]
