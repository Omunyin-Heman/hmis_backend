from django.db import transaction
from apps.hr.models import Staff, SalaryStructure, Deduction, Payslip


class PayrollService:

    @staticmethod
    @transaction.atomic
    def generate_payslip(staff, month, year):
        try:
            salary = SalaryStructure.objects.get(staff=staff)
        except SalaryStructure.DoesNotExist:
            raise Exception("Salary structure not defined")

        deductions_qs = Deduction.objects.filter(staff=staff, is_active=True)

        total_deductions = sum(d.amount for d in deductions_qs)

        allowances = (
            salary.house_allowance
            + salary.medical_allowance
            + salary.transport_allowance
        )

        payslip = Payslip.objects.create(
            staff=staff,
            month=month,
            year=year,
            basic_salary=salary.basic_salary,
            allowances=allowances,
            deductions=total_deductions,
        )

        payslip.calculate_net_salary()
        payslip.save()

        return payslip

    @staticmethod
    def generate_bulk(month, year):
        staffs = Staff.objects.filter(is_active=True)

        results = []

        for staff in staffs:
            try:
                payslip = PayrollService.generate_payslip(staff, month, year)
                results.append(payslip)
            except Exception:
                continue

        return results