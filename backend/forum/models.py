from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

HIDDEN_REASON_MAX_LENGTH = 200


def _hidden_state_condition() -> Q:
    """A row is either visible with no moderation data, or hidden with a hidden_at.

    hidden_by may be empty on a hidden row (the moderator's account can be
    deleted) and so may hidden_reason (the reason is optional).
    """
    visible = Q(
        is_hidden=False,
        hidden_at__isnull=True,
        hidden_by__isnull=True,
        hidden_reason="",
    )
    hidden = Q(is_hidden=True, hidden_at__isnull=False)
    return visible | hidden


def _normalize_hidden_state(obj) -> None:
    """Keep the moderation fields consistent whenever an instance is saved.

    The database enforces the same rule with a CheckConstraint. This keeps a
    plain ``save()`` from tripping it. Bulk updates that skip save() are still
    caught by the constraint. Moderation itself goes through forum/services.py.
    """
    if obj.is_hidden:
        if obj.hidden_at is None:
            obj.hidden_at = timezone.now()
    else:
        obj.hidden_at = None
        obj.hidden_by = None
        obj.hidden_reason = ""


class Tag(models.Model):
    """A lowercase, unique label for forum posts."""

    name = models.CharField(max_length=50, unique=True)

    class Meta:
        ordering = ["name"]

    @staticmethod
    def normalize_name(name: str) -> str:
        """Return the canonical form of a tag name.

        Used by save() and by the API, so both always agree.
        """
        return name.strip().lower()

    def save(self, *args, **kwargs):
        self.name = self.normalize_name(self.name)
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return self.name


class Post(models.Model):
    class PostType(models.TextChoices):
        QUESTION = "question", "Question"
        ARTICLE = "article", "Article"

    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="posts",
    )
    post_type = models.CharField(max_length=10, choices=PostType.choices)
    title = models.CharField(max_length=200)
    body = models.TextField()
    tags = models.ManyToManyField(Tag, blank=True, related_name="posts")
    upvotes = models.PositiveIntegerField(default=0)
    is_hidden = models.BooleanField(default=False)
    hidden_at = models.DateTimeField(null=True, blank=True)
    hidden_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="hidden_posts",
    )
    hidden_reason = models.CharField(
        max_length=HIDDEN_REASON_MAX_LENGTH, blank=True, default=""
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=_hidden_state_condition(),
                name="post_hidden_state_consistent",
            )
        ]

    def save(self, *args, **kwargs):
        _normalize_hidden_state(self)
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return self.title


class Comment(models.Model):
    post = models.ForeignKey(
        Post,
        on_delete=models.CASCADE,
        related_name="comments",
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="comments",
    )
    body = models.TextField()
    parent = models.ForeignKey(
        "self",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="replies",
    )
    is_hidden = models.BooleanField(default=False)
    hidden_at = models.DateTimeField(null=True, blank=True)
    hidden_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="hidden_comments",
    )
    hidden_reason = models.CharField(
        max_length=HIDDEN_REASON_MAX_LENGTH, blank=True, default=""
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["created_at", "id"]
        constraints = [
            models.CheckConstraint(
                condition=_hidden_state_condition(),
                name="comment_hidden_state_consistent",
            )
        ]

    def save(self, *args, **kwargs):
        _normalize_hidden_state(self)
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"Comment {self.pk} on post {self.post_id}"


class Vote(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="votes",
    )
    post = models.ForeignKey(
        Post,
        on_delete=models.CASCADE,
        related_name="votes",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "post"], name="unique_vote_per_user_post"
            )
        ]

    def __str__(self) -> str:
        return f"Vote by {self.user_id} on post {self.post_id}"