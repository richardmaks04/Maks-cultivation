from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from rest_framework.test import APITestCase

from forum.exceptions import CommentHasRepliesError, InvalidParentCommentError
from forum.factories import make_comment, make_post, make_superuser, make_user
from forum.models import Comment


def comments_url(post):
    return reverse("post-comments", args=[post.pk])


def comment_url(comment):
    return reverse("comment-detail", args=[comment.pk])


class CommentListTests(APITestCase):
    def setUp(self):
        self.author = make_user("author@example.com")
        self.commenter = make_user("commenter@example.com", display_name="Bola")
        self.post = make_post(self.author)

    def results(self):
        response = self.client.get(comments_url(self.post))
        self.assertEqual(response.status_code, 200)
        return response.data["results"]

    def test_guest_can_list_comments(self):
        make_comment(self.post, self.commenter)
        response = self.client.get(comments_url(self.post))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)

    def test_top_level_comments_carry_their_replies(self):
        top1 = make_comment(self.post, self.commenter, body="first")
        top2 = make_comment(self.post, self.commenter, body="second")
        reply = make_comment(self.post, self.author, parent=top1)
        results = self.results()
        self.assertEqual([c["id"] for c in results], [top1.id, top2.id])
        self.assertEqual([r["id"] for r in results[0]["replies"]], [reply.id])
        self.assertEqual(results[1]["replies"], [])

    def test_comments_and_replies_are_oldest_first(self):
        first = make_comment(self.post, self.commenter)
        second = make_comment(self.post, self.commenter)
        reply_a = make_comment(self.post, self.author, parent=first)
        reply_b = make_comment(self.post, self.commenter, parent=first)
        results = self.results()
        self.assertEqual([c["id"] for c in results], [first.id, second.id])
        self.assertEqual(
            [r["id"] for r in results[0]["replies"]], [reply_a.id, reply_b.id]
        )

    def test_hidden_comment_is_excluded(self):
        visible = make_comment(self.post, self.commenter)
        make_comment(self.post, self.commenter, is_hidden=True)
        results = self.results()
        self.assertEqual([c["id"] for c in results], [visible.id])

    def test_hidden_reply_is_excluded(self):
        top = make_comment(self.post, self.commenter)
        visible = make_comment(self.post, self.author, parent=top)
        make_comment(self.post, self.author, parent=top, is_hidden=True)
        results = self.results()
        self.assertEqual([r["id"] for r in results[0]["replies"]], [visible.id])

    def test_replies_under_a_hidden_parent_are_not_shown(self):
        hidden = make_comment(self.post, self.commenter, is_hidden=True)
        make_comment(self.post, self.author, parent=hidden)
        response = self.client.get(comments_url(self.post))
        self.assertEqual(response.data["count"], 0)
        self.assertEqual(response.data["results"], [])

    def test_list_is_paginated_20_per_page(self):
        Comment.objects.bulk_create(
            [
                Comment(post=self.post, author=self.commenter, body=f"c{i}")
                for i in range(21)
            ]
        )
        response = self.client.get(comments_url(self.post))
        self.assertEqual(response.data["count"], 21)
        self.assertEqual(len(response.data["results"]), 20)
        self.assertIsNotNone(response.data["next"])

    def test_comment_shape_and_deleted_author(self):
        make_comment(self.post, self.commenter)
        make_comment(self.post, None)
        results = self.results()
        self.assertEqual(
            set(results[0]),
            {
                "id",
                "post",
                "parent",
                "body",
                "author",
                "created_at",
                "updated_at",
                "replies",
            },
        )
        self.assertEqual(set(results[0]["author"]), {"id", "display_name", "tier"})
        self.assertEqual(results[0]["author"]["display_name"], "Bola")
        self.assertIsNone(results[1]["author"]["id"])
        self.assertEqual(results[1]["author"]["display_name"], "Deleted user")

    def test_comments_of_a_hidden_post_are_404(self):
        self.post.is_hidden = True
        self.post.save()
        response = self.client.get(comments_url(self.post))
        self.assertEqual(response.status_code, 404)

    def test_comments_of_a_missing_post_are_404(self):
        response = self.client.get(reverse("post-comments", args=[999999]))
        self.assertEqual(response.status_code, 404)

    def test_pending_and_rejected_users_can_read(self):
        make_comment(self.post, self.commenter)
        for status in ("pending", "rejected"):
            with self.subTest(status=status):
                reader = make_user(f"{status}@example.com", status=status)
                self.client.force_authenticate(reader)
                response = self.client.get(comments_url(self.post))
                self.assertEqual(response.status_code, 200)

    def _add_threads(self, count, prefix):
        for i in range(count):
            top = make_comment(self.post, make_user(f"{prefix}top{i}@example.com"))
            make_comment(
                self.post, make_user(f"{prefix}reply{i}@example.com"), parent=top
            )

    def test_query_count_does_not_grow_with_comments(self):
        self._add_threads(2, "a")
        with CaptureQueriesContext(connection) as few:
            self.assertEqual(self.client.get(comments_url(self.post)).status_code, 200)
        self._add_threads(8, "b")
        with CaptureQueriesContext(connection) as many:
            response = self.client.get(comments_url(self.post))
        self.assertEqual(response.data["count"], 10)
        self.assertEqual(len(few), len(many))


class CommentCreateTests(APITestCase):
    def setUp(self):
        self.user = make_user("farmer@example.com", display_name="Ade")
        self.owner = make_user("owner@example.com")
        self.post = make_post(self.owner)
        self.top = make_comment(self.post, self.owner, body="Top level")

    def send(self, payload, post=None):
        return self.client.post(
            comments_url(post or self.post), payload, format="json"
        )

    def test_approved_user_can_comment(self):
        self.client.force_authenticate(self.user)
        response = self.send({"body": "Plant in April."})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["body"], "Plant in April.")
        self.assertIsNone(response.data["parent"])
        self.assertEqual(response.data["post"], self.post.id)
        self.assertEqual(response.data["author"]["id"], self.user.id)
        self.assertEqual(Comment.objects.count(), 2)

    def test_approved_user_can_reply_to_a_top_level_comment(self):
        self.client.force_authenticate(self.user)
        response = self.send({"body": "Reply", "parent": self.top.id})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["parent"], self.top.id)
        self.assertEqual(Comment.objects.count(), 2)

    def test_reply_to_a_reply_is_rejected(self):
        reply = make_comment(self.post, self.owner, parent=self.top)
        self.client.force_authenticate(self.user)
        response = self.send({"body": "Nested", "parent": reply.id})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            str(response.data["detail"]), "You can only reply to top-level comments."
        )
        self.assertEqual(Comment.objects.count(), 2)

    def test_parent_on_another_post_is_rejected(self):
        other_post = make_post(self.owner, title="Other post")
        elsewhere = make_comment(other_post, self.owner)
        self.client.force_authenticate(self.user)
        response = self.send({"body": "Reply", "parent": elsewhere.id})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            str(response.data["detail"]), InvalidParentCommentError.default_detail
        )
        self.assertEqual(Comment.objects.count(), 2)

    def test_hidden_parent_is_rejected(self):
        hidden = make_comment(self.post, self.owner, is_hidden=True)
        self.client.force_authenticate(self.user)
        response = self.send({"body": "Reply", "parent": hidden.id})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Comment.objects.count(), 2)

    def test_unknown_parent_is_rejected(self):
        self.client.force_authenticate(self.user)
        response = self.send({"body": "Reply", "parent": 999999})
        self.assertEqual(response.status_code, 400)

    def test_non_integer_parent_is_rejected(self):
        self.client.force_authenticate(self.user)
        response = self.send({"body": "Reply", "parent": "abc"})
        self.assertEqual(response.status_code, 400)

    def test_null_parent_creates_a_top_level_comment(self):
        self.client.force_authenticate(self.user)
        response = self.send({"body": "Hello", "parent": None})
        self.assertEqual(response.status_code, 201)
        self.assertIsNone(response.data["parent"])

    def test_client_cannot_set_author_post_or_hidden_flag(self):
        other_post = make_post(self.owner, title="Other post")
        self.client.force_authenticate(self.user)
        response = self.send(
            {
                "body": "Sneaky",
                "author": self.owner.id,
                "post": other_post.id,
                "is_hidden": True,
            }
        )
        self.assertEqual(response.status_code, 201)
        comment = Comment.objects.get(pk=response.data["id"])
        self.assertEqual(comment.author, self.user)
        self.assertEqual(comment.post, self.post)
        self.assertFalse(comment.is_hidden)

    def test_guest_cannot_comment(self):
        response = self.send({"body": "Hello"})
        self.assertEqual(response.status_code, 401)
        self.assertEqual(Comment.objects.count(), 1)

    def test_pending_and_rejected_users_cannot_comment(self):
        for status in ("pending", "rejected"):
            with self.subTest(status=status):
                blocked = make_user(f"{status}@example.com", status=status)
                self.client.force_authenticate(blocked)
                response = self.send({"body": "Hello"})
                self.assertEqual(response.status_code, 403)
        self.assertEqual(Comment.objects.count(), 1)

    def test_blank_and_whitespace_bodies_are_rejected(self):
        self.client.force_authenticate(self.user)
        for body in ("", "   "):
            with self.subTest(body=body):
                response = self.send({"body": body})
                self.assertEqual(response.status_code, 400)
        self.assertEqual(Comment.objects.count(), 1)

    def test_missing_body_is_rejected(self):
        self.client.force_authenticate(self.user)
        response = self.send({})
        self.assertEqual(response.status_code, 400)

    def test_body_over_2000_characters_is_rejected(self):
        self.client.force_authenticate(self.user)
        response = self.send({"body": "x" * 2001})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Comment.objects.count(), 1)

    def test_body_of_2000_characters_is_accepted(self):
        self.client.force_authenticate(self.user)
        response = self.send({"body": "x" * 2000})
        self.assertEqual(response.status_code, 201)

    def test_body_is_trimmed(self):
        self.client.force_authenticate(self.user)
        response = self.send({"body": "  hello  "})
        self.assertEqual(response.data["body"], "hello")

    def test_cannot_comment_on_a_hidden_post(self):
        self.post.is_hidden = True
        self.post.save()
        self.client.force_authenticate(self.user)
        response = self.send({"body": "Hello"})
        self.assertEqual(response.status_code, 404)
        self.assertEqual(Comment.objects.count(), 1)

    def test_cannot_comment_on_a_missing_post(self):
        self.client.force_authenticate(self.user)
        response = self.client.post(
            reverse("post-comments", args=[999999]), {"body": "Hello"}, format="json"
        )
        self.assertEqual(response.status_code, 404)

    def test_post_author_can_comment_on_their_own_post(self):
        self.client.force_authenticate(self.owner)
        response = self.send({"body": "Update from me"})
        self.assertEqual(response.status_code, 201)


class CommentUpdateTests(APITestCase):
    def setUp(self):
        self.post_owner = make_user("owner@example.com")
        self.author = make_user("author@example.com")
        self.other = make_user("other@example.com")
        self.post = make_post(self.post_owner)
        self.comment = make_comment(self.post, self.author, body="Original")

    def edit(self, comment, data):
        return self.client.patch(comment_url(comment), data, format="json")

    def test_author_can_edit_the_body(self):
        self.client.force_authenticate(self.author)
        response = self.edit(self.comment, {"body": "Edited"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["body"], "Edited")
        self.assertNotIn("replies", response.data)
        self.comment.refresh_from_db()
        self.assertEqual(self.comment.body, "Edited")

    def test_other_user_cannot_edit(self):
        self.client.force_authenticate(self.other)
        response = self.edit(self.comment, {"body": "Hacked"})
        self.assertEqual(response.status_code, 403)
        self.comment.refresh_from_db()
        self.assertEqual(self.comment.body, "Original")

    def test_post_author_cannot_edit_someone_elses_comment(self):
        self.client.force_authenticate(self.post_owner)
        response = self.edit(self.comment, {"body": "Hacked"})
        self.assertEqual(response.status_code, 403)

    def test_guest_cannot_edit(self):
        response = self.edit(self.comment, {"body": "Hacked"})
        self.assertEqual(response.status_code, 401)

    def test_superuser_cannot_edit_someone_elses_comment(self):
        self.client.force_authenticate(make_superuser())
        response = self.edit(self.comment, {"body": "Admin edit"})
        self.assertEqual(response.status_code, 403)
        self.comment.refresh_from_db()
        self.assertEqual(self.comment.body, "Original")

    def test_rejected_author_cannot_edit(self):
        rejected = make_user("rejected@example.com", status="rejected")
        comment = make_comment(self.post, rejected)
        self.client.force_authenticate(rejected)
        response = self.edit(comment, {"body": "Edit"})
        self.assertEqual(response.status_code, 403)

    def test_hidden_comment_is_404(self):
        self.comment.is_hidden = True
        self.comment.save()
        self.client.force_authenticate(self.author)
        response = self.edit(self.comment, {"body": "Edit"})
        self.assertEqual(response.status_code, 404)

    def test_comment_on_a_hidden_post_is_404(self):
        self.post.is_hidden = True
        self.post.save()
        self.client.force_authenticate(self.author)
        response = self.edit(self.comment, {"body": "Edit"})
        self.assertEqual(response.status_code, 404)

    def test_reply_under_a_hidden_parent_is_404(self):
        hidden_parent = make_comment(self.post, self.other, is_hidden=True)
        reply = make_comment(self.post, self.author, parent=hidden_parent)
        self.client.force_authenticate(self.author)
        response = self.edit(reply, {"body": "Edit"})
        self.assertEqual(response.status_code, 404)

    def test_put_is_not_allowed(self):
        self.client.force_authenticate(self.author)
        response = self.client.put(
            comment_url(self.comment), {"body": "Edit"}, format="json"
        )
        self.assertEqual(response.status_code, 405)

    def test_blank_body_is_rejected(self):
        self.client.force_authenticate(self.author)
        response = self.edit(self.comment, {"body": "   "})
        self.assertEqual(response.status_code, 400)

    def test_missing_body_is_rejected(self):
        self.client.force_authenticate(self.author)
        response = self.edit(self.comment, {})
        self.assertEqual(response.status_code, 400)

    def test_post_parent_and_author_are_ignored(self):
        other_post = make_post(self.post_owner, title="Other post")
        some_comment = make_comment(self.post, self.post_owner)
        self.client.force_authenticate(self.author)
        response = self.edit(
            self.comment,
            {
                "body": "Edited",
                "post": other_post.id,
                "parent": some_comment.id,
                "author": self.other.id,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.comment.refresh_from_db()
        self.assertEqual(self.comment.body, "Edited")
        self.assertEqual(self.comment.post, self.post)
        self.assertIsNone(self.comment.parent)
        self.assertEqual(self.comment.author, self.author)

    def test_author_can_still_edit_after_others_replied(self):
        make_comment(self.post, self.other, parent=self.comment)
        self.client.force_authenticate(self.author)
        response = self.edit(self.comment, {"body": "Clarified"})
        self.assertEqual(response.status_code, 200)


class CommentDeleteTests(APITestCase):
    def setUp(self):
        self.post_owner = make_user("owner@example.com")
        self.author = make_user("author@example.com")
        self.other = make_user("other@example.com")
        self.post = make_post(self.post_owner)
        self.comment = make_comment(self.post, self.author)

    def exists(self, comment):
        return Comment.objects.filter(pk=comment.pk).exists()

    def test_author_can_delete_a_comment_without_replies(self):
        self.client.force_authenticate(self.author)
        response = self.client.delete(comment_url(self.comment))
        self.assertEqual(response.status_code, 204)
        self.assertFalse(self.exists(self.comment))

    def test_author_can_delete_a_comment_with_only_their_own_replies(self):
        make_comment(self.post, self.author, parent=self.comment)
        make_comment(self.post, self.author, parent=self.comment)
        self.client.force_authenticate(self.author)
        response = self.client.delete(comment_url(self.comment))
        self.assertEqual(response.status_code, 204)
        self.assertEqual(Comment.objects.count(), 0)

    def test_delete_blocked_when_another_user_replied(self):
        reply = make_comment(self.post, self.other, parent=self.comment)
        self.client.force_authenticate(self.author)
        response = self.client.delete(comment_url(self.comment))
        self.assertEqual(response.status_code, 409)
        self.assertEqual(
            str(response.data["detail"]), CommentHasRepliesError.default_detail
        )
        self.assertEqual(response.data["detail"].code, "comment_has_replies")
        self.assertTrue(self.exists(self.comment))
        self.assertTrue(self.exists(reply))

    def test_delete_blocked_by_a_hidden_reply_from_another_user(self):
        make_comment(self.post, self.other, parent=self.comment, is_hidden=True)
        self.client.force_authenticate(self.author)
        response = self.client.delete(comment_url(self.comment))
        self.assertEqual(response.status_code, 409)
        self.assertTrue(self.exists(self.comment))

    def test_delete_blocked_by_a_reply_from_a_deleted_user(self):
        make_comment(self.post, None, parent=self.comment)
        self.client.force_authenticate(self.author)
        response = self.client.delete(comment_url(self.comment))
        self.assertEqual(response.status_code, 409)
        self.assertTrue(self.exists(self.comment))

    def test_reply_author_can_delete_their_own_reply(self):
        reply = make_comment(self.post, self.other, parent=self.comment)
        self.client.force_authenticate(self.other)
        response = self.client.delete(comment_url(reply))
        self.assertEqual(response.status_code, 204)
        self.assertFalse(self.exists(reply))
        self.assertTrue(self.exists(self.comment))

    def test_other_user_cannot_delete(self):
        self.client.force_authenticate(self.other)
        response = self.client.delete(comment_url(self.comment))
        self.assertEqual(response.status_code, 403)
        self.assertTrue(self.exists(self.comment))

    def test_non_author_who_replied_gets_403_not_409(self):
        make_comment(self.post, self.other, parent=self.comment)
        self.client.force_authenticate(self.other)
        response = self.client.delete(comment_url(self.comment))
        self.assertEqual(response.status_code, 403)

    def test_post_author_cannot_delete_someone_elses_comment(self):
        self.client.force_authenticate(self.post_owner)
        response = self.client.delete(comment_url(self.comment))
        self.assertEqual(response.status_code, 403)
        self.assertTrue(self.exists(self.comment))

    def test_guest_cannot_delete(self):
        response = self.client.delete(comment_url(self.comment))
        self.assertEqual(response.status_code, 401)
        self.assertTrue(self.exists(self.comment))

    def test_superuser_cannot_delete_someone_elses_comment(self):
        self.client.force_authenticate(make_superuser())
        response = self.client.delete(comment_url(self.comment))
        self.assertEqual(response.status_code, 403)
        self.assertTrue(self.exists(self.comment))

    def test_rejected_author_cannot_delete(self):
        rejected = make_user("rejected@example.com", status="rejected")
        comment = make_comment(self.post, rejected)
        self.client.force_authenticate(rejected)
        response = self.client.delete(comment_url(comment))
        self.assertEqual(response.status_code, 403)
        self.assertTrue(self.exists(comment))

    def test_hidden_comment_is_404(self):
        self.comment.is_hidden = True
        self.comment.save()
        self.client.force_authenticate(self.author)
        response = self.client.delete(comment_url(self.comment))
        self.assertEqual(response.status_code, 404)
        self.assertTrue(self.exists(self.comment))

    def test_comment_on_a_hidden_post_is_404(self):
        self.post.is_hidden = True
        self.post.save()
        self.client.force_authenticate(self.author)
        response = self.client.delete(comment_url(self.comment))
        self.assertEqual(response.status_code, 404)
        self.assertTrue(self.exists(self.comment))