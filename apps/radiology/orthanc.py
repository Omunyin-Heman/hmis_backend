import requests
from django.conf import settings


ORTHANC_URL = getattr(
    settings,
    "ORTHANC_URL",
    "http://localhost:8042",
).rstrip("/")


def find_study_by_instance_uid(
    study_instance_uid: str,
):
    response = requests.get(
        f"{ORTHANC_URL}/studies",
        timeout=10,
    )
    response.raise_for_status()
    study_ids = response.json()

    for study_id in study_ids:
        study_response = requests.get(
            f"{ORTHANC_URL}/studies/{study_id}",
            timeout=10,
        )
        study_response.raise_for_status()
        study = study_response.json()

        main_tags = study.get(
            "MainDicomTags",
            {},
        )

        if (
            main_tags.get("StudyInstanceUID")
            != study_instance_uid
        ):
            continue

        patient_tags = study.get(
            "PatientMainDicomTags",
            {},
        )

        return {
            "orthanc_study_id": study.get("ID"),
            "study_instance_uid":
                main_tags.get("StudyInstanceUID"),
            "study_date":
                main_tags.get("StudyDate"),
            "study_time":
                main_tags.get("StudyTime"),
            "study_description":
                main_tags.get("StudyDescription"),
            "accession_number":
                main_tags.get("AccessionNumber"),
            "patient_id":
                patient_tags.get("PatientID"),
            "patient_name":
                patient_tags.get("PatientName"),
            "patient_birth_date":
                patient_tags.get("PatientBirthDate"),
            "patient_sex":
                patient_tags.get("PatientSex"),
            "series_count":
                len(study.get("Series", [])),
        }

    return None

def list_orthanc_studies():
    """
    Return a simplified list of studies currently stored in Orthanc.

    Each study contains the Orthanc study ID plus the key DICOM
    metadata needed for HMIS study selection.
    """

    response = requests.get(
        f"{ORTHANC_URL}/studies",
        timeout=10,
    )

    response.raise_for_status()

    study_ids = response.json()

    studies = []

    for study_id in study_ids:
        study_response = requests.get(
            f"{ORTHANC_URL}/studies/{study_id}",
            timeout=10,
        )

        study_response.raise_for_status()

        study = study_response.json()

        main_tags = study.get(
            "MainDicomTags",
            {},
        )

        patient_tags = study.get(
            "PatientMainDicomTags",
            {},
        )

        studies.append(
            {
                "orthanc_study_id": study.get(
                    "ID"
                ),
                "study_instance_uid": main_tags.get(
                    "StudyInstanceUID"
                ),
                "study_date": main_tags.get(
                    "StudyDate"
                ),
                "study_time": main_tags.get(
                    "StudyTime"
                ),
                "study_description": main_tags.get(
                    "StudyDescription"
                ),
                "accession_number": main_tags.get(
                    "AccessionNumber"
                ),
                "patient_id": patient_tags.get(
                    "PatientID"
                ),
                "patient_name": patient_tags.get(
                    "PatientName"
                ),
                "patient_birth_date": patient_tags.get(
                    "PatientBirthDate"
                ),
                "patient_sex": patient_tags.get(
                    "PatientSex"
                ),
                "series_count": len(
                    study.get("Series", [])
                ),
            }
        )

    return studies