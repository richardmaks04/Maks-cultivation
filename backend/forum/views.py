from django.db.models import BooleanField, Count, Exists, OuterRef, Prefetch, Q, Value
from django.shortcuts import get_object_or_404
from rest_framework import generics, mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from accounts.permissions import IsApproved
from forum import services
from forum.models import Comment, Post, Tag, Vote
from forum.permissions import IsAuthor
from forum.serializers import (
    CommentBodySerializer,
    CommentCreateSerializer,
    CommentSerializer,
    CommentThreadSerializer,
    PostDetailSerializer,
    PostListSerializer,
    PostWriteSerializer,
)


def annotate_post_extras(queryset, user):
    """Add ``comment_count`` and ``has_upvoted`` to a Post queryset.

    Both are computed in the same query as the posts, so the number of queries
    does not grow with the number of posts.

    comment_count counts only comments that are not hidden and whose parent (if
    any) is not hidden either, so it matches what the comment list shows.
    """
    visible_comment = Q(comments__is_hidden=False) & (
        Q(comments__parent__isnull=True) | Q(comments__parent__is_hidden=False)
    )
    if user is not None and user.is_authenticated:
        has_upvoted = Exists(Vote.objects.filter(post=OuterRef("pk"), user=user))
    else:
        has_upvoted = Value(False, output_field=BooleanField())

    return queryset.annotate(
        comment_count=Count("comments", filter=visible_comment, distinct=True),
        has_upvoted=has_upvoted,
    ).order_by("-created_at", "-id")
    


class PostViewSet(viewsets.ModelViewSet):
    """Posts: public read, approved-user create, author-only edit and delete.

    Also hosts the upvote toggle. Pagination comes from the global setting in
    settings.py.
    """

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            classes = [AllowAny]
        elif self.action in ("create", "upvote"):
            # Any approved user may upvote, so no IsAuthor here.
            classes = [IsAuthenticated, IsApproved]
        else:
            classes = [IsAuthenticated, IsApproved, IsAuthor]
        return [cls() for cls in classes]

    def get_serializer_class(self):
        if self.action == "list":
            return PostListSerializer
        if self.action in ("create", "update", "partial_update"):
            return PostWriteSerializer
        return PostDetailSerializer

    def get_queryset(self):
        queryset = (
            Post.objects.filter(is_hidden=False)
            .select_related("author__profile")
            .prefetch_related("tags")
        )
        if self.action == "list":
            queryset = self._apply_list_filters(queryset)
        return annotate_post_extras(queryset, self.request.user)

    def _apply_list_filters(self, queryset):
        post_type = self.request.query_params.get("type")
        if post_type:
            if post_type not in Post.PostType.values:
                raise ValidationError(
                    {"detail": "Invalid type. Use 'question' or 'article'."}
                )
            queryset = queryset.filter(post_type=post_type)

        tag = Tag.normalize_name(self.request.query_params.get("tag", ""))
        if tag:
            queryset = queryset.filter(tags__name=tag)
        return queryset

    def create(self, request, *args, **kwargs):
        serializer = PostWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        post = services.create_post(author=request.user, **serializer.validated_data)
        # Re-read through the annotated queryset so the response has the extras.
        post = self.get_queryset().get(pk=post.pk)
        return Response(PostDetailSerializer(post).data, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop("partial", False)
        post = self.get_object()
        serializer = PostWriteSerializer(post, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        post = services.update_post(
            post=post,
            title=data.get("title"),
            body=data.get("body"),
            tags=data.get("tags"),
        )
        return Response(PostDetailSerializer(post).data)

    def perform_destroy(self, instance):
        services.delete_post(post=instance, actor=self.request.user)

    @action(detail=True, methods=["post"])
    def upvote(self, request, pk=None):
        """Toggle the current user's upvote on this post."""
        post = self.get_object()
        upvoted, upvotes = services.toggle_upvote(post=post, user=request.user)
        return Response({"upvoted": upvoted, "upvotes": upvotes})


class PostCommentsView(generics.ListCreateAPIView):
    """GET: a post's threaded comments. POST: add a comment or a reply."""

    def get_permissions(self):
        if self.request.method == "POST":
            classes = [IsAuthenticated, IsApproved]
        else:
            classes = [AllowAny]
        return [cls() for cls in classes]

    def get_serializer_class(self):
        if self.request.method == "POST":
            return CommentCreateSerializer
        return CommentThreadSerializer

    def get_post(self) -> Post:
        return get_object_or_404(
            Post.objects.filter(is_hidden=False), pk=self.kwargs["post_id"]
        )

    def get_queryset(self):
        visible_replies = (
            Comment.objects.filter(is_hidden=False)
            .select_related("author__profile")
            .order_by("created_at", "id")
        )
        return (
            Comment.objects.filter(
                post=self.get_post(), parent__isnull=True, is_hidden=False
            )
            .select_related("author__profile")
            .prefetch_related(
                Prefetch("replies", queryset=visible_replies, to_attr="visible_replies")
            )
            .order_by("created_at", "id")
        )

    def create(self, request, *args, **kwargs):
        post = self.get_post()
        serializer = CommentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        comment = services.create_comment(
            post=post,
            author=request.user,
            body=serializer.validated_data["body"],
            parent_id=serializer.validated_data.get("parent"),
        )
        return Response(CommentSerializer(comment).data, status=status.HTTP_201_CREATED)


class CommentViewSet(
    mixins.UpdateModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet
):
    """Edit (PATCH) or delete a comment. Author only; hide/unhide is Task 2.4."""

    serializer_class = CommentSerializer
    http_method_names = ["patch", "delete", "head", "options"]
    permission_classes = [IsAuthenticated, IsApproved, IsAuthor]

    def get_queryset(self):
        # A hidden comment, a reply under a hidden parent, and any comment on a
        # hidden post all count as not found.
        return (
            Comment.objects.filter(is_hidden=False, post__is_hidden=False)
            .filter(Q(parent__isnull=True) | Q(parent__is_hidden=False))
            .select_related("author__profile")
        )

    def update(self, request, *args, **kwargs):
        comment = self.get_object()
        serializer = CommentBodySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        comment = services.update_comment(
            comment=comment, body=serializer.validated_data["body"]
        )
        return Response(CommentSerializer(comment).data)

    def perform_destroy(self, instance):
        services.delete_comment(comment=instance, actor=self.request.user)