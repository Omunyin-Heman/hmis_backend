from rest_framework.permissions import IsAuthenticated


class IsAIUser(IsAuthenticated):
    """
    Every authenticated staff member
    can use AI.
    """

    pass