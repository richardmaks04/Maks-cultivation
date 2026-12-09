from django.shortcuts import get_object_or_404
from rest_framework import generics
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsModerator
from adminpanel.moderation_serializers import (
    HideSerializer,
    ModeratedCommentSerializer,
    ModeratedPostSerializer,
)
from forum import services
from forum.models import Comment, Post


class HidePostView(APIView):
    """POST: hide a post. Optional body: {"reason": "..."}."""

    permission_classes = [IsModerator]

    def post(self, request, pk: int):
        post = get_object_or_404(Post, pk=pk)
        serializer = HideSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        post = services.hide_post(
            post=post,
            moderator=request.user,
            reason=serializer.validated_data.get("reason", ""),
        )
        return Response(ModeratedPostSerializer(post).data)


class UnhidePostView(APIView):
    """POST: unhide a post."""

    permission_classes = [IsModerator]

    def post(self, request, pk: int):
        post = get_object_or_404(Post, pk=pk)
        post = services.unhide_post(post=post)
        return Response(ModeratedPostSerializer(post).data)


class HideCommentView(APIView):
    """POST: hide a comment or reply. Optional body: {"reason": "..."}."""

    permission_classes = [IsModerator]

    def post(self, request, pk: int):
        comment = get_object_or_404(Comment, pk=pk)
        serializer = HideSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        comment = services.hide_comment(
            comment=comment,
            moderator=request.user,
            reason=serializer.validated_data.get("reason", ""),
        )
        return Response(ModeratedCommentSerializer(comment).data)


class UnhideCommentView(APIView):
    """POST: unhide a comment or reply."""

    permission_classes = [IsModerator]

    def post(self, request, pk: int):
        comment = get_object_or_404(Comment, pk=pk)
        comment = services.unhide_comment(comment=comment)
        return Response(ModeratedCommentSerializer(comment).data)


class HiddenPostListView(generics.ListAPIView):
    """Hidden posts only, most recently hidden first (global pagination)."""

    permission_classes = [IsModerator]
    serializer_class = ModeratedPostSerializer

    def get_queryset(self):
        return (
            Post.objects.filter(is_hidden=True)
            .select_related("author__profile", "hidden_by__profile")
            .prefetch_related("tags")
            .order_by("-hidden_at", "-id")
        )


class HiddenCommentListView(generics.ListAPIView):
    """Hidden comments and replies only, most recently hidden first."""

    permission_classes = [IsModerator]
    serializer_class = ModeratedCommentSerializer

    def get_queryset(self):
        return (
            Comment.objects.filter(is_hidden=True)
            .select_related("author__profile", "hidden_by__profile", "post")
            .order_by("-hidden_at", "-id")
        )