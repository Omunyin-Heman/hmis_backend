from django.contrib import admin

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


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ("id", "name")
    search_fields = ("name",)


@admin.register(Staff)
class StaffAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "user",
        "staff_id",
        "role",
        "department",
        "is_active",
    )
    list_filter = (
        "role",
        "department",
        "is_active",
    )
    search_fields = (
        "staff_id",
        "user__email",
        "user__first_name",
        "user__last_name",
    )


@admin.register(Attendance)
class AttendanceAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "staff",
        "date",
        "status",
        "check_in",
        "check_out",
    )
    list_filter = (
        "status",
        "date",
    )


@admin.register(Leave)
class LeaveAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "staff",
        "leave_type",
        "status",
        "start_date",
        "end_date",
    )
    list_filter = (
        "status",
        "leave_type",
    )


@admin.register(SalaryStructure)
class SalaryAdmin(admin.ModelAdmin):
    list_display = (
        "staff",
        "basic_salary",
    )


@admin.register(Deduction)
class DeductionAdmin(admin.ModelAdmin):
    list_display = (
        "staff",
        "deduction_type",
        "amount",
        "is_active",
    )
    list_filter = (
        "deduction_type",
        "is_active",
    )


@admin.register(Payslip)
class PayslipAdmin(admin.ModelAdmin):
    list_display = (
        "staff",
        "month",
        "year",
        "net_salary",
        "status",
    )
    list_filter = (
        "status",
        "month",
        "year",
    )

# ==========================================================
# PAYROLL RUN
# ==========================================================

@admin.register(PayrollRun)
class PayrollRunAdmin(admin.ModelAdmin):

    list_display = (
        "id",
        "reference",
        "month",
        "year",
        "total_employees",
        "gross_payroll",
        "total_deductions",
        "net_payroll",
        "status",
        "generated_at",
    )

    list_filter = (
        "status",
        "month",
        "year",
    )

    search_fields = (
        "reference",
    )

    readonly_fields = (
        "total_employees",
        "gross_payroll",
        "total_deductions",
        "net_payroll",
        "generated_at",
        "approved_at",
        "paid_at",
    )


# ==========================================================
# PAYROLL ITEMS
# ==========================================================

@admin.register(PayrollItem)
class PayrollItemAdmin(admin.ModelAdmin):

    list_display = (
        "id",
        "payroll_run",
        "staff",
        "basic_salary",
        "gross_salary",
        "deductions",
        "net_salary",
        "payment_status",
        "created_at",
    )

    list_filter = (
        "payment_status",
    )

    search_fields = (
        "staff__staff_id",
        "staff__user__email",
        "staff__user__first_name",
        "staff__user__last_name",
        "payroll_run__reference",
    )

    readonly_fields = (
        "gross_salary",
        "net_salary",
        "created_at",
    )