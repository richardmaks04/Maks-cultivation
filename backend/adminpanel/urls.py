from django.urls import path

from .views import FarmerApproveView, FarmerListView, FarmerRejectView

from adminpanel.moderation_views import (
    HiddenCommentListView,
    HiddenPostListView,
    HideCommentView,
    HidePostView,
    UnhideCommentView,
    UnhidePostView,
)

urlpatterns = [
    path("farmers/", FarmerListView.as_view()),
    path("farmers/<int:pk>/approve/", FarmerApproveView.as_view()),
    path("farmers/<int:pk>/reject/", FarmerRejectView.as_view()),
    path("posts/<int:pk>/hide/", HidePostView.as_view(), name="admin-post-hide"),
    path("posts/<int:pk>/unhide/", UnhidePostView.as_view(), name="admin-post-unhide"),
    path("comments/<int:pk>/hide/", HideCommentView.as_view(), name="admin-comment-hide"),
    path("comments/<int:pk>/unhide/", UnhideCommentView.as_view(), name="admin-comment-unhide"),
    path("hidden-posts/", HiddenPostListView.as_view(), name="admin-hidden-posts"),
    path("hidden-comments/", HiddenCommentListView.as_view(), name="admin-hidden-comments"),
]