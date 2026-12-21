from typing import List, Dict


class MedicationSafetyEngine:
    """
    Medication Safety Engine

    Performs basic medication safety checks before
    consulting the AI provider.

    Future integrations:
        • DrugBank
        • RxNorm
        • WHO Essential Medicines
        • Kenya Essential Medicines List
        • OpenFDA
    """

    # -----------------------------------------
    # Example interaction database
    # -----------------------------------------

    INTERACTIONS = {
        frozenset(["warfarin", "aspirin"]): {
            "severity": "Major",
            "message": "Increased risk of bleeding."
        },

        frozenset(["warfarin", "ibuprofen"]): {
            "severity": "Major",
            "message": "High risk of gastrointestinal bleeding."
        },

        frozenset(["lisinopril", "spironolactone"]): {
            "severity": "Moderate",
            "message": "Risk of hyperkalemia."
        },

        frozenset(["metformin", "contrast media"]): {
            "severity": "Major",
            "message": "Risk of lactic acidosis."
        },

        frozenset(["ceftriaxone", "calcium"]): {
            "severity": "Major",
            "message": "Avoid simultaneous administration."
        },
    }

    # -----------------------------------------
    # Duplicate therapies
    # -----------------------------------------

    DUPLICATES = [
        {"aspirin", "clopidogrel"},
        {"ibuprofen", "diclofenac"},
        {"losartan", "valsartan"},
    ]

    @classmethod
    def analyze(cls, patient: Dict):

        medications = [
            drug.lower()
            for drug in patient.get("medications", [])
        ]

        allergies = [
            allergy.lower()
            for allergy in patient.get("allergies", [])
        ]

        age = patient.get("age")

        pregnancy = patient.get("pregnant", False)

        renal_failure = patient.get("ckd", False)

        liver_failure = patient.get("liver_failure", False)

        report = {
            "interactions": [],
            "duplicate_therapy": [],
            "allergy_alerts": [],
            "contraindications": [],
            "dose_adjustments": [],
            "monitoring": [],
        }

        # -----------------------------------------
        # Drug interactions
        # -----------------------------------------

        for i in range(len(medications)):
            for j in range(i + 1, len(medications)):

                pair = frozenset([
                    medications[i],
                    medications[j],
                ])

                if pair in cls.INTERACTIONS:

                    interaction = cls.INTERACTIONS[pair]

                    report["interactions"].append({
                        "drugs": list(pair),
                        "severity": interaction["severity"],
                        "message": interaction["message"],
                    })

        # -----------------------------------------
        # Duplicate therapies
        # -----------------------------------------

        med_set = set(medications)

        for duplicate in cls.DUPLICATES:

            if duplicate.issubset(med_set):

                report["duplicate_therapy"].append(
                    list(duplicate)
                )

        # -----------------------------------------
        # Allergy checks
        # -----------------------------------------

        for medication in medications:

            if medication in allergies:

                report["allergy_alerts"].append(
                    f"Patient is allergic to {medication}"
                )

        # -----------------------------------------
        # Pregnancy
        # -----------------------------------------

        if pregnancy:

            if "warfarin" in medications:

                report["contraindications"].append(
                    "Warfarin is contraindicated during pregnancy."
                )

        # -----------------------------------------
        # Pediatric
        # -----------------------------------------

        if age is not None and age < 12:

            if "ciprofloxacin" in medications:

                report["contraindications"].append(
                    "Use ciprofloxacin cautiously in children."
                )

        # -----------------------------------------
        # CKD
        # -----------------------------------------

        if renal_failure:

            if "metformin" in medications:

                report["dose_adjustments"].append(
                    "Review metformin dose due to CKD."
                )

        # -----------------------------------------
        # Liver disease
        # -----------------------------------------

        if liver_failure:

            if "paracetamol" in medications:

                report["dose_adjustments"].append(
                    "Limit paracetamol dose in liver disease."
                )

        # -----------------------------------------
        # Monitoring
        # -----------------------------------------

        if "warfarin" in medications:

            report["monitoring"].append(
                "Monitor INR regularly."
            )

        if "insulin" in medications:

            report["monitoring"].append(
                "Monitor blood glucose frequently."
            )

        return report