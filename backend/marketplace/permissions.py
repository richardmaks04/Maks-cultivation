from rest_framework.permissions import BasePermission


class IsListingOwner(BasePermission):
    message = "You can only change your own listings."

    def has_object_permission(self, request, view, obj):
        return obj.owner_id == request.user.id