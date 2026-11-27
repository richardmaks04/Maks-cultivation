from rest_framework.permissions import BasePermission

from .models import Profile


class IsApproved(BasePermission):
    """Only logged-in users whose account an admin has approved."""

    message = "Your account is awaiting approval."

    def has_permission(self, request, view):
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and user.profile.approval_status == Profile.ApprovalStatus.APPROVED
        )


class IsModerator(BasePermission):
    """Staff or superusers only."""

    def has_permission(self, request, view):
        user = request.user
        return bool(
            user and user.is_authenticated and (user.is_staff or user.is_superuser)
        )