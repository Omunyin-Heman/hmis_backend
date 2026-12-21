import json


class RecommendationParser:

    @staticmethod
    def parse(response):

        try:
            return json.loads(response)

        except Exception:

            return {
                "raw": response
            }