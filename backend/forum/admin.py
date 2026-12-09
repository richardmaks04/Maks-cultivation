from django.contrib import admin

from forum import services
from forum.exceptions import (
    CommentAlreadyHiddenError,
    CommentNotHiddenError,
    PostAlreadyHiddenError,
    PostNotHiddenError,
)
from forum.models import Comment, Post, Tag, Vote


def _report(modeladmin, request, changed: int, skipped: int) -> None:
    modeladmin.message_user(
        request,
        f"{changed} changed, {skipped} skipped because they were already in that state.",
    )


@admin.action(description="Hide selected posts")
def hide_selected_posts(modeladmin, request, queryset):
    changed = skipped = 0
    for post in queryset:
        try:
            services.hide_post(post=post, moderator=request.user)
        except PostAlreadyHiddenError:
            skipped += 1
        else:
            changed += 1
    _report(modeladmin, request, changed, skipped)


@admin.action(description="Unhide selected posts")
def unhide_selected_posts(modeladmin, request, queryset):
    changed = skipped = 0
    for post in queryset:
        try:
            services.unhide_post(post=post)
        except PostNotHiddenError:
            skipped += 1
        else:
            changed += 1
    _report(modeladmin, request, changed, skipped)


@admin.action(description="Hide selected comments")
def hide_selected_comments(modeladmin, request, queryset):
    changed = skipped = 0
    for comment in queryset:
        try:
            services.hide_comment(comment=comment, moderator=request.user)
        except CommentAlreadyHiddenError:
            skipped += 1
        else:
            changed += 1
    _report(modeladmin, request, changed, skipped)


@admin.action(description="Unhide selected comments")
def unhide_selected_comments(modeladmin, request, queryset):
    changed = skipped = 0
    for comment in queryset:
        try:
            services.unhide_comment(comment=comment)
        except CommentNotHiddenError:
            skipped += 1
        else:
            changed += 1
    _report(modeladmin, request, changed, skipped)


@admin.register(Tag)
class TagAdmin(admin.ModelAdmin):
    list_display = ("name",)
    search_fields = ("name",)


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
    list_display = ("title", "post_type", "author", "upvotes", "is_hidden", "created_at")
    list_filter = ("post_type", "is_hidden")
    search_fields = ("title", "body")
    raw_id_fields = ("author",)
    filter_horizontal = ("tags",)
    actions = [hide_selected_posts, unhide_selected_posts]
    # upvotes is owned by the upvote service. The hidden state is owned by the
    # moderation services, so it can only be changed with the actions above.
    readonly_fields = (
        "upvotes",
        "is_hidden",
        "hidden_at",
        "hidden_by",
        "hidden_reason",
        "created_at",
        "updated_at",
    )


@admin.register(Comment)
class CommentAdmin(admin.ModelAdmin):
    list_display = ("id", "post", "author", "is_hidden", "created_at")
    list_filter = ("is_hidden",)
    search_fields = ("body",)
    raw_id_fields = ("post", "author", "parent")
    actions = [hide_selected_comments, unhide_selected_comments]
    readonly_fields = (
        "is_hidden",
        "hidden_at",
        "hidden_by",
        "hidden_reason",
        "created_at",
        "updated_at",
    )


@admin.register(Vote)
class VoteAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "post", "created_at")
    raw_id_fields = ("user", "post")
    readonly_fields = ("created_at",)