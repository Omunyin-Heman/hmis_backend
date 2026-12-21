class ExplanationEngine:
    """
    Makes AI decisions explainable.
    """

    @staticmethod
    def build(
        patient,
        risk,
        alerts,
        differentials,
    ):
        explanation = {
            "clinical_reasoning": [],
            "risk_reasoning": [],
            "guidelines": [],
        }

        # Risk reasoning
        if isinstance(risk, dict):
            explanation["risk_reasoning"].append(
                f"Calculated risk score: {risk.get('score')}"
            )

        # Rule alerts
        if alerts:
            explanation["clinical_reasoning"].extend(alerts)

        # Differential diagnoses
        if differentials:
            explanation["clinical_reasoning"].extend(
                differentials
            )

        # Guidelines used
        explanation["guidelines"] = [
            "WHO",
            "NICE",
            "ADA",
            "AHA",
            "KDIGO",
            "ESC",
        ]

        return explanation