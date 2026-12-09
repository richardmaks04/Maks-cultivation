from rest_framework import serializers

from forum.models import HIDDEN_REASON_MAX_LENGTH, Comment, Post
from forum.serializers import author_summary


class HideSerializer(serializers.Serializer):
    """Optional input when hiding something."""

    reason = serializers.CharField(
        max_length=HIDDEN_REASON_MAX_LENGTH, required=False, allow_blank=True
    )


class _ModerationMixin:
    def get_author(self, obj) -> dict:
        return author_summary(obj.author)

    def get_hidden_by(self, obj):
        # A visible item has no hider. For a hidden item whose moderator account
        # was deleted, author_summary gives the "Deleted user" shape.
        if not obj.is_hidden:
            return None
        return author_summary(obj.hidden_by)


class ModeratedPostSerializer(_ModerationMixin, serializers.ModelSerializer):
    """A post as moderators see it: full body plus the moderation fields."""

    author = serializers.SerializerMethodField()
    hidden_by = serializers.SerializerMethodField()
    tags = serializers.SlugRelatedField(many=True, read_only=True, slug_field="name")

    class Meta:
        model = Post
        fields = [
            "id",
            "post_type",
            "title",
            "body",
            "author",
            "tags",
            "upvotes",
            "is_hidden",
            "hidden_at",
            "hidden_by",
            "hidden_reason",
            "created_at",
        ]
        read_only_fields = fields


class ModeratedCommentSerializer(_ModerationMixin, serializers.ModelSerializer):
    """A comment as moderators see it, with its post's id and title."""

    author = serializers.SerializerMethodField()
    hidden_by = serializers.SerializerMethodField()
    post_title = serializers.CharField(source="post.title", read_only=True)

    class Meta:
        model = Comment
        fields = [
            "id",
            "post",
            "post_title",
            "parent",
            "body",
            "author",
            "is_hidden",
            "hidden_at",
            "hidden_by",
            "hidden_reason",
            "created_at",
        ]
        read_only_fields = fields