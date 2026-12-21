from apps.ai.guidelines.matcher import GuidelineMatcher
from apps.ai.guidelines.citation_formatter import CitationFormatter


class GuidelineEngine:

    @staticmethod
    def evaluate(patient):

        matches = GuidelineMatcher.match(patient)

        citations = CitationFormatter.format(matches)

        return citations