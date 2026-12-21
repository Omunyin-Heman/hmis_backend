from django.db.models import Count, Q
from rest_framework import viewsets
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.clinical.models import Ward, Room, Bed
from apps.clinical.serializers import (
    WardSerializer,
    RoomSerializer,
    BedSerializer,
)
from apps.core.models import UserAccessGrant


def _facility_id(request):
    return getattr(request.user, "facility_id", None)


def _require_grant(request, module, action):
    """
    Enforce an explicit permission grant at the user's assigned facility.
    Superusers retain their existing administrative bypass.
    """
    user = request.user

    if user.is_superuser:
        return

    facility_id = _facility_id(request)
    if not facility_id or user.facility_id != facility_id:
        raise PermissionDenied(
            "You may only access inpatient resources at your assigned facility."
        )

    allowed = UserAccessGrant.objects.filter(
        facility_id=facility_id,
        user_id=user.pk,
        module=module,
        action=action,
    ).exists()

    if not allowed:
        raise PermissionDenied(
            f"You do not have the {module}.{action} permission."
        )


def _require_any_grant(request, permissions):
    """
    Permit access when at least one of the supplied module/action grants exists.
    """
    user = request.user

    if user.is_superuser:
        return

    facility_id = _facility_id(request)
    if not facility_id or user.facility_id != facility_id:
        raise PermissionDenied(
            "You may only access inpatient resources at your assigned facility."
        )

    grant_filter = Q()
    for module, action in permissions:
        grant_filter |= Q(module=module, action=action)

    allowed = UserAccessGrant.objects.filter(
        grant_filter,
        facility_id=facility_id,
        user_id=user.pk,
    ).exists()

    if not allowed:
        required = " or ".join(
            f"{module}.{action}" for module, action in permissions
        )
        raise PermissionDenied(
            f"You need one of these permissions: {required}."
        )


def _facility_queryset(queryset, request, relation=""):
    """
    Superusers retain administrative visibility.
    Ordinary users are restricted to their assigned facility.
    """
    if request.user.is_superuser:
        return queryset

    facility_id = _facility_id(request)
    if not facility_id:
        return queryset.none()

    return queryset.filter(**{f"{relation}facility_id": facility_id})


class GrantProtectedModelViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated]
    permission_module = None
    view_permission_modules = None

    # Historical ward, room and bed records must not be hard-deleted.
    http_method_names = ["get", "post", "put", "patch", "head", "options"]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)

        action_permissions = {
            "list": "view",
            "retrieve": "view",
            "create": "create",
            "update": "update",
            "partial_update": "update",
        }

        required_action = action_permissions.get(getattr(self, "action", None))
        if required_action:
            if required_action == "view" and self.view_permission_modules:
                _require_any_grant(
                    request,
                    [
                        (module, "view")
                        for module in self.view_permission_modules
                    ],
                )
            else:
                _require_grant(
                    request,
                    self.permission_module,
                    required_action,
                )


class WardViewSet(GrantProtectedModelViewSet):
    serializer_class = WardSerializer
    permission_module = "clinical_wards"

    def get_queryset(self):
        return _facility_queryset(Ward.objects.all(), self.request)


class RoomViewSet(GrantProtectedModelViewSet):
    serializer_class = RoomSerializer
    permission_module = "clinical_wards"

    def get_queryset(self):
        queryset = Room.objects.select_related("ward")
        return _facility_queryset(
            queryset,
            self.request,
            relation="ward__",
        )


class BedViewSet(GrantProtectedModelViewSet):
    serializer_class = BedSerializer
    permission_module = "clinical_beds"

    def get_queryset(self):
        queryset = Bed.objects.select_related("room", "room__ward")
        return _facility_queryset(
            queryset,
            self.request,
            relation="room__ward__",
        )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def available_beds(request):
    """
    Return available beds at the user's facility.

    Bed viewers and authorized admission bed allocators may discover
    available beds. Discovery does not grant allocation or placement rights.
    """
    _require_any_grant(
        request,
        (
            ("clinical_beds", "view"),
            ("clinical_admissions", "allocate_bed"),
        ),
    )

    queryset = Bed.objects.select_related(
        "room",
        "room__ward",
    ).filter(
        status="AVAILABLE",
        is_occupied=False,
        room__ward__facility__isnull=False,
    )

    if not request.user.is_superuser:
        queryset = queryset.filter(
            room__ward__facility_id=_facility_id(request),
        )

    room = request.GET.get("room")
    if room:
        queryset = queryset.filter(room_id=room)

    ward = request.GET.get("ward")
    if ward:
        queryset = queryset.filter(room__ward_id=ward)

    serializer = BedSerializer(
        queryset.order_by(
            "room__ward__name",
            "room__room_number",
            "bed_number",
        ),
        many=True,
        context={"request": request},
    )
    return Response(serializer.data)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def ward_occupancy_dashboard(request):
    """
    Occupancy reporting requires both ward and bed read permissions.
    """
    _require_grant(request, "clinical_wards", "view")
    _require_grant(request, "clinical_beds", "view")

    wards = Ward.objects.all()

    if not request.user.is_superuser:
        wards = wards.filter(facility_id=_facility_id(request))

    wards = wards.annotate(
        total_rooms=Count("rooms", distinct=True),
        total_beds=Count("rooms__beds", distinct=True),
        occupied_beds=Count(
            "rooms__beds",
            filter=Q(rooms__beds__is_occupied=True),
            distinct=True,
        ),
        available_beds=Count(
            "rooms__beds",
            filter=Q(
                rooms__beds__is_occupied=False,
                rooms__beds__status="AVAILABLE",
            ),
            distinct=True,
        ),
    ).order_by("name", "id")

    data = []
    total_beds = 0
    occupied = 0
    available = 0

    for ward in wards:
        total_beds += ward.total_beds
        occupied += ward.occupied_beds
        available += ward.available_beds

        occupancy = (
            round(ward.occupied_beds / ward.total_beds * 100, 1)
            if ward.total_beds
            else 0
        )

        data.append({
            "id": ward.id,
            "name": ward.name,
            "rooms": ward.total_rooms,
            "beds": ward.total_beds,
            "occupied": ward.occupied_beds,
            "available": ward.available_beds,
            "occupancy": occupancy,
        })

    overall = (
        round(occupied / total_beds * 100, 1)
        if total_beds
        else 0
    )

    return Response({
        "summary": {
            "total_beds": total_beds,
            "occupied": occupied,
            "available": available,
            "occupancy": overall,
        },
        "wards": data,
    })