from django.utils.text import Truncator
from rest_framework import serializers

from forum.models import Comment, Post, Tag

MAX_TAGS_PER_POST = 5
MAX_TAG_LENGTH = 30
MAX_COMMENT_LENGTH = 2000
EXCERPT_LENGTH = 200
DELETED_USER_NAME = "Deleted user"
DEFAULT_AUTHOR_NAME = "Farmer"


def author_summary(user) -> dict:
    """Public author info. Never includes email or phone."""
    if user is None:
        return {"id": None, "display_name": DELETED_USER_NAME, "tier": None}
    profile = getattr(user, "profile", None)
    return {
        "id": user.id,
        "display_name": (profile.display_name if profile else "")
        or DEFAULT_AUTHOR_NAME,
        "tier": profile.tier if profile else None,
    }


# --- Posts -------------------------------------------------------------------


class PostListSerializer(serializers.ModelSerializer):
    """Light representation for list pages: excerpt instead of full body.

    comment_count and has_upvoted are queryset annotations added by the view
    (see annotate_post_extras in views.py).
    """

    author = serializers.SerializerMethodField()
    tags = serializers.SlugRelatedField(many=True, read_only=True, slug_field="name")
    excerpt = serializers.SerializerMethodField()
    comment_count = serializers.IntegerField(read_only=True)
    has_upvoted = serializers.BooleanField(read_only=True)

    class Meta:
        model = Post
        fields = [
            "id",
            "post_type",
            "title",
            "excerpt",
            "author",
            "tags",
            "upvotes",
            "comment_count",
            "has_upvoted",
            "created_at",
        ]
        read_only_fields = fields

    def get_author(self, obj: Post) -> dict:
        return author_summary(obj.author)

    def get_excerpt(self, obj: Post) -> str:
        return Truncator(obj.body).chars(EXCERPT_LENGTH)


class PostDetailSerializer(PostListSerializer):
    """Full representation, including the body."""

    class Meta(PostListSerializer.Meta):
        fields = [
            "id",
            "post_type",
            "title",
            "body",
            "author",
            "tags",
            "upvotes",
            "comment_count",
            "has_upvoted",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class PostWriteSerializer(serializers.ModelSerializer):
    """Input validation only. author and upvotes are never accepted from clients."""

    tags = serializers.ListField(
        child=serializers.CharField(max_length=MAX_TAG_LENGTH),
        required=False,
        max_length=MAX_TAGS_PER_POST,
    )

    class Meta:
        model = Post
        fields = ["post_type", "title", "body", "tags"]

    def validate_tags(self, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        for raw in value:
            name = Tag.normalize_name(raw)
            if name and name not in cleaned:
                cleaned.append(name)
        return cleaned

    def validate_post_type(self, value: str) -> str:
        if self.instance is not None and value != self.instance.post_type:
            raise serializers.ValidationError(
                "post_type cannot be changed after creation."
            )
        return value


# --- Comments ----------------------------------------------------------------


class CommentSerializer(serializers.ModelSerializer):
    """One comment or reply, without its replies."""

    author = serializers.SerializerMethodField()

    class Meta:
        model = Comment
        fields = [
            "id",
            "post",
            "parent",
            "body",
            "author",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_author(self, obj: Comment) -> dict:
        return author_summary(obj.author)


class CommentThreadSerializer(CommentSerializer):
    """A top-level comment with its visible replies embedded.

    The queryset must prefetch replies into ``visible_replies`` (see
    PostCommentsView). If it does not, this fails loudly instead of quietly
    leaking hidden replies.
    """

    replies = serializers.SerializerMethodField()

    class Meta(CommentSerializer.Meta):
        fields = CommentSerializer.Meta.fields + ["replies"]
        read_only_fields = fields

    def get_replies(self, obj: Comment) -> list:
        return CommentSerializer(
            obj.visible_replies, many=True, context=self.context
        ).data


class CommentBodySerializer(serializers.Serializer):
    """Input for editing a comment. Only the body can change."""

    body = serializers.CharField(max_length=MAX_COMMENT_LENGTH)


class CommentCreateSerializer(CommentBodySerializer):
    """Input for a new comment. ``parent`` makes it a reply."""

    parent = serializers.IntegerField(required=False, allow_null=True)