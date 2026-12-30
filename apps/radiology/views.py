from django_filters.rest_framework import DjangoFilterBackend

from rest_framework import filters
from rest_framework import viewsets
from django.utils import timezone
from apps.core.models import AuditLog

from .models import (
    RadiologyStudyType,
    RadiologyOrder,
    RadiologyImage,
    RadiologyReport,
)

from .serializers import (
    RadiologyStudyTypeSerializer,
    RadiologyOrderSerializer,
    RadiologyImageSerializer,
    RadiologyReportSerializer,
)

from .permissions import (
    IsRadiologyStaff,
    CanCreateRadiologyOrders,
    CanUploadRadiologyImages,
    CanReportRadiology,
)
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework import status
from .orthanc import (
    find_study_by_instance_uid,
    list_orthanc_studies,
)
# ==========================================================
# STUDY TYPES
# ==========================================================

class RadiologyStudyTypeViewSet(viewsets.ModelViewSet):

    queryset = RadiologyStudyType.objects.all()

    serializer_class = RadiologyStudyTypeSerializer

    permission_classes = [IsRadiologyStaff]

    filter_backends = [
        DjangoFilterBackend,
        filters.SearchFilter,
        filters.OrderingFilter,
    ]

    search_fields = [
        "name",
        "modality",
    ]

    filterset_fields = [
        "active",
        "modality",
    ]

    ordering_fields = [
        "name",
        "created_at",
    ]

    ordering = ["name"]


# ==========================================================
# RADIOLOGY ORDERS
# ==========================================================

class RadiologyOrderViewSet(viewsets.ModelViewSet):

    serializer_class = RadiologyOrderSerializer

    permission_classes = [CanCreateRadiologyOrders]

    queryset = (
        RadiologyOrder.objects
        .select_related(
            "patient",
            "encounter",
            "study_type",
            "ordered_by",
        )
        .prefetch_related(
            "images",
        )
    )

    filter_backends = [
        DjangoFilterBackend,
        filters.SearchFilter,
        filters.OrderingFilter,
    ]

    search_fields = [
        "patient__first_name",
        "patient__last_name",
        "patient__patient_number",
        "study_type__name",
    ]

    filterset_fields = [
        "status",
        "priority",
        "study_type",
        "patient",
        "encounter",
    ]

    ordering_fields = [
        "created_at",
        "scheduled_date",
        "performed_date",
    ]

    ordering = ["-created_at"]
    def get_queryset(self):
        queryset = super().get_queryset()
        user = self.request.user

        if user.is_superuser:
            return queryset

        facility_id = getattr(user, "facility_id", None)
        if not facility_id:
            return queryset.none()

        return queryset.filter(
            encounter__facility_id=facility_id
        )

    def perform_create(self, serializer):
        order = serializer.save(
            ordered_by=self.request.user
        )

        AuditLog.objects.create(
            facility=order.encounter.facility,
            user=self.request.user,
            action="Radiology order created",
            model="RadiologyOrder",
            object_id=str(order.id),
            metadata={
                "patient_id": order.patient_id,
                "encounter_id": order.encounter_id,
                "study_type": order.study_type.name,
                "priority": order.priority,
                "status": order.status,
            },
        )

    def perform_update(self, serializer):
        order = self.get_object()
        previous_status = order.status

        order = serializer.save()

        # Record the actual examination completion time.
        if (
            previous_status != "Completed"
            and order.status == "Completed"
            and order.performed_date is None
        ):
            order.performed_date = timezone.now()
            order.save(update_fields=["performed_date"])

        if previous_status != order.status:
            AuditLog.objects.create(
                facility=order.encounter.facility,
                user=self.request.user,
                action="Radiology order status changed",
                model="RadiologyOrder",
                object_id=str(order.id),
                metadata={
                    "patient_id": order.patient_id,
                    "encounter_id": order.encounter_id,
                    "study_type": order.study_type.name,
                    "previous_status": previous_status,
                    "new_status": order.status,
                    "priority": order.priority,
                },
            )
    @action(
        detail=True,
        methods=["post"],
        url_path="associate-dicom",
    )
    def associate_dicom(self, request, pk=None):
        if not request.user.is_superuser:
            return Response(
                {"detail": "Only superusers may associate Orthanc studies."},
                status=status.HTTP_403_FORBIDDEN,
            )

        order = self.get_object()

        study_instance_uid = request.data.get(
            "study_instance_uid"
        )

        if not study_instance_uid:
            return Response(
                {
                    "detail": (
                        "study_instance_uid is required."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        study_instance_uid = str(
            study_instance_uid
        ).strip()

        # --------------------------------------------------
        # Verify the DICOM study exists in Orthanc
        # --------------------------------------------------
        try:
            orthanc_study = (
                find_study_by_instance_uid(
                    study_instance_uid
                )
            )
        except Exception as exc:
            return Response(
                {
                    "detail": (
                        "Unable to verify the DICOM study "
                        f"in Orthanc: {exc}"
                    )
                },
                status=status.HTTP_502_BAD_GATEWAY,
            )

        if orthanc_study is None:
            return Response(
                {
                    "detail": (
                        "No Orthanc study was found with "
                        "the supplied StudyInstanceUID."
                    )
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        # --------------------------------------------------
        # Verify DICOM patient identity
        #
        # We require:
        #   1. Patient name match
        #   2. Date of birth match
        #
        # DICOM PatientID is intentionally not used as a
        # direct match against the HMIS patient number.
        # --------------------------------------------------
        dicom_patient_name = (
            orthanc_study.get("patient_name") or ""
        ).strip()

        dicom_patient_birth_date = (
            orthanc_study.get("patient_birth_date") or ""
        ).strip()

        hmis_first_name = (
            order.patient.first_name or ""
        ).strip()

        hmis_last_name = (
            order.patient.last_name or ""
        ).strip()

        hmis_patient_birth_date = (
            order.patient.date_of_birth
        )

        # DICOM Person Names commonly use:
        #   FAMILY^GIVEN
        # Normalize separators and compare the
        # first + last name without depending on order.
        dicom_name_parts = [
            part.strip().lower()
            for part in (
                dicom_patient_name
                .replace("^", " ")
                .replace(",", " ")
                .split()
            )
            if part.strip()
        ]

        hmis_name_parts = [
            hmis_first_name.lower(),
            hmis_last_name.lower(),
        ]

        name_matches = (
            bool(dicom_name_parts)
            and all(
                part in dicom_name_parts
                for part in hmis_name_parts
                if part
            )
        )

        expected_dob = (
            hmis_patient_birth_date.strftime("%Y%m%d")
            if hmis_patient_birth_date
            else ""
        )

        dob_matches = (
            bool(dicom_patient_birth_date)
            and dicom_patient_birth_date
            == expected_dob
        )

        if not name_matches or not dob_matches:
            return Response(
                {
                    "detail": (
                        "DICOM patient identity does not "
                        "match the selected HMIS patient. "
                        "Verify the patient name and date "
                        "of birth before association."
                    ),
                    "dicom_patient_name":
                        dicom_patient_name or None,
                    "dicom_patient_birth_date":
                        dicom_patient_birth_date or None,
                    "hmis_patient_name":
                        str(order.patient),
                    "hmis_patient_birth_date":
                        (
                            hmis_patient_birth_date.isoformat()
                            if hmis_patient_birth_date
                            else None
                        ),
                },
                status=status.HTTP_409_CONFLICT,
            )

        # --------------------------------------------------
        # Prevent the same DICOM study being attached to
        # multiple HMIS radiology orders
        # --------------------------------------------------
        existing_order = (
            RadiologyOrder.objects
            .filter(
                dicom_study_instance_uid=
                    study_instance_uid
            )
            .exclude(pk=order.pk)
            .first()
        )

        if existing_order:
            return Response(
                {
                    "detail": (
                        "This DICOM study is already "
                        f"associated with radiology order "
                        f"{existing_order.id}."
                    )
                },
                status=status.HTTP_409_CONFLICT,
            )

        # --------------------------------------------------
        # Associate the verified DICOM study
        # --------------------------------------------------
        order.dicom_study_instance_uid = (
            study_instance_uid
        )

        order.save(
            update_fields=[
                "dicom_study_instance_uid"
            ]
        )

        AuditLog.objects.create(
            facility=order.encounter.facility,
            user=self.request.user,
            action="DICOM study associated with radiology order",
            model="RadiologyOrder",
            object_id=str(order.id),
            metadata={
                "patient_id": order.patient_id,
                "encounter_id": order.encounter_id,
                "study_type": order.study_type.name,
                "study_instance_uid": study_instance_uid,
                "orthanc_study_id": orthanc_study.get("ID"),
            },
        )

        return Response(
            {
                "detail": (
                    "DICOM study successfully associated."
                ),
                "order_id": order.id,
                "study_instance_uid":
                    study_instance_uid,
                "orthanc_study_id":
                    orthanc_study.get("ID"),
            },
            status=status.HTTP_200_OK,
        )
    @action(
        detail=False,
        methods=["get"],
        url_path="orthanc-studies",
    )
    def orthanc_studies(self, request):
        """
        Return DICOM studies currently available in Orthanc.
        """

        if not request.user.is_superuser:
            return Response(
                {"detail": "Only superusers may browse Orthanc studies."},
                status=status.HTTP_403_FORBIDDEN,
            )

        try:
            studies = list_orthanc_studies()
        except Exception as exc:
            return Response(
                {
                    "detail": (
                        "Unable to retrieve DICOM studies "
                        f"from Orthanc: {exc}"
                    )
                },
                status=status.HTTP_502_BAD_GATEWAY,
            )

        return Response(
            studies,
            status=status.HTTP_200_OK,
        )
class RadiologyReportViewSet(viewsets.ModelViewSet):
    serializer_class = RadiologyReportSerializer
    permission_classes = [CanReportRadiology]

    queryset = (
        RadiologyReport.objects
        .select_related(
            "order",
            "radiologist",
        )
    )

    def get_queryset(self):
        queryset = super().get_queryset()
        user = self.request.user
        if user.is_superuser:
            return queryset
        facility_id = getattr(user, "facility_id", None)
        if not facility_id:
            return queryset.none()
        return queryset.filter(order__encounter__facility_id=facility_id)

    def perform_create(self, serializer):
        report = serializer.save(
            radiologist=self.request.user,
            status="Draft",
        )

        AuditLog.objects.create(
            facility=report.order.encounter.facility,
            user=self.request.user,
            action="Radiology report created",
            model="RadiologyReport",
            object_id=str(report.id),
            metadata={
                "order_id": report.order_id,
                "patient_id": report.order.patient_id,
                "encounter_id": report.order.encounter_id,
                "study_type": report.order.study_type.name,
                "status": report.status,
            },
        )

        # A newly created report starts its lifecycle as Draft.
        if report.order.status == "Verified":
            report.order.status = "Reported"
            report.order.save(update_fields=["status"])

    def perform_update(self, serializer):
        report = self.get_object()
        current_status = report.status
        requested_status = serializer.validated_data.get(
            "status",
            current_status,
        )

        allowed_transitions = {
            "Draft": {"Draft", "Final"},
            "Final": {"Final", "Verified"},
            "Verified": {"Verified"},
        }

        if requested_status not in allowed_transitions.get(
            current_status,
            set(),
        ):
            from rest_framework.exceptions import ValidationError

            raise ValidationError({
                "status": (
                    f"Invalid report status transition: "
                    f"{current_status} ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ {requested_status}."
                )
            })

        # A verified report is immutable.
        if current_status == "Verified":
            changed_fields = set(serializer.validated_data.keys())

            if changed_fields:
                from rest_framework.exceptions import ValidationError

                raise ValidationError({
                    "detail": (
                        "A verified radiology report cannot be modified."
                    )
                })

            return

        report = serializer.save()

        if report.status == "Final":
            if report.order.status != "Verified":
                report.order.status = "Reported"
                report.order.save(update_fields=["status"])

            AuditLog.objects.create(
                facility=report.order.encounter.facility,
                user=self.request.user,
                action="Radiology report finalized",
                model="RadiologyReport",
                object_id=str(report.id),
                metadata={
                    "order_id": report.order_id,
                    "patient_id": report.order.patient_id,
                    "encounter_id": report.order.encounter_id,
                    "study_type": report.order.study_type.name,
                    "status": report.status,
                },
            )

        elif report.status == "Verified":
            if report.verified_at is None:
                report.verified_at = timezone.now()
                report.save(update_fields=["verified_at"])

            report.order.status = "Verified"
            report.order.save(update_fields=["status"])

            AuditLog.objects.create(
                facility=report.order.encounter.facility,
                user=self.request.user,
                action="Radiology report verified",
                model="RadiologyReport",
                object_id=str(report.id),
                metadata={
                    "order_id": report.order_id,
                    "patient_id": report.order.patient_id,
                    "encounter_id": report.order.encounter_id,
                    "study_type": report.order.study_type.name,
                    "status": report.status,
                },
            )
    filter_backends = [
        DjangoFilterBackend,
        filters.SearchFilter,
        filters.OrderingFilter,
    ]

    search_fields = [
        "findings",
        "impression",
        "recommendation",
    ]

    filterset_fields = [
        "status",
        "radiologist",
    ]

    ordering_fields = [
        "reported_at",
        "verified_at",
    ]

    ordering = ["-reported_at"]



# ==========================================================
# RADIOLOGY IMAGES
# ==========================================================

class RadiologyImageViewSet(viewsets.ModelViewSet):

    serializer_class = RadiologyImageSerializer

    permission_classes = [CanUploadRadiologyImages]

    queryset = (
        RadiologyImage.objects
        .select_related(
            "order",
            "uploaded_by",
        )
    )

    def get_queryset(self):
        queryset = super().get_queryset()
        user = self.request.user
        if user.is_superuser:
            return queryset
        facility_id = getattr(user, "facility_id", None)
        if not facility_id:
            return queryset.none()
        return queryset.filter(order__encounter__facility_id=facility_id)
    

    def perform_create(self, serializer):
        serializer.save(uploaded_by=self.request.user)

    filter_backends = [
        DjangoFilterBackend,
        filters.SearchFilter,
        filters.OrderingFilter,
    ]

    search_fields = [
        "description",
    ]

    filterset_fields = [
        "order",
    ]

    ordering_fields = [
        "uploaded_at",
    ]

    ordering = ["-uploaded_at"]

