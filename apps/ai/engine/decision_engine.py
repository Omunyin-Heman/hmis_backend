from apps.ai.engine.patient_context import PatientContextBuilder
from apps.ai.engine.prompt_builder import PromptBuilder
from apps.ai.engine.risk_engine import RiskEngine
from apps.ai.engine.rules import ClinicalRules
from apps.ai.engine.medication_engine import MedicationSafetyEngine
from apps.ai.engine.diagnosis_engine import DifferentialDiagnosisEngine
from apps.ai.knowledge.knowledge_engine import KnowledgeEngine

from apps.ai.services.factory import AIServiceFactory
from apps.ai.services.audit_service import AuditService
from apps.ai.services.cache_service import CacheService

from apps.ai.explainability.explanation_engine import (
    ExplanationEngine,
)

from apps.ai.memory.patient_memory import PatientMemory
from apps.ai.memory.trend_engine import TrendEngine
from apps.ai.memory.timeline_builder import TimelineBuilder

from apps.ai.prediction.prediction_engine import PredictionEngine

from apps.ai.guidelines.guideline_engine import GuidelineEngine

class ClinicalDecisionEngine:
    """
    Enterprise Clinical Decision Engine

    Workflow

    1. Build patient context
    2. Check cache
    3. Calculate risk
    4. Run clinical rules
    5. Generate differential diagnoses
    6. Medication safety review
    7. Retrieve clinical knowledge
    8. Build AI prompt
    9. Query AI provider
    10. Cache response
    11. Save audit log
    """

    @staticmethod
    def analyze(patient_id: int, user=None):

        # --------------------------------------------------
        # Build Patient Context
        # --------------------------------------------------

        patient = PatientContextBuilder.build(patient_id)

        predictions = PredictionEngine.analyze(patient)

        patient_obj = patient["patient"]

        memory = PatientMemory.build(
            patient_obj
        )

        timeline = TimelineBuilder.build(
            patient_obj
        )

        trends = TrendEngine.analyze(
            patient_obj
        )

        guidelines = GuidelineEngine.evaluate(patient)

        # --------------------------------------------------
        # Check Cache
        # --------------------------------------------------

        cached = CacheService.get(patient)

        if cached:
            return cached

        # --------------------------------------------------
        # Risk Assessment
        # --------------------------------------------------

        risk = RiskEngine.calculate(patient)

        # --------------------------------------------------
        # Rule Engine
        # --------------------------------------------------

        alerts = ClinicalRules.evaluate(patient)

        # --------------------------------------------------
        # Differential Diagnosis
        # --------------------------------------------------

        differentials = DifferentialDiagnosisEngine.generate(
            patient
        )

        # --------------------------------------------------
        # Medication Safety
        # --------------------------------------------------

        medication_safety = MedicationSafetyEngine.analyze(
            patient
        )

        # --------------------------------------------------
        # Clinical Knowledge
        # --------------------------------------------------

        knowledge = KnowledgeEngine.build_context(
            patient
        )

        explanation = ExplanationEngine.build(
            patient,
            risk,
            alerts,
            differentials,
        )

        # --------------------------------------------------
        # Build Prompt
        # --------------------------------------------------

        prompt = PromptBuilder.build(
            patient=patient,
            risk=risk,
            alerts=alerts,
            knowledge=knowledge,
            differentials=differentials,
            medication_safety=medication_safety,
            explanation=explanation,
            memory=memory,
            timeline=timeline,
            trends=trends,
            predictions=predictions,
            guidelines=guidelines,
        )

        # --------------------------------------------------
        # AI Provider
        # --------------------------------------------------

        ai = AIServiceFactory.get_provider()

        recommendation = ai.generate(prompt)

        # --------------------------------------------------
        # Final Response
        # --------------------------------------------------

        result = {
            "patient": patient,
            "memory": memory,
            "timeline": timeline,
            "trends": trends,
            "risk": risk,
            "alerts": alerts,
            "knowledge": knowledge,
            "differentials": differentials,
            "medication_safety": medication_safety,
            "explanation": explanation,
            "recommendation": recommendation,
            "predictions": predictions,
            "guidelines": guidelines,
        }

        # --------------------------------------------------
        # Cache Result
        # --------------------------------------------------

        CacheService.save(patient, result)

        # --------------------------------------------------
        # Audit Log
        # --------------------------------------------------

        AuditService.log(
            user=user,
            patient=patient.get("patient"),
            action="Clinical Decision",
            prompt=prompt,
            response=str(recommendation),
            provider=ai.__class__.__name__,
        )
