from apps.ai.prediction.sepsis_engine import SepsisEngine
from apps.ai.prediction.aki_engine import AKIEngine
from apps.ai.prediction.readmission_engine import ReadmissionEngine
from apps.ai.prediction.deterioration_engine import DeteriorationEngine
from apps.ai.prediction.mortality_engine import MortalityEngine


class PredictionEngine:
    """
    Coordinates all predictive engines.
    """

    @staticmethod
    def analyze(patient):

        return {
            "sepsis": SepsisEngine.predict(patient),
            "aki": AKIEngine.predict(patient),
            "readmission": ReadmissionEngine.predict(patient),
            "deterioration": DeteriorationEngine.predict(patient),
            "mortality": MortalityEngine.predict(patient),
        }