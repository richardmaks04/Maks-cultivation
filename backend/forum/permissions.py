from rest_framework.permissions import BasePermission


class IsAuthor(BasePermission):
    """Object-level: only the author may change or delete the object.

    Moderators and admins get no exception here. Their tool is hide/unhide.
    """

    message = "Only the author can change this."

    def has_object_permission(self, request, view, obj) -> bool:
        return obj.author_id is not None and obj.author_id == request.user.id