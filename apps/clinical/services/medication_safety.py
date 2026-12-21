from apps.patients.models import Allergy
from apps.pharmacy.models import DrugInteraction

from apps.clinical.models import Treatment


class MedicationSafetyEngine:

    @staticmethod
    def check(
        patient,
        drug_name,
    ):

        warnings = []

        allergies = Allergy.objects.filter(
            patient=patient
        )

        for allergy in allergies:

            if drug_name.lower() in allergy.allergen.lower():

                warnings.append({

                    "type": "ALLERGY",

                    "severity": "HIGH",

                    "message":
                        f"Patient allergic to {drug_name}",

                })

        previous = Treatment.objects.filter(
            encounter__patient=patient,
            drug=drug_name,
        )

        if previous.exists():

            warnings.append({

                "type": "DUPLICATE",

                "severity": "MEDIUM",

                "message":
                    "Duplicate therapy detected.",

            })

        interactions = DrugInteraction.objects.filter(
            drug_a__iexact=drug_name
        )

        for interaction in interactions:

            warnings.append({

                "type": "INTERACTION",

                "severity": interaction.severity,

                "message":
                    interaction.description,

            })

        return warnings