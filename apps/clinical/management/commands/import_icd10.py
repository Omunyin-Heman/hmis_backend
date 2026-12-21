import os
import xml.etree.ElementTree as ET

from django.core.management.base import BaseCommand

from apps.clinical.models import ICD10


class Command(BaseCommand):
    help = "Import WHO ICD-10 2019 data from ClaML XML"

    def handle(self, *args, **kwargs):
        base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
        xml_path = os.path.join(
            base_dir,
            "data",
            "icd10",
            "who_2019",
            "icd102019en.xml",
        )

        if not os.path.exists(xml_path):
            self.stderr.write(
                self.style.ERROR(f"ICD-10 XML not found: {xml_path}")
            )
            return

        tree = ET.parse(xml_path)
        root = tree.getroot()

        created = 0
        updated = 0
        skipped = 0

        for class_node in root.iter("Class"):
            code = class_node.get("code")
            kind = class_node.get("kind")

            # Only import actual diagnosis categories.
            if not code or kind != "category":
                skipped += 1
                continue

            name = None

            for rubric in class_node.findall("Rubric"):
                if rubric.get("kind") == "preferred":
                    label = rubric.find("Label")
                    if label is not None:
                        name = (label.text or "").strip()
                        break

            if not name:
                skipped += 1
                continue

            obj, was_created = ICD10.objects.update_or_create(
                code=code,
                defaults={
                    "name": name,
                    "description": "",
                },
            )

            if was_created:
                created += 1
            else:
                updated += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"ICD-10 import complete: "
                f"{created} created, {updated} updated, {skipped} skipped."
            )
        )