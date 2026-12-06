from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from rest_framework.test import APITestCase

from forum.factories import make_comment, make_post, make_user
from forum.models import Post, Vote


def list_url():
    return reverse("post-list")


def detail_url(post):
    return reverse("post-detail", args=[post.pk])


def upvote_url(post):
    return reverse("post-upvote", args=[post.pk])


class CommentCountTests(APITestCase):
    def setUp(self):
        self.author = make_user("author@example.com")
        self.commenter = make_user("commenter@example.com")
        self.post = make_post(self.author)

    def detail_count(self, post=None):
        response = self.client.get(detail_url(post or self.post))
        self.assertEqual(response.status_code, 200)
        return response.data["comment_count"]

    def test_post_without_comments_has_zero(self):
        self.assertEqual(self.detail_count(), 0)

    def test_counts_top_level_comments_and_replies(self):
        top = make_comment(self.post, self.commenter)
        make_comment(self.post, self.commenter)
        make_comment(self.post, self.author, parent=top)
        self.assertEqual(self.detail_count(), 3)

    def test_hidden_comment_is_not_counted(self):
        make_comment(self.post, self.commenter)
        make_comment(self.post, self.commenter, is_hidden=True)
        self.assertEqual(self.detail_count(), 1)

    def test_hidden_reply_is_not_counted(self):
        top = make_comment(self.post, self.commenter)
        make_comment(self.post, self.author, parent=top)
        make_comment(self.post, self.author, parent=top, is_hidden=True)
        self.assertEqual(self.detail_count(), 2)

    def test_replies_under_a_hidden_parent_are_not_counted(self):
        hidden = make_comment(self.post, self.commenter, is_hidden=True)
        make_comment(self.post, self.author, parent=hidden)
        self.assertEqual(self.detail_count(), 0)

    def test_count_matches_what_the_comment_list_shows(self):
        make_comment(self.post, self.commenter)
        hidden_top = make_comment(self.post, self.commenter, is_hidden=True)
        make_comment(self.post, self.author, parent=hidden_top)
        thread = make_comment(self.post, self.commenter)
        make_comment(self.post, self.author, parent=thread, is_hidden=True)
        make_comment(self.post, self.author, parent=thread)

        results = self.client.get(
            reverse("post-comments", args=[self.post.pk])
        ).data["results"]
        shown = len(results) + sum(len(c["replies"]) for c in results)
        self.assertEqual(shown, 3)
        self.assertEqual(self.detail_count(), shown)

    def test_list_and_detail_agree(self):
        make_comment(self.post, self.commenter)
        make_comment(self.post, self.commenter)
        listed = self.client.get(list_url()).data["results"][0]
        self.assertEqual(listed["comment_count"], 2)
        self.assertEqual(self.detail_count(), 2)

    def test_count_is_correct_with_a_tag_filter(self):
        tagged = make_post(self.author, tags=["maize", "soil"], title="Tagged")
        for _ in range(3):
            make_comment(tagged, self.commenter)
        results = self.client.get(list_url(), {"tag": "maize"}).data["results"]
        self.assertEqual([p["id"] for p in results], [tagged.id])
        self.assertEqual(results[0]["comment_count"], 3)

    def test_counts_are_kept_apart_per_post(self):
        other = make_post(self.author, title="Other")
        make_comment(self.post, self.commenter)
        make_comment(self.post, self.commenter)
        make_comment(other, self.commenter)
        counts = {
            p["id"]: p["comment_count"]
            for p in self.client.get(list_url()).data["results"]
        }
        self.assertEqual(counts[self.post.id], 2)
        self.assertEqual(counts[other.id], 1)


class HasUpvotedTests(APITestCase):
    def setUp(self):
        self.author = make_user("author@example.com")
        self.voter = make_user("voter@example.com")
        self.other = make_user("other@example.com")
        self.post = make_post(self.author)
        Vote.objects.create(user=self.voter, post=self.post)

    def listed(self, post):
        results = self.client.get(list_url()).data["results"]
        return next(p for p in results if p["id"] == post.id)

    def test_guest_sees_false_in_list_and_detail(self):
        self.assertFalse(self.listed(self.post)["has_upvoted"])
        detail = self.client.get(detail_url(self.post))
        self.assertFalse(detail.data["has_upvoted"])

    def test_voter_sees_true_in_list_and_detail(self):
        self.client.force_authenticate(self.voter)
        self.assertTrue(self.listed(self.post)["has_upvoted"])
        detail = self.client.get(detail_url(self.post))
        self.assertTrue(detail.data["has_upvoted"])

    def test_another_user_sees_false(self):
        self.client.force_authenticate(self.other)
        self.assertFalse(self.listed(self.post)["has_upvoted"])

    def test_flag_follows_the_toggle(self):
        self.client.force_authenticate(self.other)
        self.client.post(upvote_url(self.post))
        self.assertTrue(self.listed(self.post)["has_upvoted"])
        self.client.post(upvote_url(self.post))
        self.assertFalse(self.listed(self.post)["has_upvoted"])

    def test_flag_is_per_post(self):
        second = make_post(self.author, title="Second")
        self.client.force_authenticate(self.voter)
        self.assertTrue(self.listed(self.post)["has_upvoted"])
        self.assertFalse(self.listed(second)["has_upvoted"])


class QueryCountTests(APITestCase):
    def setUp(self):
        self.voter = make_user("voter@example.com")

    def populate(self, count, prefix):
        for i in range(count):
            author = make_user(f"{prefix}{i}@example.com")
            post = make_post(author, tags=[f"{prefix}tag{i}"], title=f"{prefix}{i}")
            top = make_comment(post, author)
            make_comment(post, author, parent=top)
            Vote.objects.create(user=self.voter, post=post)

    def test_list_query_count_does_not_grow_with_posts(self):
        for label, viewer in (("guest", None), ("member", self.voter)):
            with self.subTest(viewer=label):
                Post.objects.all().delete()
                self.client.force_authenticate(viewer)

                self.populate(2, f"{label}a")
                with CaptureQueriesContext(connection) as few:
                    self.assertEqual(self.client.get(list_url()).status_code, 200)

                self.populate(8, f"{label}b")
                with CaptureQueriesContext(connection) as many:
                    response = self.client.get(list_url())

                self.assertEqual(response.data["count"], 10)
                self.assertEqual(len(few), len(many))