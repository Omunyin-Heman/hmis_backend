from django.db import models
from django.conf import settings

from apps.core.models import TenantModel


# ==========================================================
# 🏢 DEPARTMENT
# ==========================================================

class Department(TenantModel):

    name = models.CharField(
        max_length=100
    )

    description = models.TextField(
        blank=True,
        null=True,
    )

    def __str__(self):
        return self.name

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["facility", "name"],
                name="unique_department_per_facility",
            )
        ]


# ==========================================================
# 👨‍⚕️ STAFF
# ==========================================================

class Staff(TenantModel):

    ROLE_CHOICES = [
        ("DOCTOR", "Doctor"),
        ("NURSE", "Nurse"),
        ("ADMIN", "Admin"),
        ("RECEPTIONIST", "Receptionist"),
        ("NUTRITIONIST", "Nutritionist"),
        ("LAB", "Laboratory Technician"),
        ("PHARMACY", "Pharmacist"),
        ("RADIOGRAPHER", "Radiographer"),
        ("DENTIST", "Dentist"),
        ("OPTOMETRIST", "Optometrist"),
        ("PHYSIOTHERAPIST", "Physiotherapist"),
        ("PSYCHOLOGIST", "Psychologist"),
        ("OCCUPATIONAL_THERAPIST", "Occupational Therapist"),
        ("ORTHOPAEDIC_TRAUMA", "Orthopaedic & Trauma"),
    ]

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
    )

    staff_id = models.CharField(
        max_length=20,
    )

    role = models.CharField(
        max_length=30,
        choices=ROLE_CHOICES,
        default="NURSE",
    )

    specialty = models.CharField(
        max_length=100,
        blank=True,
        null=True,
    )

    department = models.ForeignKey(
        Department,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="staff",
    )

    phone = models.CharField(
        max_length=20,
        blank=True,
        null=True,
    )

    is_active = models.BooleanField(
        default=True,
    )

    date_joined = models.DateTimeField(
        auto_now_add=True,
    )

    def __str__(self):
        return f"{self.staff_id} - {self.role}"

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["facility", "staff_id"],
                name="unique_staff_id_per_facility",
            )
        ]


# ==========================================================
# ⏱ ATTENDANCE
# ==========================================================

class Attendance(TenantModel):

    STATUS_CHOICES = [
        ("PRESENT", "Present"),
        ("ABSENT", "Absent"),
        ("LATE", "Late"),
    ]

    staff = models.ForeignKey(
        Staff,
        on_delete=models.CASCADE,
        related_name="attendance_records",
    )

    date = models.DateField(
        auto_now_add=True,
    )

    check_in = models.DateTimeField(
        null=True,
        blank=True,
    )

    check_out = models.DateTimeField(
        null=True,
        blank=True,
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="PRESENT",
    )

    def __str__(self):
        return f"{self.staff} - {self.date}"

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["facility", "staff", "date"],
                name="unique_staff_attendance_per_day",
            )
        ]


# ==========================================================
# 🏖 LEAVE
# ==========================================================

class Leave(TenantModel):

    LEAVE_TYPES = [
        ("SICK", "Sick Leave"),
        ("ANNUAL", "Annual Leave"),
        ("EMERGENCY", "Emergency Leave"),
    ]

    STATUS = [
        ("PENDING", "Pending"),
        ("APPROVED", "Approved"),
        ("REJECTED", "Rejected"),
    ]

    staff = models.ForeignKey(
        Staff,
        on_delete=models.CASCADE,
        related_name="leave_records",
    )

    leave_type = models.CharField(
        max_length=20,
        choices=LEAVE_TYPES,
    )

    reason = models.TextField()

    start_date = models.DateField()

    end_date = models.DateField()

    status = models.CharField(
        max_length=20,
        choices=STATUS,
        default="PENDING",
    )

    applied_at = models.DateTimeField(
        auto_now_add=True,
    )

    def __str__(self):
        return f"{self.staff} - {self.leave_type}"


# ==========================================================
# 💰 SALARY STRUCTURE
# ==========================================================

class SalaryStructure(TenantModel):

    staff = models.OneToOneField(
        Staff,
        on_delete=models.CASCADE,
        related_name="salary_structure",
    )

    basic_salary = models.DecimalField(
        max_digits=10,
        decimal_places=2,
    )

    house_allowance = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
    )

    medical_allowance = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
    )

    transport_allowance = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
    )

    def total_earnings(self):
        return (
            self.basic_salary
            + self.house_allowance
            + self.medical_allowance
            + self.transport_allowance
        )

    def __str__(self):
        return f"{self.staff} Salary"


# ==========================================================
# 📉 DEDUCTIONS
# ==========================================================

class Deduction(TenantModel):

    DEDUCTION_TYPES = [
        ("TAX", "Tax"),
        ("NHIF", "NHIF"),
        ("NSSF", "NSSF"),
        ("LOAN", "Loan"),
        ("OTHER", "Other"),
    ]

    staff = models.ForeignKey(
        Staff,
        on_delete=models.CASCADE,
        related_name="deductions",
    )

    deduction_type = models.CharField(
        max_length=20,
        choices=DEDUCTION_TYPES,
    )

    amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
    )

    description = models.CharField(
        max_length=255,
        blank=True,
        null=True,
    )

    is_active = models.BooleanField(
        default=True,
    )

    def __str__(self):
        return f"{self.staff} - {self.deduction_type}"


# ==========================================================
# 🧾 PAYSLIP
# ==========================================================

class Payslip(TenantModel):

    STATUS_CHOICES = [
        ("DRAFT", "Draft"),
        ("PAID", "Paid"),
    ]

    staff = models.ForeignKey(
        Staff,
        on_delete=models.CASCADE,
        related_name="payslips",
    )

    month = models.PositiveIntegerField()

    year = models.PositiveIntegerField()

    basic_salary = models.DecimalField(
        max_digits=10,
        decimal_places=2,
    )

    allowances = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
    )

    deductions = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
    )

    net_salary = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="DRAFT",
    )

    generated_at = models.DateTimeField(
        auto_now_add=True,
    )

    def calculate_net_salary(self):
        self.net_salary = (
            self.basic_salary
            + self.allowances
            - self.deductions
        )

    def __str__(self):
        return f"{self.staff} - {self.month}/{self.year}"

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=[
                    "facility",
                    "staff",
                    "month",
                    "year",
                ],
                name="unique_staff_payslip_period",
            )
        ]


# ==========================================================
# 💰 PAYROLL RUN
# ==========================================================

class PayrollRun(TenantModel):

    STATUS_CHOICES = [
        ("DRAFT", "Draft"),
        ("PROCESSING", "Processing"),
        ("APPROVED", "Approved"),
        ("PAID", "Paid"),
        ("CANCELLED", "Cancelled"),
    ]

    month = models.PositiveIntegerField()

    year = models.PositiveIntegerField()

    reference = models.CharField(
        max_length=50,
        blank=True,
        null=True,
    )

    total_employees = models.PositiveIntegerField(
        default=0,
    )

    gross_payroll = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
    )

    total_deductions = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
    )

    net_payroll = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="DRAFT",
    )

    generated_at = models.DateTimeField(
        auto_now_add=True,
    )

    approved_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    paid_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    def __str__(self):
        return f"Payroll {self.month}/{self.year}"

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=[
                    "facility",
                    "month",
                    "year",
                ],
                name="unique_payroll_run_period",
            )
        ]


# ==========================================================
# 📋 PAYROLL RUN ITEM
# ==========================================================

class PayrollItem(TenantModel):

    PAYMENT_STATUS_CHOICES = [
        ("PENDING", "Pending"),
        ("PAID", "Paid"),
    ]

    payroll_run = models.ForeignKey(
        PayrollRun,
        on_delete=models.CASCADE,
        related_name="items",
    )

    staff = models.ForeignKey(
        Staff,
        on_delete=models.CASCADE,
        related_name="payroll_items",
    )

    basic_salary = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
    )

    house_allowance = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
    )

    medical_allowance = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
    )

    transport_allowance = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
    )

    gross_salary = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
    )

    deductions = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
    )

    net_salary = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
    )

    payslip = models.OneToOneField(
        Payslip,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="payroll_item",
    )

    payment_status = models.CharField(
        max_length=20,
        choices=PAYMENT_STATUS_CHOICES,
        default="PENDING",
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    def calculate_totals(self):

        self.gross_salary = (
            self.basic_salary
            + self.house_allowance
            + self.medical_allowance
            + self.transport_allowance
        )

        self.net_salary = (
            self.gross_salary
            - self.deductions
        )

    def __str__(self):
        return f"{self.staff} - {self.payroll_run}"

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=[
                    "facility",
                    "payroll_run",
                    "staff",
                ],
                name="unique_staff_payroll_run",
            )
        ]