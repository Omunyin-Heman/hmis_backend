from apps.hr.models import Staff


def is_eligible_nurse(user, facility_id):
    """
    Return True only when the user is active and has an active
    HR nursing record belonging to the specified facility.
    """
    if (
        not user
        or not getattr(user, "is_authenticated", False)
        or not getattr(user, "is_active", False)
        or not facility_id
        or getattr(user, "facility_id", None) != facility_id
    ):
        return False

    return Staff.objects.filter(
        user_id=user.pk,
        facility_id=facility_id,
        role="NURSE",
        is_active=True,
        user__is_active=True,
        user__facility_id=facility_id,
    ).exists()


def require_eligible_nurse(user, facility_id):
    """
    Raise ValueError when a user is not an eligible nurse
    for the specified facility.
    """
    if not is_eligible_nurse(user, facility_id):
        raise ValueError(
            "An active nurse registered at this facility is required."
        )
