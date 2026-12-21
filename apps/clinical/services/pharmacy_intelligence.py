from apps.pharmacy.models import Drug


class PharmacyIntelligence:

    @staticmethod
    def stock_status(drug_name):

        drug = Drug.objects.filter(
            name__iexact=drug_name
        ).first()

        if not drug:
            return {
                "exists": False,
                "message": "Drug not found."
            }

        return {

            "exists": True,

            "stock": drug.stock_quantity,

            "available": drug.stock_quantity > 0,

            "generic": getattr(drug, "generic_name", ""),

            "price": getattr(drug, "selling_price", 0),

        }