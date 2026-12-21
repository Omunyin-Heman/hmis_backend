"""
Central catalogue of assignable HMIS user permissions.

A grant is an additional authorization requirement, never a replacement
for existing role, facility, ownership, or workflow restrictions.
"""

ACCESS_CATALOGUE = {
    "access_control": {
        "label": "Access Control",
        "actions": {
            "manage": "Manage user access rights",
        },
    },
    "patients": {
        "label": "Patients",
        "actions": {
            "view": "View patients",
            "create": "Register patients",
            "update": "Update patient records",
            "discover": "Search network patient identities",
        },
    },
    "hr_staff": {
        "label": "HR - Staff",
        "actions": {
            "view": "View staff",
            "create": "Create staff records",
            "update": "Update staff records",
            "delete": "Delete staff records",
            "onboard": "Onboard staff and system users",
        },
    },
    "hr_departments": {
        "label": "HR - Departments",
        "actions": {
            "view": "View departments",
            "create": "Create departments",
            "update": "Update departments",
            "delete": "Delete departments",
        },
    },
    "hr_attendance": {
        "label": "HR - Attendance",
        "actions": {
            "view": "View attendance",
            "create": "Record attendance",
            "update": "Update attendance",
            "delete": "Delete attendance",
        },
    },
    "hr_leave": {
        "label": "HR - Leave",
        "actions": {
            "view": "View leave records",
            "create": "Create leave requests",
            "update": "Update leave records",
            "delete": "Delete leave records",
        },
    },
    "hr_salary": {
        "label": "HR - Salary Structures",
        "actions": {
            "view": "View salary structures",
            "create": "Create salary structures",
            "update": "Update salary structures",
            "delete": "Delete salary structures",
        },
    },
    "hr_deductions": {
        "label": "HR - Deductions",
        "actions": {
            "view": "View deductions",
            "create": "Create deductions",
            "update": "Update deductions",
            "delete": "Delete deductions",
        },
    },
    "hr_payslips": {
        "label": "HR - Payslips",
        "actions": {
            "view": "View payslips",
            "create": "Create payslips",
            "update": "Update payslips",
            "delete": "Delete payslips",
        },
    },
    "hr_payroll": {
        "label": "HR - Payroll",
        "actions": {
            "view": "View payroll",
            "create": "Create payroll runs",
            "update": "Update payroll runs",
            "delete": "Delete payroll runs",
            "generate": "Generate payroll",
            "approve": "Approve payroll",
            "mark_paid": "Mark payroll as paid",
            "cancel": "Cancel payroll",
        },
    },
    "hr_payroll_items": {
        "label": "HR - Payroll Items",
        "actions": {
            "view": "View payroll items",
            "create": "Create payroll items",
            "update": "Update payroll items",
            "delete": "Delete payroll items",
        },
    },
    "clinical_encounters": {
        "label": "Clinical - Encounters",
        "actions": {
            "view": "View encounters",
            "create": "Create encounters",
            "close": "Close encounters",
            "assign_doctor": "Assign doctors",
            "set_payer": "Set encounter payer",
        },
    },
    "clinical_diagnoses": {
        "label": "Clinical - Diagnoses",
        "actions": {
            "view": "View diagnoses",
            "create": "Create diagnoses",
            "update": "Update diagnoses",
        },
    },
    "clinical_treatments": {
        "label": "Clinical - Treatments",
        "actions": {
            "view": "View treatments",
            "create": "Create treatments",
        },
    },
    "clinical_notes": {
        "label": "Clinical - Notes",
        "actions": {
            "view": "View clinical notes",
            "create": "Create clinical notes",
            "update": "Update clinical notes",
        },
    },
    "clinical_vitals": {
        "label": "Clinical - Vitals",
        "actions": {
            "view": "View vital signs",
            "create": "Record vital signs",
        },
    },
    "clinical_prescriptions": {
        "label": "Clinical - Prescriptions",
        "actions": {
            "view": "View prescriptions",
            "create": "Create prescriptions",
        },
    },
    "clinical_procedures": {
        "label": "Clinical - Procedures",
        "actions": {
            "create": "Record procedures",
        },
    },
    "clinical_referrals": {
        "label": "Clinical - Referrals",
        "actions": {
            "create": "Create referrals",
        },
    },
    "clinical_admissions": {
        "label": "Clinical - Admissions",
        "actions": {
            "view": "View admissions",
            "create": "Submit admission requests",
            "update": "Update permitted admission details",
            "review": "Review and approve admission requests",
            "allocate_bed": "Allocate and reserve admission beds",
            "confirm_placement": "Confirm patient arrival and bed placement",
            "admit": "Admit patients (legacy workflow)",
            "discharge": "Discharge patients",
            "cancel": "Cancel admission requests",
        },
    },
    "clinical_wards": {
        "label": "Clinical - Wards",
        "actions": {
            "view": "View wards",
            "create": "Create wards",
            "update": "Update wards",
        },
    },
    "clinical_beds": {
        "label": "Clinical - Beds",
        "actions": {
            "view": "View beds",
            "create": "Create beds",
            "update": "Update beds",
            "assign": "Assign beds",
            "transfer": "Transfer patients between beds",
        },
    },
    "clinical_nursing": {
        "label": "Clinical - Nursing",
        "actions": {
            "view": "View nursing records",
            "create": "Create nursing records",
            "update": "Update nursing records",
        },
    },
    "clinical_mar": {
        "label": "Clinical - Medication Administration",
        "actions": {
            "view": "View medication administration records",
            "administer": "Administer medication",
            "missed": "Record missed medication",
            "refused": "Record refused medication",
            "held": "Record held medication",
        },
    },
    "clinical_orders": {
        "label": "Clinical - Orders",
        "actions": {
            "view": "View clinical orders",
            "create": "Create clinical orders",
            "update": "Update clinical orders",
        },
    },
    "clinical_discharge": {
        "label": "Clinical - Discharge Planning",
        "actions": {
            "view": "View discharge plans",
            "create": "Create discharge plans",
            "update": "Update discharge plans",
        },
    },
    "clinical_nutrition": {
        "label": "Clinical - Nutrition",
        "actions": {
            "view": "View nutrition records",
            "create": "Create nutrition records",
            "update": "Update nutrition records",
        },
    },
    "clinical_kitchen": {
        "label": "Clinical - Kitchen Operations",
        "actions": {
            "view": "View kitchen production and meal tickets",
            "create": "Create kitchen production and meal tickets",
            "update": "Update meal preparation and delivery",
        },
    },
    "clinical_immunization": {
        "label": "Clinical - Immunization",
        "actions": {
            "create": "Record immunizations",
        },
    },
    "clinical_attachments": {
        "label": "Clinical - Attachments",
        "actions": {
            "view": "View clinical attachments",
            "create": "Upload clinical attachments",
        },
    },
    "clinical_followups": {
        "label": "Clinical - Follow-ups",
        "actions": {
            "view": "View follow-ups",
            "create": "Create follow-ups",
        },
    },
}

def is_valid_access_permission(module, action):
    module_definition = ACCESS_CATALOGUE.get(module)
    return bool(
        module_definition
        and action in module_definition["actions"]
    )

def get_access_catalogue():
    return [
        {
            "module": module,
            "label": definition["label"],
            "actions": [
                {"action": action, "label": label}
                for action, label in definition["actions"].items()
            ],
        }
        for module, definition in ACCESS_CATALOGUE.items()
    ]
