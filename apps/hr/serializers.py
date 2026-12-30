from rest_framework import serializers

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


class DepartmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Department
        fields = "__all__"
        read_only_fields = ("facility",)


class StaffSerializer(serializers.ModelSerializer):
    class Meta:
        model = Staff
        fields = "__all__"
        read_only_fields = (
            "facility",
            "user",
            "is_active",
            "date_joined",
        )
        validators = []

    def _get_validation_facility(self):
        if self.instance is not None:
            return self.instance.facility

        request = self.context.get("request")
        return getattr(getattr(request, "user", None), "facility", None)

    def validate_department(self, value):
        if value is None:
            return value

        facility = self._get_validation_facility()

        if facility is None:
            raise serializers.ValidationError(
                "Your user account is not assigned to a facility."
            )

        if value.facility_id != facility.id:
            raise serializers.ValidationError(
                "The selected department does not belong to this facility."
            )

        return value

    def validate_staff_id(self, value):
        facility = self._get_validation_facility()

        if facility is None:
            raise serializers.ValidationError(
                "Your user account is not assigned to a facility."
            )

        queryset = Staff.objects.filter(
            facility=facility,
            staff_id=value,
        )

        if self.instance is not None:
            queryset = queryset.exclude(pk=self.instance.pk)

        if queryset.exists():
            raise serializers.ValidationError(
                "This staff ID already exists in this facility."
            )

        return value


class StaffOnboardingSerializer(serializers.Serializer):
    email = serializers.EmailField()
    first_name = serializers.CharField(max_length=150)
    last_name = serializers.CharField(max_length=150)
    password = serializers.CharField(
        write_only=True,
        min_length=8,
        style={"input_type": "password"},
    )
    user_role = serializers.ChoiceField(
        choices=[
            ("admin", "Admin"),
            ("doctor", "Doctor"),
            ("nurse", "Nurse"),
            ("lab", "Lab"),
            ("pharmacy", "Pharmacy"),
            ("finance", "Finance"),
            ("claims", "Claims"),
            ("radiology", "Radiology"),
        ]
    )
    staff_id = serializers.CharField(max_length=20)
    professional_role = serializers.ChoiceField(
        choices=Staff.ROLE_CHOICES
    )
    department = serializers.PrimaryKeyRelatedField(
        queryset=Department.objects.all(),
        allow_null=True,
        required=False,
    )
    phone = serializers.CharField(
        max_length=20,
        allow_blank=True,
        required=False,
    )
    is_active = serializers.BooleanField(default=True)

    def validate_email(self, value):
        from django.contrib.auth import get_user_model

        User = get_user_model()

        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError(
                "A user with this email already exists."
            )

        return value.lower()

    def validate(self, attrs):
        request = self.context["request"]
        facility = getattr(request.user, "facility", None)

        if facility is None:
            raise serializers.ValidationError(
                "Your user account is not assigned to a facility."
            )

        department = attrs.get("department")

        if department is not None and department.facility_id != facility.id:
            raise serializers.ValidationError(
                {
                    "department": (
                        "The selected department does not belong "
                        "to your facility."
                    )
                }
            )

        if Staff.objects.filter(
            facility=facility,
            staff_id=attrs["staff_id"],
        ).exists():
            raise serializers.ValidationError(
                {
                    "staff_id": (
                        "This staff ID already exists in your facility."
                    )
                }
            )

        return attrs


class AttendanceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Attendance
        fields = "__all__"
        read_only_fields = ("facility",)


    def validate_staff(self, value):
        request = self.context["request"]
        facility = getattr(request.user, "facility", None)

        if facility is None:
            raise serializers.ValidationError(
                "Your user account is not assigned to a facility."
            )

        if value.facility_id != facility.id:
            raise serializers.ValidationError(
                "The selected staff member does not belong to your facility."
            )

        return value

class LeaveSerializer(serializers.ModelSerializer):
    class Meta:
        model = Leave
        fields = "__all__"
        read_only_fields = ("facility",)

    def validate_staff(self, value):
        request = self.context["request"]
        facility = getattr(request.user, "facility", None)

        if facility is None:
            raise serializers.ValidationError(
                "Your user account is not assigned to a facility."
            )

        if value.facility_id != facility.id:
            raise serializers.ValidationError(
                "The selected staff member does not belong to your facility."
            )

        return value

    def validate(self, attrs):
        start_date = attrs.get("start_date")
        end_date = attrs.get("end_date")

        if start_date and end_date and start_date > end_date:
            raise serializers.ValidationError(
                {
                    "end_date": (
                        "Leave end date cannot be earlier than "
                        "the start date."
                    )
                }
            )

        return attrs

# ==========================================================
# SALARY STRUCTURE
# ==========================================================

class SalaryStructureSerializer(serializers.ModelSerializer):
    total_earnings = serializers.SerializerMethodField()

    class Meta:
        model = SalaryStructure
        fields = "__all__"
        read_only_fields = (
            "facility",
            "total_earnings",
        )

    def get_total_earnings(self, obj):
        return obj.total_earnings()

    def validate_staff(self, value):
        request = self.context["request"]
        facility = getattr(request.user, "facility", None)

        if facility is None:
            raise serializers.ValidationError(
                "Your user account is not assigned to a facility."
            )

        if value.facility_id != facility.id:
            raise serializers.ValidationError(
                "The selected staff member does not belong to your facility."
            )

        return value

# ==========================================================
# DEDUCTION
# ==========================================================

class DeductionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Deduction
        fields = "__all__"
        read_only_fields = ("facility",)


    def validate_staff(self, value):
        request = self.context["request"]
        facility = getattr(request.user, "facility", None)

        if facility is None:
            raise serializers.ValidationError(
                "Your user account is not assigned to a facility."
            )

        if value.facility_id != facility.id:
            raise serializers.ValidationError(
                "The selected staff member does not belong to your facility."
            )

        return value

# ==========================================================
# PAYSLIP
# ==========================================================

class PayslipSerializer(serializers.ModelSerializer):
    staff_name = serializers.SerializerMethodField()

    class Meta:
        model = Payslip
        fields = "__all__"
        read_only_fields = (
            "facility",
            "net_salary",
            "generated_at",
        )

    def get_staff_name(self, obj):
        if obj.staff and obj.staff.user:
            full_name = obj.staff.user.get_full_name()

            if full_name:
                return full_name

            return obj.staff.user.email

        return None

    def validate_staff(self, value):
        request = self.context["request"]
        facility = getattr(request.user, "facility", None)

        if facility is None:
            raise serializers.ValidationError(
                "Your user account is not assigned to a facility."
            )

        if value.facility_id != facility.id:
            raise serializers.ValidationError(
                "The selected staff member does not belong to your facility."
            )

        return value

    def create(self, validated_data):
        payslip = Payslip(**validated_data)

        payslip.calculate_net_salary()

        payslip.save()

        return payslip

    def update(self, instance, validated_data):
        for attr, value in validated_data.items():
            setattr(instance, attr, value)

        instance.calculate_net_salary()

        instance.save()

        return instance

# ==========================================================
# PAYROLL RUN
# ==========================================================

class PayrollRunSerializer(serializers.ModelSerializer):

    class Meta:
        model = PayrollRun
        fields = "__all__"

        read_only_fields = (
            "facility",
            "reference",
            "total_employees",
            "gross_payroll",
            "total_deductions",
            "net_payroll",
            "generated_at",
            "approved_at",
            "paid_at",
        )


# ==========================================================
# PAYROLL ITEM
# ==========================================================

class PayrollItemSerializer(serializers.ModelSerializer):

    staff_name = serializers.SerializerMethodField()

    class Meta:
        model = PayrollItem
        fields = "__all__"

        read_only_fields = (
            "facility",
            "gross_salary",
            "net_salary",
            "created_at",
        )

    def get_staff_name(self, obj):

        if obj.staff and obj.staff.user:

            full_name = obj.staff.user.get_full_name()

            if full_name:
                return full_name

            return obj.staff.user.email

        return None

    def validate_staff(self, value):
        request = self.context["request"]
        facility = getattr(request.user, "facility", None)

        if facility is None:
            raise serializers.ValidationError(
                "Your user account is not assigned to a facility."
            )

        if value.facility_id != facility.id:
            raise serializers.ValidationError(
                "The selected staff member does not belong to your facility."
            )

        return value

    def validate_payroll_run(self, value):
        request = self.context["request"]
        facility = getattr(request.user, "facility", None)

        if facility is None:
            raise serializers.ValidationError(
                "Your user account is not assigned to a facility."
            )

        if value.facility_id != facility.id:
            raise serializers.ValidationError(
                "The selected payroll run does not belong to your facility."
            )

        return value

    def validate_payslip(self, value):
        request = self.context["request"]
        facility = getattr(request.user, "facility", None)

        if facility is None:
            raise serializers.ValidationError(
                "Your user account is not assigned to a facility."
            )

        if value.facility_id != facility.id:
            raise serializers.ValidationError(
                "The selected payslip does not belong to your facility."
            )

        return value

    def validate(self, attrs):
        staff = attrs.get("staff")
        payroll_run = attrs.get("payroll_run")
        payslip = attrs.get("payslip")

        if staff and payroll_run:
            if staff.facility_id != payroll_run.facility_id:
                raise serializers.ValidationError(
                    "Staff member and payroll run must belong to the same facility."
                )

        if staff and payslip:
            if payslip.staff_id != staff.id:
                raise serializers.ValidationError(
                    "The selected payslip must belong to the selected staff member."
                )

        if payroll_run and payslip:
            if payslip.facility_id != payroll_run.facility_id:
                raise serializers.ValidationError(
                    "Payslip and payroll run must belong to the same facility."
                )

        return attrs




