from .models import DrugInteraction
from apps.clinical.models import Treatment

def check_drug_interactions(patient, new_drug):
    # Get active treatments for patient
    active_treatments = Treatment.objects.filter(
        patient=patient,
        status="active"
    )

    interactions = []

    for treatment in active_treatments:
        existing_drug = treatment.drug

        interaction = DrugInteraction.objects.filter(
            drug_a=new_drug,
            drug_b=existing_drug
        ).first() or DrugInteraction.objects.filter(
            drug_a=existing_drug,
            drug_b=new_drug
        ).first()

        if interaction:
            interactions.append({
                "drug": existing_drug.name,
                "severity": interaction.severity,
                "description": interaction.description
            })

    return interactions