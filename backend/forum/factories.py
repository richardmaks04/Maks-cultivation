"""Small helpers for creating test data. Used by the forum API tests."""

from django.contrib.auth import get_user_model

from forum.models import Comment, Post, Tag

User = get_user_model()
PASSWORD = "StrongPass123!"


def set_status(user, status, display_name=None):
    profile = user.profile
    profile.approval_status = status
    if display_name is not None:
        profile.display_name = display_name
    profile.save()
    return user


def make_user(email="farmer@example.com", status="approved", display_name=None):
    user = User.objects.create_user(email=email, password=PASSWORD)
    return set_status(user, status, display_name)


def make_superuser(email="admin@example.com"):
    user = User.objects.create_superuser(email=email, password=PASSWORD)
    return set_status(user, "approved")


def make_post(author, tags=(), **kwargs):
    defaults = {
        "post_type": "question",
        "title": "When to plant maize?",
        "body": "Is it too late to plant in August?",
    }
    defaults.update(kwargs)
    post = Post.objects.create(author=author, **defaults)
    for name in tags:
        post.tags.add(Tag.objects.get_or_create(name=name)[0])
    return post


def make_comment(post, author, body="A comment", parent=None, **kwargs):
    return Comment.objects.create(
        post=post, author=author, body=body, parent=parent, **kwargs
    )