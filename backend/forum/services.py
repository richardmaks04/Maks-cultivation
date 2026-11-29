from collections.abc import Iterable

from django.db import transaction

from forum.exceptions import PostHasCommentsError
from forum.models import Post, Tag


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