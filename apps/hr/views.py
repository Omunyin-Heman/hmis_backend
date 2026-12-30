from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated, BasePermission, SAFE_METHODS
from rest_framework.exceptions import PermissionDenied

from .models import (
    Department,
    Staff,
    Attendance,
    Leave,
    SalaryStructure,
    Deduction,
    Payslip,
    PayrollRun,
    PayrollItem,
)
from .serializers import (
    DepartmentSerializer,
    StaffSerializer,
    StaffOnboardingSerializer,
    AttendanceSerializer,
    LeaveSerializer,
    SalaryStructureSerializer,
    DeductionSerializer,
    PayslipSerializer,
    PayrollRunSerializer,
    PayrollItemSerializer,
)
from django.db import transaction
from django.utils import timezone
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework import status
from django.contrib.auth import get_user_model
from apps.core.models import AuditLog, UserAccessGrant, UserSession
from apps.core.permissions import IsAdmin, IsAdminOrFinance



class HasStaffAccessGrant(BasePermission):
    """Require explicit facility-specific Staff access grants."""

    ACTIONS = {
        "list": "view",
        "retrieve": "view",
        "create": "create",
        "update": "update",
        "partial_update": "update",
        "destroy": "delete",
        "onboard": "onboard",
        "activate": "update",
        "deactivate": "update",
    }

    def has_permission(self, request, view):
        user = request.user

        if not user or not user.is_authenticated:
            return False

        if user.is_superuser:
            return True

        if request.method == "OPTIONS":
            return True

        action = getattr(view, "action", None)

        if request.method == "HEAD":
            action = "list" if action == "list" else "retrieve"

        required_action = self.ACTIONS.get(action)
        facility_id = getattr(user, "facility_id", None)

        if not required_action or not facility_id:
            return False

        return UserAccessGrant.objects.filter(
            user=user,
            facility_id=facility_id,
            module="hr_staff",
            action=required_action,
        ).exists()


class FacilityScopedViewSet(viewsets.ModelViewSet):
    """
    Base ViewSet for HR records belonging to a facility.

    The facility is always taken from the authenticated user.
    The frontend cannot choose which facility's data to access.
    """

    permission_classes = [IsAuthenticated]

    def get_user_facility(self):
        return getattr(self.request.user, "facility", None)

    def get_queryset(self):
        facility = self.get_user_facility()

        if facility is None:
            return self.queryset.none()

        return self.queryset.filter(facility=facility)

    def perform_create(self, serializer):
        facility = self.get_user_facility()

        if facility is None:
            raise PermissionDenied(
                "Your user account is not assigned to a facility."
            )

        serializer.save(facility=facility)



class HRAccessGrantPermission(BasePermission):
    """Require explicit facility-specific grants for HR resources."""

    DEFAULT_ACTIONS = {
        "list": "view",
        "retrieve": "view",
        "create": "create",
        "update": "update",
        "partial_update": "update",
        "destroy": "delete",
    }

    def has_permission(self, request, view):
        user = request.user

        if not user or not user.is_authenticated:
            return False

        if user.is_superuser:
            return True

        if request.method == "OPTIONS":
            return True

        module = getattr(view, "access_grant_module", None)
        if not module:
            return False

        action = getattr(view, "action", None)

        if request.method == "HEAD":
            action = "list" if action == "list" else "retrieve"

        custom_actions = {
            "generate": "generate",
            "approve": "approve",
            "mark_paid": "mark_paid",
            "cancel": "cancel",
        }

        required_action = custom_actions.get(
            action,
            self.DEFAULT_ACTIONS.get(action),
        )

        facility_id = getattr(user, "facility_id", None)

        if not required_action or not facility_id:
            return False

        return UserAccessGrant.objects.filter(
            user=user,
            facility_id=facility_id,
            module=module,
            action=required_action,
        ).exists()

class DepartmentManagementPermission(BasePermission):
    """
    Authenticated facility users may read their own departments.
    Only facility administrators and superusers may modify departments.
    """

    def has_permission(self, request, view):
        user = request.user

        if not user or not user.is_authenticated:
            return False

        if request.method in SAFE_METHODS:
            return True

        return user.is_superuser or user.role == "admin"


class DepartmentViewSet(FacilityScopedViewSet):
    access_grant_module = "hr_departments"
    permission_classes = [DepartmentManagementPermission, HRAccessGrantPermission]
    queryset = Department.objects.all()
    serializer_class = DepartmentSerializer


class StaffViewSet(FacilityScopedViewSet):
    permission_classes = [IsAuthenticated, HasStaffAccessGrant]
    queryset = Staff.objects.select_related(
        "user",
        "department",
    )
    serializer_class = StaffSerializer

    @action(
        detail=False,
        methods=["post"],
        url_path="onboard",
        permission_classes=[IsAdmin, HasStaffAccessGrant],
    )
    @transaction.atomic
    def onboard(self, request):
        serializer = StaffOnboardingSerializer(
            data=request.data,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)

        data = serializer.validated_data
        facility = request.user.facility
        User = get_user_model()

        user = User.objects.create_user(
            email=data["email"],
            password=data["password"],
            first_name=data["first_name"],
            last_name=data["last_name"],
            role=data["user_role"],
            facility=facility,
            is_active=data["is_active"],
            is_staff=False,
            is_superuser=False,
        )

        staff = Staff.objects.create(
            user=user,
            facility=facility,
            staff_id=data["staff_id"],
            role=data["professional_role"],
            department=data.get("department"),
            phone=data.get("phone"),
            is_active=data["is_active"],
        )

        AuditLog.objects.create(
            facility=facility,
            user=request.user,
            action="STAFF_ONBOARDED",
            model="Staff",
            object_id=str(staff.id),
            metadata={
                "staff_id": staff.staff_id,
                "user_id": user.id,
                "email": user.email,
                "user_role": user.role,
                "professional_role": staff.role,
                "department_id": staff.department_id,
                "facility_id": facility.id,
            },
        )

        return Response(
            {
                "message": "Staff account created successfully.",
                "user": {
                    "id": user.id,
                    "email": user.email,
                    "first_name": user.first_name,
                    "last_name": user.last_name,
                    "role": user.role,
                },
                "staff": {
                    "id": staff.id,
                    "staff_id": staff.staff_id,
                    "role": staff.role,
                    "department": staff.department_id,
                    "phone": staff.phone,
                    "is_active": staff.is_active,
                },
                "facility": {
                    "id": facility.id,
                    "name": facility.name,
                },
            },
            status=status.HTTP_201_CREATED,
        )


    @action(
        detail=True,
        methods=["post"],
        url_path="deactivate",
    )
    def deactivate(self, request, pk=None):
        return self._set_staff_active(request, active=False)

    @action(
        detail=True,
        methods=["post"],
        url_path="activate",
    )
    def activate(self, request, pk=None):
        return self._set_staff_active(request, active=True)

    @transaction.atomic
    def _set_staff_active(self, request, active):
        # First retrieve through the facility-scoped queryset.
        staff = self.get_object()

        # Lock the database row to prevent concurrent status transitions.
        staff = Staff.objects.select_for_update().select_related(
            "user",
            "facility",
        ).get(
            pk=staff.pk,
            facility_id=request.user.facility_id,
        )

        previous_status = staff.is_active
        revoked_sessions = 0

        if not active:
            # Revoke recorded active sessions even on repeated deactivation.
            revoked_sessions = UserSession.objects.filter(
                user_id=staff.user_id,
                is_active=True,
            ).update(is_active=False)

        if previous_status != active:
            staff.is_active = active
            staff.save(update_fields=["is_active"])

            AuditLog.objects.create(
                facility=staff.facility,
                user=request.user,
                action=(
                    "STAFF_ACTIVATED"
                    if active
                    else "STAFF_DEACTIVATED"
                ),
                model="Staff",
                object_id=str(staff.pk),
                metadata={
                    "staff_id": staff.staff_id,
                    "user_id": staff.user_id,
                    "facility_id": staff.facility_id,
                    "previous_status": previous_status,
                    "new_status": active,
                    "revoked_sessions": revoked_sessions,
                },
            )

        return Response(
            {
                "message": (
                    "Staff member activated successfully."
                    if active
                    else "Staff member deactivated successfully."
                ),
                "staff": {
                    "id": staff.pk,
                    "staff_id": staff.staff_id,
                    "is_active": staff.is_active,
                },
                "revoked_sessions": revoked_sessions,
                "status_changed": previous_status != active,
            },
            status=status.HTTP_200_OK,
        )

class AttendanceViewSet(FacilityScopedViewSet):
    access_grant_module = "hr_attendance"
    permission_classes = [IsAuthenticated, HRAccessGrantPermission]
    queryset = Attendance.objects.select_related(
        "staff",
        "staff__user",
    )
    serializer_class = AttendanceSerializer


class LeaveViewSet(FacilityScopedViewSet):
    access_grant_module = "hr_leave"
    permission_classes = [IsAuthenticated, HRAccessGrantPermission]
    queryset = Leave.objects.select_related(
        "staff",
        "staff__user",
    )
    serializer_class = LeaveSerializer


# ==========================================================
# SALARY STRUCTURE
# ==========================================================

class SalaryStructureViewSet(FacilityScopedViewSet):
    access_grant_module = "hr_salary"
    permission_classes = [IsAuthenticated, HRAccessGrantPermission]
    queryset = SalaryStructure.objects.select_related(
        "staff",
        "staff__user",
    )
    serializer_class = SalaryStructureSerializer


# ==========================================================
# DEDUCTIONS
# ==========================================================

class DeductionViewSet(FacilityScopedViewSet):
    access_grant_module = "hr_deductions"
    permission_classes = [IsAuthenticated, HRAccessGrantPermission]
    queryset = Deduction.objects.select_related(
        "staff",
        "staff__user",
    )
    serializer_class = DeductionSerializer


# ==========================================================
# PAYSLIPS
# ==========================================================

class PayslipViewSet(FacilityScopedViewSet):
    access_grant_module = "hr_payslips"
    permission_classes = [IsAuthenticated, HRAccessGrantPermission]
    queryset = Payslip.objects.select_related(
        "staff",
        "staff__user",
    )
    serializer_class = PayslipSerializer

# ==========================================================
# ðŸ’° PAYROLL RUN
# ==========================================================

class PayrollRunViewSet(FacilityScopedViewSet):
    access_grant_module = "hr_payroll"
    permission_classes = [IsAuthenticated, HRAccessGrantPermission]

    queryset = PayrollRun.objects.all()
    serializer_class = PayrollRunSerializer

    def get_queryset(self):
        return (
            super()
            .get_queryset()
            .prefetch_related(
                "items",
                "items__staff",
                "items__staff__user",
            )
            .order_by("-year", "-month")
        )

    # ======================================================
    # GENERATE PAYROLL
    # ======================================================

    @action(
        detail=False,
        methods=["post"],
        url_path="generate",
        permission_classes=[IsAdminOrFinance, HRAccessGrantPermission],
    )
    @transaction.atomic
    def generate(self, request):

        facility = self.get_user_facility()

        if facility is None:
            raise PermissionDenied(
                "Your user account is not assigned to a facility."
            )

        month = request.data.get("month")
        year = request.data.get("year")

        # --------------------------------------------------
        # VALIDATE MONTH
        # --------------------------------------------------

        if month is None or year is None:
            return Response(
                {
                    "detail": "Both month and year are required."
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            month = int(month)
            year = int(year)
        except (TypeError, ValueError):
            return Response(
                {
                    "detail": "Month and year must be valid numbers."
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        if month < 1 or month > 12:
            return Response(
                {
                    "detail": "Month must be between 1 and 12."
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        if year < 2000 or year > 2100:
            return Response(
                {
                    "detail": "Year must be between 2000 and 2100."
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # --------------------------------------------------
        # PREVENT DUPLICATE PAYROLL
        # --------------------------------------------------

        existing_payroll = PayrollRun.objects.filter(
            facility=facility,
            month=month,
            year=year,
        ).first()

        if existing_payroll:
            return Response(
                {
                    "detail": (
                        f"Payroll for {month}/{year} "
                        "already exists."
                    ),
                    "payroll_run_id": existing_payroll.id,
                    "status": existing_payroll.status,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # --------------------------------------------------
        # GET ACTIVE STAFF
        # --------------------------------------------------

        staff_members = (
            Staff.objects
            .filter(
                facility=facility,
                is_active=True,
            )
            .select_related(
                "user",
                "department",
            )
        )

        if not staff_members.exists():
            return Response(
                {
                    "detail": (
                        "No active staff members were "
                        "found for this facility."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # --------------------------------------------------
        # CREATE PAYROLL RUN
        # --------------------------------------------------

        payroll_run = PayrollRun.objects.create(
            facility=facility,
            month=month,
            year=year,
            status="PROCESSING",
        )

        total_employees = 0
        gross_payroll = 0
        total_deductions = 0
        net_payroll = 0

        # --------------------------------------------------
        # GENERATE PAYROLL ITEMS
        # --------------------------------------------------

        for staff in staff_members:

            # ----------------------------------------------
            # SALARY STRUCTURE
            # ----------------------------------------------

            salary = (
                SalaryStructure.objects
                .filter(
                    facility=facility,
                    staff=staff,
                )
                .first()
            )

            if salary is None:
                continue

            basic_salary = salary.basic_salary
            house_allowance = salary.house_allowance
            medical_allowance = salary.medical_allowance
            transport_allowance = salary.transport_allowance

            gross_salary = (
                basic_salary
                + house_allowance
                + medical_allowance
                + transport_allowance
            )

            # ----------------------------------------------
            # ACTIVE DEDUCTIONS
            # ----------------------------------------------

            deductions = (
                Deduction.objects
                .filter(
                    facility=facility,
                    staff=staff,
                    is_active=True,
                )
            )

            total_staff_deductions = sum(
                (
                    deduction.amount
                    for deduction in deductions
                ),
                0,
            )

            net_salary = (
                gross_salary
                - total_staff_deductions
            )

            # ----------------------------------------------
            # CREATE PAYSLIP
            # ----------------------------------------------

            payslip, created = Payslip.objects.get_or_create(
                facility=facility,
                staff=staff,
                month=month,
                year=year,
                defaults={
                    "basic_salary": basic_salary,
                    "allowances": (
                        house_allowance
                        + medical_allowance
                        + transport_allowance
                    ),
                    "deductions": total_staff_deductions,
                    "net_salary": net_salary,
                    "status": "DRAFT",
                },
            )

            # ----------------------------------------------
            # CREATE PAYROLL ITEM
            # ----------------------------------------------

            payroll_item = PayrollItem.objects.create(
                facility=facility,
                payroll_run=payroll_run,
                staff=staff,
                basic_salary=basic_salary,
                house_allowance=house_allowance,
                medical_allowance=medical_allowance,
                transport_allowance=transport_allowance,
                gross_salary=gross_salary,
                deductions=total_staff_deductions,
                net_salary=net_salary,
                payslip=payslip,
                payment_status="PENDING",
            )

            # ----------------------------------------------
            # UPDATE TOTALS
            # ----------------------------------------------

            total_employees += 1
            gross_payroll += gross_salary
            total_deductions += total_staff_deductions
            net_payroll += net_salary

        # --------------------------------------------------
        # ENSURE STAFF WITH NO SALARY WAS NOT SILENTLY
        # CONSIDERED AS A GENERATED PAYROLL EMPLOYEE
        # --------------------------------------------------

        if total_employees == 0:

            payroll_run.delete()

            return Response(
                {
                    "detail": (
                        "No active staff members have "
                        "salary structures configured."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # --------------------------------------------------
        # UPDATE PAYROLL RUN TOTALS
        # --------------------------------------------------

        payroll_run.total_employees = total_employees
        payroll_run.gross_payroll = gross_payroll
        payroll_run.total_deductions = total_deductions
        payroll_run.net_payroll = net_payroll
        payroll_run.status = "DRAFT"

        payroll_run.save(
            update_fields=[
                "total_employees",
                "gross_payroll",
                "total_deductions",
                "net_payroll",
                "status",
            ]
        )

        AuditLog.objects.create(
            facility=payroll_run.facility,
            user=request.user,
            action="PAYROLL_GENERATED",
            model="PayrollRun",
            object_id=str(payroll_run.id),
            metadata={
                "month": payroll_run.month,
                "year": payroll_run.year,
                "reference": payroll_run.reference,
                "total_employees": payroll_run.total_employees,
                "gross_payroll": str(payroll_run.gross_payroll),
                "total_deductions": str(payroll_run.total_deductions),
                "net_payroll": str(payroll_run.net_payroll),
                "status": payroll_run.status,
            },
        )


        return Response(
            PayrollRunSerializer(
                payroll_run,
                context={"request": request},
            ).data,
            status=status.HTTP_201_CREATED,
        )

    # ======================================================
    # APPROVE PAYROLL
    # ======================================================

    @action(
        detail=True,
        methods=["post"],
        url_path="approve",
        permission_classes=[IsAdminOrFinance, HRAccessGrantPermission],
    )
    def approve(self, request, pk=None):

        payroll_run = self.get_object()

        if payroll_run.status != "DRAFT":
            return Response(
                {
                    "detail": (
                        "Only a draft payroll can be approved."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        payroll_run.status = "APPROVED"
        payroll_run.approved_at = timezone.now()

        payroll_run.save(
            update_fields=[
                "status",
                "approved_at",
            ]
        )

        AuditLog.objects.create(
            facility=payroll_run.facility,
            user=request.user,
            action="PAYROLL_APPROVED",
            model="PayrollRun",
            object_id=str(payroll_run.id),
            metadata={
                "month": payroll_run.month,
                "year": payroll_run.year,
                "reference": payroll_run.reference,
                "gross_payroll": str(payroll_run.gross_payroll),
                "total_deductions": str(payroll_run.total_deductions),
                "net_payroll": str(payroll_run.net_payroll),
                "status": payroll_run.status,
            },
        )

        return Response(
            PayrollRunSerializer(
                payroll_run,
                context={"request": request},
            ).data
        )

    # ======================================================
    # MARK PAYROLL AS PAID
    # ======================================================

    @action(
        detail=True,
        methods=["post"],
        url_path="mark-paid",
        permission_classes=[IsAdminOrFinance, HRAccessGrantPermission],
    )
    def mark_paid(self, request, pk=None):

        payroll_run = self.get_object()

        if payroll_run.status != "APPROVED":
            return Response(
                {
                    "detail": (
                        "Only an approved payroll "
                        "can be marked as paid."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        payroll_run.status = "PAID"
        payroll_run.paid_at = timezone.now()

        payroll_run.save(
            update_fields=[
                "status",
                "paid_at",
            ]
        )

        payroll_run.items.update(
            payment_status="PAID"
        )

        AuditLog.objects.create(
            facility=payroll_run.facility,
            user=request.user,
            action="PAYROLL_PAID",
            model="PayrollRun",
            object_id=str(payroll_run.id),
            metadata={
                "month": payroll_run.month,
                "year": payroll_run.year,
                "reference": payroll_run.reference,
                "gross_payroll": str(payroll_run.gross_payroll),
                "total_deductions": str(payroll_run.total_deductions),
                "net_payroll": str(payroll_run.net_payroll),
                "status": payroll_run.status,
            },
        )

        return Response(
            PayrollRunSerializer(
                payroll_run,
                context={"request": request},
            ).data
        )

    # ======================================================
    # CANCEL PAYROLL
    # ======================================================

    @action(
        detail=True,
        methods=["post"],
        url_path="cancel",
        permission_classes=[IsAdminOrFinance, HRAccessGrantPermission],
    )
    def cancel(self, request, pk=None):

        payroll_run = self.get_object()

        if payroll_run.status not in [
            "DRAFT",
            "PROCESSING",
        ]:
            return Response(
                {
                    "detail": (
                        "Only draft or processing payroll "
                        "can be cancelled."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        payroll_run.status = "CANCELLED"

        payroll_run.save(
            update_fields=["status"]
        )

        AuditLog.objects.create(
            facility=payroll_run.facility,
            user=request.user,
            action="PAYROLL_CANCELLED",
            model="PayrollRun",
            object_id=str(payroll_run.id),
            metadata={
                "month": payroll_run.month,
                "year": payroll_run.year,
                "reference": payroll_run.reference,
                "gross_payroll": str(payroll_run.gross_payroll),
                "total_deductions": str(payroll_run.total_deductions),
                "net_payroll": str(payroll_run.net_payroll),
                "status": payroll_run.status,
            },
        )


        return Response(
            PayrollRunSerializer(
                payroll_run,
                context={"request": request},
            ).data
        )
# ==========================================================
# PAYROLL ITEMS
# ==========================================================

class PayrollItemViewSet(FacilityScopedViewSet):
    access_grant_module = "hr_payroll_items"
    permission_classes = [IsAuthenticated, HRAccessGrantPermission]

    queryset = PayrollItem.objects.select_related(
        "payroll_run",
        "staff",
        "staff__user",
        "payslip",
    )

    serializer_class = PayrollItemSerializer

    def get_queryset(self):

        queryset = super().get_queryset()

        payroll_run = self.request.query_params.get(
            "payroll_run"
        )

        if payroll_run:
            queryset = queryset.filter(
                payroll_run_id=payroll_run
            )

        return queryset.order_by(
            "staff__user__first_name",
            "staff__user__last_name",
        )


