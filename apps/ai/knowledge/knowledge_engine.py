from .guideline_service import GuidelineService
from .drug_service import DrugService
from .icd_service import ICDService


class KnowledgeEngine:
    """
    Central Medical Knowledge Engine.

    Combines multiple medical knowledge sources into a
    unified context for AI prompts.
    """

    @staticmethod
    def build_context(patient):

        guidelines = GuidelineService.search(patient)

        drugs = DrugService.check(patient)

        icd = ICDService.suggest(patient)

        return {
            "guidelines": guidelines,
            "drug_information": drugs,
            "icd": icd,
        }