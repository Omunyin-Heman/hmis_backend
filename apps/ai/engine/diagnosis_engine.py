from collections import Counter


class DifferentialDiagnosisEngine:
    """
    Rule-based differential diagnosis engine.

    Produces likely diagnoses before
    asking the LLM.
    """

    @staticmethod
    def generate(patient):

        diagnoses = []

        vitals = patient.get("vitals", {})
        labs = patient.get("labs", [])
        symptoms = patient.get("symptoms", [])
        history = patient.get("history", [])

        # -----------------------------
        # Fever
        # -----------------------------

        temperature = vitals.get("temperature")

        if temperature and temperature >= 38:
            diagnoses.extend([
                "Malaria",
                "Pneumonia",
                "Sepsis",
                "Tuberculosis",
            ])

        # -----------------------------
        # Chest pain
        # -----------------------------

        if "chest pain" in symptoms:

            diagnoses.extend([
                "Acute Coronary Syndrome",
                "Pulmonary Embolism",
                "Pneumonia",
                "GERD",
            ])

        # -----------------------------
        # Shortness of breath
        # -----------------------------

        if "shortness of breath" in symptoms:

            diagnoses.extend([
                "Heart Failure",
                "Asthma",
                "COPD",
                "Pneumonia",
            ])

        # -----------------------------
        # Diabetes
        # -----------------------------

        if "Diabetes" in history:

            diagnoses.extend([
                "Hyperglycemia",
                "DKA",
                "Diabetic Foot",
            ])

        # -----------------------------
        # Hypertension
        # -----------------------------

        if "Hypertension" in history:

            diagnoses.extend([
                "Hypertensive Crisis",
                "Stroke",
                "CKD",
            ])

        # -----------------------------
        # Simple confidence score
        # -----------------------------

        ranked = Counter(diagnoses)

        return [
            {
                "diagnosis": disease,
                "score": score
            }
            for disease, score in ranked.most_common()
        ]