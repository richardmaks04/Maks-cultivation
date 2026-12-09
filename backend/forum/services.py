from collections.abc import Iterable

from django.db import transaction
from django.db.models import F
from django.http import Http404
from django.utils import timezone

from forum.exceptions import (
    CannotUpvoteOwnPostError,
    CommentAlreadyHiddenError,
    CommentHasRepliesError,
    CommentNotHiddenError,
    InvalidParentCommentError,
    PostAlreadyHiddenError,
    PostHasCommentsError,
    PostNotHiddenError,
)
from forum.models import Comment, Post, Tag, Vote


# --- Posts -------------------------------------------------------------------


def get_or_create_tags(names: Iterable[str]) -> list[Tag]:
    """Return Tag rows for the given names, creating any that are missing.

    Names go through Tag.normalize_name, so "Maize" and " maize " resolve
    to the same tag.
    """
    tags: list[Tag] = []
    for name in names:
        tag, _ = Tag.objects.get_or_create(name=Tag.normalize_name(name))
        tags.append(tag)
    return tags


@transaction.atomic
def create_post(
    *,
    author,
    post_type: str,
    title: str,
    body: str,
    tags: Iterable[str] = (),
) -> Post:
    """Create a post for ``author`` and attach its tags."""
    post = Post.objects.create(
        author=author, post_type=post_type, title=title, body=body
    )
    post.tags.set(get_or_create_tags(tags))
    return post


@transaction.atomic
def update_post(
    *,
    post: Post,
    title: str | None = None,
    body: str | None = None,
    tags: Iterable[str] | None = None,
) -> Post:
    """Update a post. Arguments left as None are not changed.

    post_type is deliberately not updatable.
    """
    if title is not None:
        post.title = title
    if body is not None:
        post.body = body
    post.save()
    if tags is not None:
        post.tags.set(get_or_create_tags(tags))
    return post


@transaction.atomic
def delete_post(*, post: Post, actor) -> None:
    """Permanently delete ``post`` on behalf of ``actor`` (its author).

    Refused with PostHasCommentsError (409) if any user other than ``actor``
    has commented. That includes hidden comments and comments whose author
    account was deleted. The comments and votes of an allowed delete go with it.
    """
    # Lock the row so a comment being added right now has to wait for us.
    locked = Post.objects.select_for_update().get(pk=post.pk)
    if locked.comments.exclude(author=actor).exists():
        raise PostHasCommentsError()
    locked.delete()


# --- Comments ----------------------------------------------------------------


@transaction.atomic
def create_comment(
    *,
    post: Post,
    author,
    body: str,
    parent_id: int | None = None,
) -> Comment:
    """Add a comment to ``post``, or a reply when ``parent_id`` is given.

    Replies are one level deep. The parent must be a visible, top-level
    comment on the same post; otherwise InvalidParentCommentError (400).
    """
    parent = None
    if parent_id is not None:
        parent = Comment.objects.filter(
            pk=parent_id, post=post, is_hidden=False
        ).first()
        if parent is None:
            raise InvalidParentCommentError()
        if parent.parent_id is not None:
            raise InvalidParentCommentError(
                "You can only reply to top-level comments."
            )
    return Comment.objects.create(post=post, author=author, body=body, parent=parent)


@transaction.atomic
def update_comment(*, comment: Comment, body: str) -> Comment:
    """Change a comment's body. Nothing else about a comment can be edited."""
    comment.body = body
    comment.save(update_fields=["body", "updated_at"])
    return comment


@transaction.atomic
def delete_comment(*, comment: Comment, actor) -> None:
    """Permanently delete ``comment`` on behalf of ``actor`` (its author).

    Refused with CommentHasRepliesError (409) if any user other than ``actor``
    has replied. That includes hidden replies and replies whose author account
    was deleted. The author's own replies go with the comment.
    """
    # Lock the row so a reply being added right now has to wait for us.
    locked = Comment.objects.select_for_update().get(pk=comment.pk)
    if locked.replies.exclude(author=actor).exists():
        raise CommentHasRepliesError()
    locked.delete()


# --- Upvotes -----------------------------------------------------------------


@transaction.atomic
def toggle_upvote(*, post: Post, user) -> tuple[bool, int]:
    """Upvote ``post`` for ``user``, or remove the upvote if one exists.

    Returns ``(upvoted, upvotes)``: whether the user now has an upvote on the
    post, and the post's new counter value. Users cannot upvote their own post
    (CannotUpvoteOwnPostError, 400).

    The post row is locked so two quick taps are handled one after the other,
    and the counter is changed with F() so it is never read-modify-written.
    """
    locked = Post.objects.select_for_update().get(pk=post.pk)
    if locked.author_id == user.id:
        raise CannotUpvoteOwnPostError()

    vote = Vote.objects.filter(user=user, post=locked).first()
    if vote is not None:
        vote.delete()
        Post.objects.filter(pk=locked.pk).update(upvotes=F("upvotes") - 1)
        upvoted = False
    else:
        Vote.objects.create(user=user, post=locked)
        Post.objects.filter(pk=locked.pk).update(upvotes=F("upvotes") + 1)
        upvoted = True

    locked.refresh_from_db(fields=["upvotes"])
    return upvoted, locked.upvotes

# --- Moderation --------------------------------------------------------------
#
# Hide and unhide are conditional updates: the UPDATE only matches a row that is
# still in the expected state, and we check how many rows changed. Two moderators
# acting at once cannot both succeed or overwrite each other's audit fields, and
# an in-memory copy of the object is never trusted.


def _mark_hidden(model, pk: int, moderator, reason: str) -> bool:
    """Hide the row if it is currently visible. Returns whether it changed."""
    changed = model.objects.filter(pk=pk, is_hidden=False).update(
        is_hidden=True,
        hidden_at=timezone.now(),
        hidden_by=moderator,
        hidden_reason=reason,
    )
    return changed == 1


def _mark_visible(model, pk: int) -> bool:
    """Unhide the row if it is currently hidden. Returns whether it changed."""
    changed = model.objects.filter(pk=pk, is_hidden=True).update(
        is_hidden=False,
        hidden_at=None,
        hidden_by=None,
        hidden_reason="",
    )
    return changed == 1


def _raise_unchanged(model, pk: int, state_error: type[Exception]) -> None:
    """Explain why a conditional update changed nothing."""
    if not model.objects.filter(pk=pk).exists():
        raise Http404
    raise state_error()


def hide_post(*, post: Post, moderator, reason: str = "") -> Post:
    """Hide ``post``. PostAlreadyHiddenError (409) if it is already hidden.

    Raises Http404 if the post no longer exists. updated_at is not changed.
    """
    if not _mark_hidden(Post, post.pk, moderator, reason):
        _raise_unchanged(Post, post.pk, PostAlreadyHiddenError)
    post.refresh_from_db()
    return post


def unhide_post(*, post: Post) -> Post:
    """Unhide ``post`` and clear its audit fields. PostNotHiddenError (409) if visible."""
    if not _mark_visible(Post, post.pk):
        _raise_unchanged(Post, post.pk, PostNotHiddenError)
    post.refresh_from_db()
    return post


def hide_comment(*, comment: Comment, moderator, reason: str = "") -> Comment:
    """Hide ``comment``. CommentAlreadyHiddenError (409) if it is already hidden."""
    if not _mark_hidden(Comment, comment.pk, moderator, reason):
        _raise_unchanged(Comment, comment.pk, CommentAlreadyHiddenError)
    comment.refresh_from_db()
    return comment


def unhide_comment(*, comment: Comment) -> Comment:
    """Unhide ``comment``. CommentNotHiddenError (409) if it is visible."""
    if not _mark_visible(Comment, comment.pk):
        _raise_unchanged(Comment, comment.pk, CommentNotHiddenError)
    comment.refresh_from_db()
    return comment