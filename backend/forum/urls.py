from django.urls import path
from rest_framework.routers import SimpleRouter

from forum.views import CommentViewSet, PostCommentsView, PostViewSet

router = SimpleRouter()
router.register("posts", PostViewSet, basename="post")
router.register("comments", CommentViewSet, basename="comment")

urlpatterns = [
    path(
        "posts/<int:post_id>/comments/",
        PostCommentsView.as_view(),
        name="post-comments",
    ),
    *router.urls,
]