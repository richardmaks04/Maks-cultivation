from django.contrib import admin

from forum.models import Comment, Post, Tag, Vote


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
    # upvotes is a counter owned by the upvote service (Task 2.3)
    readonly_fields = ("upvotes", "created_at", "updated_at")


@admin.register(Comment)
class CommentAdmin(admin.ModelAdmin):
    list_display = ("id", "post", "author", "is_hidden", "created_at")
    list_filter = ("is_hidden",)
    search_fields = ("body",)
    raw_id_fields = ("post", "author", "parent")
    readonly_fields = ("created_at", "updated_at")


@admin.register(Vote)
class VoteAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "post", "created_at")
    raw_id_fields = ("user", "post")
    readonly_fields = ("created_at",)