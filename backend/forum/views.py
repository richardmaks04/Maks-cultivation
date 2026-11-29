from rest_framework import status, viewsets
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from accounts.permissions import IsApproved
from forum import services
from forum.models import Post, Tag
from forum.permissions import IsAuthor
from forum.serializers import (
    PostDetailSerializer,
    PostListSerializer,
    PostWriteSerializer,
)


class PostViewSet(viewsets.ModelViewSet):
    """Posts: public read, approved-user create, author-only edit and delete.

    Pagination comes from the global setting in settings.py.
    """

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            classes = [AllowAny]
        elif self.action == "create":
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
        return queryset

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