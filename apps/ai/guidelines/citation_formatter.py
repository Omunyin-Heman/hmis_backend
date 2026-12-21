class CitationFormatter:

    @staticmethod
    def format(guidelines):

        output = []

        for g in guidelines:

            output.append({

                "title": g["title"],

                "source": g["source"],

                "recommendation": g["recommendation"],

                "strength": g["evidence"]

            })

        return output