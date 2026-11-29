from rest_framework import status
from rest_framework.exceptions import APIException


class PostHasCommentsError(APIException):
    """An author tried to delete a post that other users have commented on."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = (
        "This post has comments from other users, so it cannot be deleted. "
        "You can edit it instead."
    )
    default_code = "post_has_comments"