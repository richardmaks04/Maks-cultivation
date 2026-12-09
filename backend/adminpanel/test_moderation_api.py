from datetime import timedelta

from django.db import connection
from django.http import Http404
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from forum import services
from forum.exceptions import (
    CommentAlreadyHiddenError,
    CommentNotHiddenError,
    PostAlreadyHiddenError,
    PostNotHiddenError,
)
from forum.factories import make_comment, make_post, make_superuser, make_user
from forum.models import Comment, Post, Vote

HIDDEN_POSTS_URL = "/api/admin/hidden-posts/"
HIDDEN_COMMENTS_URL = "/api/admin/hidden-comments/"


def hide_post_url(post):
    return f"/api/admin/posts/{post.pk}/hide/"


def unhide_post_url(post):
    return f"/api/admin/posts/{post.pk}/unhide/"


def hide_comment_url(comment):
    return f"/api/admin/comments/{comment.pk}/hide/"


def unhide_comment_url(comment):
    return f"/api/admin/comments/{comment.pk}/unhide/"


def make_moderator(email="mod@example.com"):
    user = make_user(email)
    user.is_staff = True
    user.save()
    return user


class HidePostTests(APITestCase):
    def setUp(self):
        self.moderator = make_moderator()
        self.author = make_user("author@example.com", display_name="Ade")
        self.post = make_post(self.author)

    def hide(self, user, post=None, data=None):
        self.client.force_authenticate(user)
        return self.client.post(
            hide_post_url(post or self.post), data or {}, format="json"
        )

    def test_moderator_can_hide_a_post(self):
        response = self.hide(self.moderator, data={"reason": "Spam"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["is_hidden"])
        self.assertEqual(response.data["hidden_reason"], "Spam")
        self.assertEqual(response.data["hidden_by"]["id"], self.moderator.id)
        self.assertIsNotNone(response.data["hidden_at"])
        self.post.refresh_from_db()
        self.assertTrue(self.post.is_hidden)
        self.assertIsNotNone(self.post.hidden_at)
        self.assertEqual(self.post.hidden_by, self.moderator)
        self.assertEqual(self.post.hidden_reason, "Spam")

    def test_staff_and_superuser_can_both_hide(self):
        for label, user in (("staff", self.moderator), ("superuser", make_superuser())):
            with self.subTest(user=label):
                post = make_post(self.author, title=f"post for {label}")
                self.assertEqual(self.hide(user, post).status_code, 200)
                post.refresh_from_db()
                self.assertTrue(post.is_hidden)

    def test_reason_is_trimmed_and_stored(self):
        response = self.hide(self.moderator, data={"reason": "  Spam  "})
        self.assertEqual(response.data["hidden_reason"], "Spam")

    def test_reason_is_optional(self):
        response = self.hide(self.moderator)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["hidden_reason"], "")

    def test_reason_over_200_characters_is_rejected(self):
        response = self.hide(self.moderator, data={"reason": "x" * 201})
        self.assertEqual(response.status_code, 400)
        self.post.refresh_from_db()
        self.assertFalse(self.post.is_hidden)

    def test_hidden_post_disappears_from_public_endpoints(self):
        self.hide(self.moderator)
        self.client.force_authenticate(None)
        listing = self.client.get(reverse("post-list"))
        self.assertEqual(listing.data["count"], 0)
        detail = self.client.get(reverse("post-detail", args=[self.post.pk]))
        self.assertEqual(detail.status_code, 404)

    def test_non_moderators_cannot_hide(self):
        other = make_user("other@example.com")
        pending = make_user("pending@example.com", status="pending")
        for label, user in (
            ("approved user", other),
            ("the author", self.author),
            ("pending user", pending),
        ):
            with self.subTest(user=label):
                self.assertEqual(self.hide(user).status_code, 403)
        self.post.refresh_from_db()
        self.assertFalse(self.post.is_hidden)

    def test_guest_cannot_hide(self):
        response = self.hide(None)
        self.assertEqual(response.status_code, 401)
        self.post.refresh_from_db()
        self.assertFalse(self.post.is_hidden)

    def test_hiding_twice_returns_409_and_keeps_the_first_audit_fields(self):
        second = make_moderator("mod2@example.com")
        self.hide(self.moderator, data={"reason": "first"})
        self.post.refresh_from_db()
        first_hidden_at = self.post.hidden_at

        response = self.hide(second, data={"reason": "second"})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(
            str(response.data["detail"]), PostAlreadyHiddenError.default_detail
        )
        self.assertEqual(response.data["detail"].code, "post_already_hidden")
        self.post.refresh_from_db()
        self.assertEqual(self.post.hidden_by, self.moderator)
        self.assertEqual(self.post.hidden_reason, "first")
        self.assertEqual(self.post.hidden_at, first_hidden_at)

    def test_missing_post_is_404(self):
        self.client.force_authenticate(self.moderator)
        response = self.client.post("/api/admin/posts/999999/hide/", {}, format="json")
        self.assertEqual(response.status_code, 404)

    def test_moderator_can_hide_their_own_post(self):
        own = make_post(self.moderator, title="Mine")
        self.assertEqual(self.hide(self.moderator, own).status_code, 200)

    def test_hiding_does_not_change_updated_at(self):
        before = Post.objects.get(pk=self.post.pk).updated_at
        self.hide(self.moderator)
        self.assertEqual(Post.objects.get(pk=self.post.pk).updated_at, before)

    def test_get_is_not_allowed(self):
        self.client.force_authenticate(self.moderator)
        response = self.client.get(hide_post_url(self.post))
        self.assertEqual(response.status_code, 405)


class UnhidePostTests(APITestCase):
    def setUp(self):
        self.moderator = make_moderator()
        self.author = make_user("author@example.com")
        self.post = make_post(self.author)
        services.hide_post(post=self.post, moderator=self.moderator, reason="Spam")

    def unhide(self, user, post=None):
        self.client.force_authenticate(user)
        return self.client.post(unhide_post_url(post or self.post), {}, format="json")

    def test_moderator_can_unhide_a_post(self):
        response = self.unhide(self.moderator)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data["is_hidden"])
        self.assertIsNone(response.data["hidden_at"])
        self.assertIsNone(response.data["hidden_by"])
        self.assertEqual(response.data["hidden_reason"], "")
        post = Post.objects.get(pk=self.post.pk)
        self.assertFalse(post.is_hidden)
        self.assertIsNone(post.hidden_at)
        self.assertIsNone(post.hidden_by)
        self.assertEqual(post.hidden_reason, "")
        self.client.force_authenticate(None)
        detail = self.client.get(reverse("post-detail", args=[self.post.pk]))
        self.assertEqual(detail.status_code, 200)

    def test_unhiding_a_visible_post_returns_409(self):
        visible = make_post(self.author, title="Visible")
        response = self.unhide(self.moderator, visible)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(
            str(response.data["detail"]), PostNotHiddenError.default_detail
        )
        self.assertEqual(response.data["detail"].code, "post_not_hidden")

    def test_non_moderators_cannot_unhide(self):
        for label, user, expected in (
            ("guest", None, 401),
            ("approved user", self.author, 403),
        ):
            with self.subTest(user=label):
                self.assertEqual(self.unhide(user).status_code, expected)
        self.post.refresh_from_db()
        self.assertTrue(self.post.is_hidden)

    def test_missing_post_is_404(self):
        self.client.force_authenticate(self.moderator)
        response = self.client.post("/api/admin/posts/999999/unhide/", {}, format="json")
        self.assertEqual(response.status_code, 404)

    def test_unhide_works_after_the_hiding_moderator_was_deleted(self):
        second = make_moderator("mod2@example.com")
        post = make_post(self.author, title="Hidden by someone else")
        services.hide_post(post=post, moderator=second)
        second.delete()
        post.refresh_from_db()
        self.assertTrue(post.is_hidden)
        self.assertIsNone(post.hidden_by)
        self.assertEqual(self.unhide(self.moderator, post).status_code, 200)


class HideCommentTests(APITestCase):
    def setUp(self):
        self.moderator = make_moderator()
        self.author = make_user("author@example.com")
        self.commenter = make_user("commenter@example.com")
        self.post = make_post(self.author, title="Maize question")
        self.comment = make_comment(self.post, self.commenter)

    def hide(self, user, comment=None, data=None):
        self.client.force_authenticate(user)
        return self.client.post(
            hide_comment_url(comment or self.comment), data or {}, format="json"
        )

    def test_moderator_can_hide_a_comment(self):
        response = self.hide(self.moderator, data={"reason": "Rude"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["is_hidden"])
        self.assertEqual(response.data["post"], self.post.id)
        self.assertEqual(response.data["post_title"], "Maize question")
        self.assertEqual(response.data["hidden_by"]["id"], self.moderator.id)
        self.comment.refresh_from_db()
        self.assertTrue(self.comment.is_hidden)
        self.assertIsNotNone(self.comment.hidden_at)
        self.assertEqual(self.comment.hidden_by, self.moderator)
        self.assertEqual(self.comment.hidden_reason, "Rude")

    def test_reason_is_trimmed_and_stored(self):
        response = self.hide(self.moderator, data={"reason": "  Rude  "})
        self.assertEqual(response.data["hidden_reason"], "Rude")

    def test_reason_over_200_characters_is_rejected(self):
        response = self.hide(self.moderator, data={"reason": "x" * 201})
        self.assertEqual(response.status_code, 400)
        self.comment.refresh_from_db()
        self.assertFalse(self.comment.is_hidden)

    def test_hidden_comment_disappears_from_the_public_list(self):
        self.hide(self.moderator)
        self.client.force_authenticate(None)
        response = self.client.get(reverse("post-comments", args=[self.post.pk]))
        self.assertEqual(response.data["count"], 0)

    def test_non_moderators_cannot_hide(self):
        other = make_user("other@example.com")
        for label, user in (
            ("the commenter", self.commenter),
            ("the post author", self.author),
            ("another user", other),
        ):
            with self.subTest(user=label):
                self.assertEqual(self.hide(user).status_code, 403)
        self.comment.refresh_from_db()
        self.assertFalse(self.comment.is_hidden)

    def test_guest_cannot_hide(self):
        self.assertEqual(self.hide(None).status_code, 401)

    def test_hiding_twice_returns_409_and_keeps_the_first_audit_fields(self):
        second = make_moderator("mod2@example.com")
        self.hide(self.moderator, data={"reason": "first"})
        self.comment.refresh_from_db()
        first_hidden_at = self.comment.hidden_at

        response = self.hide(second, data={"reason": "second"})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(
            str(response.data["detail"]), CommentAlreadyHiddenError.default_detail
        )
        self.assertEqual(response.data["detail"].code, "comment_already_hidden")
        self.comment.refresh_from_db()
        self.assertEqual(self.comment.hidden_by, self.moderator)
        self.assertEqual(self.comment.hidden_reason, "first")
        self.assertEqual(self.comment.hidden_at, first_hidden_at)

    def test_missing_comment_is_404(self):
        self.client.force_authenticate(self.moderator)
        response = self.client.post(
            "/api/admin/comments/999999/hide/", {}, format="json"
        )
        self.assertEqual(response.status_code, 404)

    def test_moderator_can_hide_a_reply(self):
        reply = make_comment(self.post, self.author, parent=self.comment)
        self.assertEqual(self.hide(self.moderator, reply).status_code, 200)
        self.client.force_authenticate(None)
        response = self.client.get(reverse("post-comments", args=[self.post.pk]))
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["replies"], [])


class UnhideCommentTests(APITestCase):
    def setUp(self):
        self.moderator = make_moderator()
        self.author = make_user("author@example.com")
        self.post = make_post(self.author)
        self.comment = make_comment(self.post, self.author)
        services.hide_comment(
            comment=self.comment, moderator=self.moderator, reason="Rude"
        )

    def unhide(self, user, comment=None):
        self.client.force_authenticate(user)
        return self.client.post(
            unhide_comment_url(comment or self.comment), {}, format="json"
        )

    def test_moderator_can_unhide_a_comment(self):
        response = self.unhide(self.moderator)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data["is_hidden"])
        self.assertIsNone(response.data["hidden_by"])
        comment = Comment.objects.get(pk=self.comment.pk)
        self.assertFalse(comment.is_hidden)
        self.assertIsNone(comment.hidden_at)
        self.assertIsNone(comment.hidden_by)
        self.assertEqual(comment.hidden_reason, "")
        self.client.force_authenticate(None)
        listing = self.client.get(reverse("post-comments", args=[self.post.pk]))
        self.assertEqual(listing.data["count"], 1)

    def test_unhiding_a_visible_comment_returns_409(self):
        visible = make_comment(self.post, self.author)
        response = self.unhide(self.moderator, visible)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(
            str(response.data["detail"]), CommentNotHiddenError.default_detail
        )
        self.assertEqual(response.data["detail"].code, "comment_not_hidden")

    def test_non_moderators_cannot_unhide(self):
        for label, user, expected in (
            ("guest", None, 401),
            ("approved user", self.author, 403),
        ):
            with self.subTest(user=label):
                self.assertEqual(self.unhide(user).status_code, expected)
        self.comment.refresh_from_db()
        self.assertTrue(self.comment.is_hidden)

    def test_missing_comment_is_404(self):
        self.client.force_authenticate(self.moderator)
        response = self.client.post(
            "/api/admin/comments/999999/unhide/", {}, format="json"
        )
        self.assertEqual(response.status_code, 404)


class HiddenPostListTests(APITestCase):
    def setUp(self):
        self.moderator = make_moderator()
        self.author = make_user("author@example.com", display_name="Ade")

    def hide(self, post, reason=""):
        services.hide_post(post=post, moderator=self.moderator, reason=reason)

    def listing(self):
        self.client.force_authenticate(self.moderator)
        response = self.client.get(HIDDEN_POSTS_URL)
        self.assertEqual(response.status_code, 200)
        return response

    def test_moderator_sees_only_hidden_posts(self):
        make_post(self.author, title="visible")
        hidden = make_post(self.author, title="hidden")
        self.hide(hidden)
        ids = [item["id"] for item in self.listing().data["results"]]
        self.assertEqual(ids, [hidden.id])

    def test_most_recently_hidden_comes_first(self):
        first = make_post(self.author, title="first")
        second = make_post(self.author, title="second")
        self.hide(first)
        self.hide(second)
        # second has the higher id but was hidden earlier, so ordering must
        # follow hidden_at and not the id.
        Post.objects.filter(pk=second.pk).update(
            hidden_at=timezone.now() - timedelta(hours=1)
        )
        ids = [item["id"] for item in self.listing().data["results"]]
        self.assertEqual(ids, [first.id, second.id])

    def test_item_shape(self):
        post = make_post(self.author, tags=["maize"], body="Full body text")
        self.hide(post, reason="Spam")
        item = self.listing().data["results"][0]
        self.assertEqual(
            set(item),
            {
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
            },
        )
        self.assertEqual(item["body"], "Full body text")
        self.assertEqual(item["tags"], ["maize"])
        self.assertEqual(item["hidden_reason"], "Spam")
        self.assertTrue(item["is_hidden"])
        self.assertEqual(set(item["author"]), {"id", "display_name", "tier"})
        self.assertEqual(set(item["hidden_by"]), {"id", "display_name", "tier"})
        self.assertEqual(item["hidden_by"]["id"], self.moderator.id)

    def test_deleted_moderator_is_shown_as_deleted_user(self):
        second = make_moderator("mod2@example.com")
        post = make_post(self.author)
        services.hide_post(post=post, moderator=second)
        second.delete()
        item = self.listing().data["results"][0]
        self.assertIsNone(item["hidden_by"]["id"])
        self.assertEqual(item["hidden_by"]["display_name"], "Deleted user")

    def test_list_is_paginated_20_per_page(self):
        now = timezone.now()
        Post.objects.bulk_create(
            [
                Post(
                    author=self.author,
                    post_type="question",
                    title=f"t{i}",
                    body="b",
                    is_hidden=True,
                    hidden_at=now,
                )
                for i in range(21)
            ]
        )
        response = self.listing()
        self.assertEqual(response.data["count"], 21)
        self.assertEqual(len(response.data["results"]), 20)
        self.assertIsNotNone(response.data["next"])

    def test_non_moderators_cannot_list(self):
        for label, user, expected in (
            ("guest", None, 401),
            ("approved user", self.author, 403),
        ):
            with self.subTest(user=label):
                self.client.force_authenticate(user)
                self.assertEqual(self.client.get(HIDDEN_POSTS_URL).status_code, expected)

    def populate(self, count, prefix):
        for i in range(count):
            make_post(
                make_user(f"{prefix}author{i}@example.com"),
                tags=[f"{prefix}tag{i}"],
                title=f"{prefix}{i}",
                is_hidden=True,
                hidden_by=make_moderator(f"{prefix}mod{i}@example.com"),
            )

    def test_query_count_does_not_grow_with_hidden_posts(self):
        self.client.force_authenticate(self.moderator)
        self.populate(2, "a")
        with CaptureQueriesContext(connection) as few:
            self.assertEqual(self.client.get(HIDDEN_POSTS_URL).status_code, 200)
        self.populate(8, "b")
        with CaptureQueriesContext(connection) as many:
            response = self.client.get(HIDDEN_POSTS_URL)
        self.assertEqual(response.data["count"], 10)
        self.assertEqual(len(few), len(many))

    def test_list_is_empty_when_nothing_is_hidden(self):
        make_post(self.author)
        response = self.listing()
        self.assertEqual(response.data["count"], 0)
        self.assertEqual(response.data["results"], [])


class HiddenCommentListTests(APITestCase):
    def setUp(self):
        self.moderator = make_moderator()
        self.author = make_user("author@example.com")
        self.commenter = make_user("commenter@example.com")
        self.post = make_post(self.author, title="Maize question")

    def hide(self, comment, reason=""):
        services.hide_comment(comment=comment, moderator=self.moderator, reason=reason)

    def listing(self):
        self.client.force_authenticate(self.moderator)
        response = self.client.get(HIDDEN_COMMENTS_URL)
        self.assertEqual(response.status_code, 200)
        return response

    def test_moderator_sees_only_hidden_comments_with_post_info(self):
        make_comment(self.post, self.commenter, body="visible")
        hidden = make_comment(self.post, self.commenter, body="hidden")
        self.hide(hidden, reason="Rude")
        results = self.listing().data["results"]
        self.assertEqual([item["id"] for item in results], [hidden.id])
        item = results[0]
        self.assertEqual(item["post"], self.post.id)
        self.assertEqual(item["post_title"], "Maize question")
        self.assertEqual(item["body"], "hidden")
        self.assertEqual(item["hidden_reason"], "Rude")
        self.assertEqual(
            set(item),
            {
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
            },
        )

    def test_replies_are_listed_with_their_parent(self):
        top = make_comment(self.post, self.commenter)
        reply = make_comment(self.post, self.author, parent=top)
        self.hide(reply)
        results = self.listing().data["results"]
        self.assertEqual([item["id"] for item in results], [reply.id])
        self.assertEqual(results[0]["parent"], top.id)

    def test_most_recently_hidden_comes_first(self):
        first = make_comment(self.post, self.commenter)
        second = make_comment(self.post, self.commenter)
        self.hide(first)
        self.hide(second)
        Comment.objects.filter(pk=second.pk).update(
            hidden_at=timezone.now() - timedelta(hours=1)
        )
        ids = [item["id"] for item in self.listing().data["results"]]
        self.assertEqual(ids, [first.id, second.id])

    def test_non_moderators_cannot_list(self):
        for label, user, expected in (
            ("guest", None, 401),
            ("approved user", self.commenter, 403),
        ):
            with self.subTest(user=label):
                self.client.force_authenticate(user)
                self.assertEqual(
                    self.client.get(HIDDEN_COMMENTS_URL).status_code, expected
                )

    def populate(self, count, prefix):
        for i in range(count):
            post = make_post(
                make_user(f"{prefix}author{i}@example.com"), title=f"{prefix}{i}"
            )
            make_comment(
                post,
                make_user(f"{prefix}commenter{i}@example.com"),
                is_hidden=True,
                hidden_by=make_moderator(f"{prefix}mod{i}@example.com"),
            )

    def test_query_count_does_not_grow_with_hidden_comments(self):
        self.client.force_authenticate(self.moderator)
        self.populate(2, "a")
        with CaptureQueriesContext(connection) as few:
            self.assertEqual(self.client.get(HIDDEN_COMMENTS_URL).status_code, 200)
        self.populate(8, "b")
        with CaptureQueriesContext(connection) as many:
            response = self.client.get(HIDDEN_COMMENTS_URL)
        self.assertEqual(response.data["count"], 10)
        self.assertEqual(len(few), len(many))


class HideUnhideCycleTests(APITestCase):
    """Hiding and unhiding must not disturb upvotes, votes or comments."""

    def setUp(self):
        self.moderator = make_moderator()
        self.author = make_user("author@example.com")
        self.commenter = make_user("commenter@example.com")
        self.post = make_post(self.author)
        services.toggle_upvote(post=self.post, user=make_user("v1@example.com"))
        services.toggle_upvote(post=self.post, user=make_user("v2@example.com"))
        self.top = make_comment(self.post, self.commenter)
        self.reply = make_comment(self.post, self.author, parent=self.top)
        self.other = make_comment(self.post, self.commenter)

    def public_detail(self):
        self.client.force_authenticate(None)
        return self.client.get(reverse("post-detail", args=[self.post.pk]))

    def moderate(self, url):
        self.client.force_authenticate(self.moderator)
        response = self.client.post(url, {}, format="json")
        self.assertEqual(response.status_code, 200)

    def test_post_cycle_keeps_upvotes_votes_comments_and_count(self):
        before = self.public_detail().data
        self.assertEqual((before["upvotes"], before["comment_count"]), (2, 3))

        self.moderate(hide_post_url(self.post))
        # While hidden, nothing underneath has been touched.
        self.assertEqual(Post.objects.get(pk=self.post.pk).upvotes, 2)
        self.assertEqual(Vote.objects.filter(post=self.post).count(), 2)
        self.assertEqual(Comment.objects.filter(post=self.post).count(), 3)
        self.assertEqual(self.public_detail().status_code, 404)

        self.moderate(unhide_post_url(self.post))
        after = self.public_detail().data
        self.assertEqual((after["upvotes"], after["comment_count"]), (2, 3))

    def test_comment_cycle_restores_comment_count_and_keeps_upvotes(self):
        self.moderate(hide_comment_url(self.top))
        during = self.public_detail().data
        # The hidden comment and the reply under it are not counted.
        self.assertEqual(during["comment_count"], 1)
        self.assertEqual(during["upvotes"], 2)
        # The reply itself was never hidden.
        self.assertFalse(Comment.objects.get(pk=self.reply.pk).is_hidden)

        self.moderate(unhide_comment_url(self.top))
        after = self.public_detail().data
        self.assertEqual((after["upvotes"], after["comment_count"]), (2, 3))


class ConditionalUpdateTests(TestCase):
    """The state check lives in the UPDATE, so a stale object cannot win a race."""

    def setUp(self):
        self.first = make_moderator("first@example.com")
        self.second = make_moderator("second@example.com")
        self.author = make_user("author@example.com")
        self.post = make_post(self.author)
        self.comment = make_comment(self.post, self.author)

    def test_stale_post_cannot_be_hidden_twice(self):
        stale = Post.objects.get(pk=self.post.pk)  # in memory: "not hidden"
        services.hide_post(post=self.post, moderator=self.first, reason="first")
        with self.assertRaises(PostAlreadyHiddenError):
            services.hide_post(post=stale, moderator=self.second, reason="second")
        self.post.refresh_from_db()
        self.assertEqual(self.post.hidden_by, self.first)
        self.assertEqual(self.post.hidden_reason, "first")

    def test_stale_post_cannot_be_unhidden_twice(self):
        services.hide_post(post=self.post, moderator=self.first)
        stale = Post.objects.get(pk=self.post.pk)  # in memory: "hidden"
        services.unhide_post(post=self.post)
        with self.assertRaises(PostNotHiddenError):
            services.unhide_post(post=stale)

    def test_stale_comment_cannot_be_hidden_twice(self):
        stale = Comment.objects.get(pk=self.comment.pk)
        services.hide_comment(comment=self.comment, moderator=self.first, reason="first")
        with self.assertRaises(CommentAlreadyHiddenError):
            services.hide_comment(comment=stale, moderator=self.second, reason="second")
        self.comment.refresh_from_db()
        self.assertEqual(self.comment.hidden_by, self.first)
        self.assertEqual(self.comment.hidden_reason, "first")

    def test_stale_comment_cannot_be_unhidden_twice(self):
        services.hide_comment(comment=self.comment, moderator=self.first)
        stale = Comment.objects.get(pk=self.comment.pk)
        services.unhide_comment(comment=self.comment)
        with self.assertRaises(CommentNotHiddenError):
            services.unhide_comment(comment=stale)

    def test_hiding_a_post_deleted_in_the_meantime_is_not_found(self):
        stale = Post.objects.get(pk=self.post.pk)
        Post.objects.filter(pk=self.post.pk).delete()
        with self.assertRaises(Http404):
            services.hide_post(post=stale, moderator=self.first)

    def test_unhiding_a_comment_deleted_in_the_meantime_is_not_found(self):
        services.hide_comment(comment=self.comment, moderator=self.first)
        stale = Comment.objects.get(pk=self.comment.pk)
        Comment.objects.filter(pk=self.comment.pk).delete()
        with self.assertRaises(Http404):
            services.unhide_comment(comment=stale)