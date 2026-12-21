from django.core.management.base import BaseCommand

from apps.radiology.models import RadiologyStudyType


STUDIES = [

    # ===========================
    # X-RAY
    # ===========================

    ("Chest X-Ray", "X-Ray"),
    ("Abdomen X-Ray", "X-Ray"),
    ("Pelvis X-Ray", "X-Ray"),
    ("Skull X-Ray", "X-Ray"),
    ("Cervical Spine X-Ray", "X-Ray"),
    ("Thoracic Spine X-Ray", "X-Ray"),
    ("Lumbar Spine X-Ray", "X-Ray"),
    ("Shoulder X-Ray", "X-Ray"),
    ("Elbow X-Ray", "X-Ray"),
    ("Wrist X-Ray", "X-Ray"),
    ("Hand X-Ray", "X-Ray"),
    ("Hip X-Ray", "X-Ray"),
    ("Femur X-Ray", "X-Ray"),
    ("Knee X-Ray", "X-Ray"),
    ("Leg X-Ray", "X-Ray"),
    ("Ankle X-Ray", "X-Ray"),
    ("Foot X-Ray", "X-Ray"),

    # ===========================
    # CT
    # ===========================

    ("CT Brain", "CT"),
    ("CT Chest", "CT"),
    ("CT Abdomen", "CT"),
    ("CT Pelvis", "CT"),
    ("CT Spine", "CT"),
    ("CT Angiography", "CT"),

    # ===========================
    # MRI
    # ===========================

    ("MRI Brain", "MRI"),
    ("MRI Spine", "MRI"),
    ("MRI Knee", "MRI"),
    ("MRI Shoulder", "MRI"),
    ("MRI Abdomen", "MRI"),
    ("MRI Pelvis", "MRI"),

    # ===========================
    # ULTRASOUND
    # ===========================

    ("Abdominal Ultrasound", "Ultrasound"),
    ("Pelvic Ultrasound", "Ultrasound"),
    ("Obstetric Ultrasound", "Ultrasound"),
    ("Renal Ultrasound", "Ultrasound"),
    ("Breast Ultrasound", "Ultrasound"),
    ("Thyroid Ultrasound", "Ultrasound"),
    ("Scrotal Ultrasound", "Ultrasound"),
    ("Doppler Ultrasound", "Ultrasound"),

    # ===========================
    # MAMMOGRAPHY
    # ===========================

    ("Screening Mammography", "Mammography"),
    ("Diagnostic Mammography", "Mammography"),

    # ===========================
    # CARDIAC
    # ===========================

    ("Echocardiography", "Echo"),

    # ===========================
    # FLUOROSCOPY
    # ===========================

    ("Barium Swallow", "Fluoroscopy"),
    ("Barium Meal", "Fluoroscopy"),
    ("HSG", "Fluoroscopy"),
]


class Command(BaseCommand):

    help = "Seed Radiology Study Types"

    def handle(self, *args, **kwargs):

        created = 0

        for name, modality in STUDIES:

            _, was_created = RadiologyStudyType.objects.get_or_create(
                name=name,
                defaults={
                    "modality": modality,
                    "active": True,
                },
            )

            if was_created:
                created += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"{created} Radiology study types created successfully."
            )
        )