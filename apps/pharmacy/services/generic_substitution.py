from apps.pharmacy.models import Drug, Inventory


class GenericSubstitutionService:

    @staticmethod
    def get_alternatives(drug_name):

        drug = Drug.objects.filter(
            name__iexact=drug_name
        ).first()

        if not drug:

            return []

        alternatives = Drug.objects.filter(

            generic_name=drug.generic_name,

            is_active=True,

        ).exclude(id=drug.id)

        results = []

        for item in alternatives:

            stock = Inventory.objects.filter(
                drug=item
            ).first()

            qty = stock.quantity if stock else 0

            if qty > 0:

                results.append({

                    "id": item.id,

                    "name": item.name,

                    "generic_name": item.generic_name,

                    "strength": item.strength,

                    "form": item.form,

                    "stock": qty,

                    "price": float(item.unit_price),

                })

        return results