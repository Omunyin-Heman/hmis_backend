from rest_framework.routers import DefaultRouter

from .views import (
    DepartmentViewSet,
    StaffViewSet,
    AttendanceViewSet,
    LeaveViewSet,
    SalaryStructureViewSet,
    DeductionViewSet,
    PayslipViewSet,
    PayrollRunViewSet,
    PayrollItemViewSet,
)


router = DefaultRouter()


# ==========================================================
# 🏢 HR
# ==========================================================

router.register(
    "departments",
    DepartmentViewSet,
)

router.register(
    "staff",
    StaffViewSet,
)

router.register(
    "attendance",
    AttendanceViewSet,
)

router.register(
    "leaves",
    LeaveViewSet,
)


# ==========================================================
# 💰 PAYROLL
# ==========================================================

router.register(
    "salary-structures",
    SalaryStructureViewSet,
)

router.register(
    "deductions",
    DeductionViewSet,
)

router.register(
    "payslips",
    PayslipViewSet,
)

router.register(
    "payroll-runs",
    PayrollRunViewSet,
)

router.register(
    "payroll-items",
    PayrollItemViewSet,
)


urlpatterns = router.urls