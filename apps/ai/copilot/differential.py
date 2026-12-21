from apps.ai.engine.patient_context import PatientContextBuilder
from apps.ai.engine.prompt_builder import PromptBuilder
from apps.ai.services.factory import AIServiceFactory


class DifferentialDiagnosisService:
    """
    AI Differential Diagnosis Service
    """

    @staticmethod
    def generate(patient_id: int):

        # Build complete patient context
        patient = PatientContextBuilder.build(patient_id)

        # Build AI prompt
        prompt = PromptBuilder.differential_prompt(patient)

        # Ask AI
        ai = AIServiceFactory.get_provider()

        response = ai.generate(prompt)

        return {
            "patient": patient_id,
            "diagnosis": response,
        }