from django.urls import reverse
from rest_framework.test import APITestCase

from forum.exceptions import CannotUpvoteOwnPostError
from forum.factories import make_post, make_user
from forum.models import Post, Vote


def upvote_url(post):
    return reverse("post-upvote", args=[post.pk])


class UpvoteToggleTests(APITestCase):
    def setUp(self):
        self.author = make_user("author@example.com")
        self.voter = make_user("voter@example.com")
        self.voter2 = make_user("voter2@example.com")
        self.post = make_post(self.author)

    def toggle(self, user, post=None):
        self.client.force_authenticate(user)
        return self.client.post(upvote_url(post or self.post))

    def test_approved_user_can_upvote(self):
        response = self.toggle(self.voter)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {"upvoted": True, "upvotes": 1})
        self.assertTrue(Vote.objects.filter(user=self.voter, post=self.post).exists())
        self.post.refresh_from_db()
        self.assertEqual(self.post.upvotes, 1)

    def test_toggling_twice_returns_to_zero_with_no_leftover_vote(self):
        first = self.toggle(self.voter)
        second = self.toggle(self.voter)
        self.assertEqual(first.data, {"upvoted": True, "upvotes": 1})
        self.assertEqual(second.data, {"upvoted": False, "upvotes": 0})
        self.assertFalse(Vote.objects.filter(user=self.voter, post=self.post).exists())
        self.assertEqual(Vote.objects.count(), 0)
        self.post.refresh_from_db()
        self.assertEqual(self.post.upvotes, 0)

    def test_third_toggle_upvotes_again(self):
        self.toggle(self.voter)
        self.toggle(self.voter)
        response = self.toggle(self.voter)
        self.assertEqual(response.data, {"upvoted": True, "upvotes": 1})
        self.assertEqual(Vote.objects.filter(user=self.voter, post=self.post).count(), 1)

    def test_two_users_upvote_independently(self):
        self.toggle(self.voter)
        response = self.toggle(self.voter2)
        self.assertEqual(response.data, {"upvoted": True, "upvotes": 2})
        self.assertEqual(Vote.objects.filter(post=self.post).count(), 2)

    def test_removing_an_upvote_only_removes_your_own(self):
        self.toggle(self.voter)
        self.toggle(self.voter2)
        response = self.toggle(self.voter)
        self.assertEqual(response.data, {"upvoted": False, "upvotes": 1})
        remaining = list(Vote.objects.filter(post=self.post).values_list("user", flat=True))
        self.assertEqual(remaining, [self.voter2.id])

    def test_counter_changes_from_the_database_value(self):
        Post.objects.filter(pk=self.post.pk).update(upvotes=5)
        response = self.toggle(self.voter)
        self.assertEqual(response.data["upvotes"], 6)
        self.post.refresh_from_db()
        self.assertEqual(self.post.upvotes, 6)

    def test_cannot_upvote_your_own_post(self):
        response = self.toggle(self.author)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            str(response.data["detail"]), CannotUpvoteOwnPostError.default_detail
        )
        self.assertEqual(response.data["detail"].code, "cannot_upvote_own_post")
        self.assertEqual(Vote.objects.count(), 0)
        self.post.refresh_from_db()
        self.assertEqual(self.post.upvotes, 0)

    def test_post_with_a_deleted_author_can_be_upvoted(self):
        orphan = make_post(None, title="Orphan")
        response = self.toggle(self.voter, orphan)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {"upvoted": True, "upvotes": 1})

    def test_guest_cannot_upvote(self):
        response = self.client.post(upvote_url(self.post))
        self.assertEqual(response.status_code, 401)
        self.assertEqual(Vote.objects.count(), 0)

    def test_pending_and_rejected_users_cannot_upvote(self):
        for status in ("pending", "rejected"):
            with self.subTest(status=status):
                blocked = make_user(f"{status}@example.com", status=status)
                response = self.toggle(blocked)
                self.assertEqual(response.status_code, 403)
        self.assertEqual(Vote.objects.count(), 0)

    def test_hidden_post_returns_404(self):
        self.post.is_hidden = True
        self.post.save()
        response = self.toggle(self.voter)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(Vote.objects.count(), 0)

    def test_missing_post_returns_404(self):
        self.client.force_authenticate(self.voter)
        response = self.client.post(reverse("post-upvote", args=[999999]))
        self.assertEqual(response.status_code, 404)

    def test_get_is_not_allowed(self):
        self.client.force_authenticate(self.voter)
        response = self.client.get(upvote_url(self.post))
        self.assertEqual(response.status_code, 405)