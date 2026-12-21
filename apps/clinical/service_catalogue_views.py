from django.contrib.admin.models import LogEntry, ADDITION, CHANGE
from django.contrib.contenttypes.models import ContentType
from django.db import transaction

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.clinical.models import (
    HealthcareServiceCategory,
    HealthcareService,
    FacilityHealthcareService,
)
from apps.core.models import AuditLog

from .service_catalogue_serializers import (
    HealthcareServiceCategorySerializer,
    HealthcareServiceSerializer,
    FacilityHealthcareServiceSerializer,
)


def _is_global_catalogue_admin(user):
    return bool(user and user.is_authenticated and user.is_superuser)


def _is_facility_admin(user):
    return bool(
        user
        and user.is_authenticated
        and (user.is_superuser or user.role == "admin")
        and user.facility_id
    )


def _log_global_change(user, instance, action_flag, message):
    LogEntry.objects.log_action(
        user_id=user.pk,
        content_type_id=ContentType.objects.get_for_model(instance).pk,
        object_id=str(instance.pk),
        object_repr=str(instance)[:200],
        action_flag=action_flag,
        change_message=message,
    )


def _log_facility_change(user, facility_id, instance, action, metadata=None):
    AuditLog.objects.create(
        facility_id=facility_id,
        user=user,
        action=action,
        model=instance.__class__.__name__,
        object_id=str(instance.pk),
        metadata=metadata or {},
    )


class ServiceCategoryListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        queryset = HealthcareServiceCategory.objects.filter(
            is_active=True
        ).order_by("sort_order", "name")
        return Response(
            HealthcareServiceCategorySerializer(queryset, many=True).data
        )

    def post(self, request):
        if not _is_global_catalogue_admin(request.user):
            return Response(
                {"detail": "Only superusers may manage the global service catalogue."},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = HealthcareServiceCategorySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            instance = serializer.save()
            _log_global_change(
                request.user, instance, ADDITION,
                "Created healthcare service category.",
            )

        return Response(
            HealthcareServiceCategorySerializer(instance).data,
            status=status.HTTP_201_CREATED,
        )


class ServiceCategoryDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def patch(self, request, pk):
        if not _is_global_catalogue_admin(request.user):
            return Response(
                {"detail": "Only superusers may manage the global service catalogue."},
                status=status.HTTP_403_FORBIDDEN,
            )

        instance = HealthcareServiceCategory.objects.filter(pk=pk).first()
        if instance is None:
            return Response(
                {"detail": "Service category not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        serializer = HealthcareServiceCategorySerializer(
            instance, data=request.data, partial=True
        )
        serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            instance = serializer.save()
            _log_global_change(
                request.user, instance, CHANGE,
                "Updated healthcare service category.",
            )

        return Response(HealthcareServiceCategorySerializer(instance).data)


class HealthcareServiceListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        queryset = HealthcareService.objects.filter(
            is_active=True,
            category__is_active=True,
        ).select_related("category", "parent")
        return Response(HealthcareServiceSerializer(queryset, many=True).data)

    def post(self, request):
        if not _is_global_catalogue_admin(request.user):
            return Response(
                {"detail": "Only superusers may manage the global service catalogue."},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = HealthcareServiceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            instance = serializer.save()
            _log_global_change(
                request.user, instance, ADDITION,
                "Created healthcare service.",
            )

        return Response(
            HealthcareServiceSerializer(instance).data,
            status=status.HTTP_201_CREATED,
        )


class HealthcareServiceDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def patch(self, request, pk):
        if not _is_global_catalogue_admin(request.user):
            return Response(
                {"detail": "Only superusers may manage the global service catalogue."},
                status=status.HTTP_403_FORBIDDEN,
            )

        instance = HealthcareService.objects.filter(pk=pk).first()
        if instance is None:
            return Response(
                {"detail": "Healthcare service not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        serializer = HealthcareServiceSerializer(
            instance, data=request.data, partial=True
        )
        serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            instance = serializer.save()
            _log_global_change(
                request.user, instance, CHANGE,
                "Updated healthcare service.",
            )

        return Response(HealthcareServiceSerializer(instance).data)


class FacilityHealthcareServiceListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not request.user.facility_id:
            return Response([])

        queryset = FacilityHealthcareService.objects.filter(
            facility_id=request.user.facility_id
        ).select_related("service", "service__category", "department")

        return Response(
            FacilityHealthcareServiceSerializer(
                queryset, many=True, context={"request": request}
            ).data
        )

    def post(self, request):
        if not _is_facility_admin(request.user):
            return Response(
                {"detail": "Facility administrator permission is required."},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = FacilityHealthcareServiceSerializer(
            data=request.data, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            instance = serializer.save(facility=request.user.facility)
            _log_facility_change(
                request.user,
                request.user.facility_id,
                instance,
                "Created facility healthcare service configuration.",
                {
                    "service_id": instance.service_id,
                    "is_available": instance.is_available,
                    "accepts_referrals": instance.accepts_referrals,
                },
            )

        return Response(
            FacilityHealthcareServiceSerializer(
                instance, context={"request": request}
            ).data,
            status=status.HTTP_201_CREATED,
        )


class FacilityHealthcareServiceDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def patch(self, request, pk):
        if not _is_facility_admin(request.user):
            return Response(
                {"detail": "Facility administrator permission is required."},
                status=status.HTTP_403_FORBIDDEN,
            )

        instance = FacilityHealthcareService.objects.filter(
            pk=pk,
            facility_id=request.user.facility_id,
        ).select_related("service", "department").first()

        if instance is None:
            return Response(
                {"detail": "Facility service configuration not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        serializer = FacilityHealthcareServiceSerializer(
            instance,
            data=request.data,
            partial=True,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            instance = serializer.save()
            _log_facility_change(
                request.user,
                request.user.facility_id,
                instance,
                "Updated facility healthcare service configuration.",
                {
                    "service_id": instance.service_id,
                    "is_available": instance.is_available,
                    "accepts_referrals": instance.accepts_referrals,
                },
            )

        return Response(
            FacilityHealthcareServiceSerializer(
                instance, context={"request": request}
            ).data
        )


class ReferralDestinationListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not request.user.facility_id:
            return Response([])

        queryset = HealthcareService.objects.filter(
            is_active=True,
            is_referral_destination=True,
            category__is_active=True,
            facility_configurations__facility_id=request.user.facility_id,
            facility_configurations__is_available=True,
            facility_configurations__accepts_referrals=True,
        ).select_related("category").distinct()

        return Response(HealthcareServiceSerializer(queryset, many=True).data)
