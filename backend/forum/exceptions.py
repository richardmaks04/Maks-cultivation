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


class CommentHasRepliesError(APIException):
    """An author tried to delete a comment that other users have replied to."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = (
        "This comment has replies from other users, so it cannot be deleted. "
        "You can edit it instead."
    )
    default_code = "comment_has_replies"


class InvalidParentCommentError(APIException):
    """The parent of a new reply is unknown, hidden, on another post, or a reply."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Parent comment not found on this post."
    default_code = "invalid_parent_comment"


class CannotUpvoteOwnPostError(APIException):
    """A user tried to upvote their own post."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "You cannot upvote your own post."
    default_code = "cannot_upvote_own_post"

class PostAlreadyHiddenError(APIException):
    """A moderator tried to hide a post that is already hidden."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = "This post is already hidden."
    default_code = "post_already_hidden"


class PostNotHiddenError(APIException):
    """A moderator tried to unhide a post that is not hidden."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = "This post is not hidden."
    default_code = "post_not_hidden"


class CommentAlreadyHiddenError(APIException):
    """A moderator tried to hide a comment that is already hidden."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = "This comment is already hidden."
    default_code = "comment_already_hidden"


class CommentNotHiddenError(APIException):
    """A moderator tried to unhide a comment that is not hidden."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = "This comment is not hidden."
    default_code = "comment_not_hidden"