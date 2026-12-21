class DrugService:

    @staticmethod
    def check(patient):

        medications = patient.get("medications", [])

        interactions = []

        for drug in medications:

            interactions.append(
                {
                    "drug": drug,
                    "interaction": None,
                    "warning": None,
                }
            )

        return interactions