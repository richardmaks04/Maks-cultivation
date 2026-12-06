from collections.abc import Iterable

from django.db import transaction
from django.db.models import F

from forum.exceptions import (
    CannotUpvoteOwnPostError,
    CommentHasRepliesError,
    InvalidParentCommentError,
    PostHasCommentsError,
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