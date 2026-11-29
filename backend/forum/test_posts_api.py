from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework.test import APITestCase

from forum.exceptions import PostHasCommentsError
from forum.models import Comment, Post, Tag

User = get_user_model()
PASSWORD = "StrongPass123!"


def set_status(user, status, display_name=None):
    profile = user.profile
    profile.approval_status = status
    if display_name is not None:
        profile.display_name = display_name
    profile.save()
    return user


def make_user(email="farmer@example.com", status="approved", display_name=None):
    user = User.objects.create_user(email=email, password=PASSWORD)
    return set_status(user, status, display_name)


def make_superuser(email="admin@example.com"):
    user = User.objects.create_superuser(email=email, password=PASSWORD)
    return set_status(user, "approved")


def make_post(author, tags=(), **kwargs):
    defaults = {
        "post_type": "question",
        "title": "When to plant maize?",
        "body": "Is it too late to plant in August?",
    }
    defaults.update(kwargs)
    post = Post.objects.create(author=author, **defaults)
    for name in tags:
        post.tags.add(Tag.objects.get_or_create(name=name)[0])
    return post


def make_comment(post, author, **kwargs):
    return Comment.objects.create(post=post, author=author, body="A comment", **kwargs)


def list_url():
    return reverse("post-list")


def detail_url(post):
    return reverse("post-detail", args=[post.pk])


class PostReadTests(APITestCase):
    def setUp(self):
        self.author = make_user("author@example.com", display_name="Ade")

    def test_guest_can_list_posts(self):
        make_post(self.author)
        response = self.client.get(list_url())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)

    def test_list_excludes_hidden_posts(self):
        make_post(self.author, title="visible")
        make_post(self.author, title="hidden", is_hidden=True)
        response = self.client.get(list_url())
        titles = [p["title"] for p in response.data["results"]]
        self.assertEqual(titles, ["visible"])

    def test_list_is_paginated_20_per_page(self):
        Post.objects.bulk_create(
            [
                Post(author=self.author, post_type="question", title=f"t{i}", body="b")
                for i in range(21)
            ]
        )
        response = self.client.get(list_url())
        self.assertEqual(response.data["count"], 21)
        self.assertEqual(len(response.data["results"]), 20)
        self.assertIsNotNone(response.data["next"])

    def test_filter_by_type(self):
        make_post(self.author, title="q", post_type="question")
        make_post(self.author, title="a", post_type="article")
        response = self.client.get(list_url(), {"type": "article"})
        self.assertEqual([p["title"] for p in response.data["results"]], ["a"])

    def test_invalid_type_returns_400(self):
        response = self.client.get(list_url(), {"type": "rant"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("detail", response.data)

    def test_filter_by_tag_is_normalized(self):
        make_post(self.author, title="maize post", tags=["maize"])
        make_post(self.author, title="cassava post", tags=["cassava"])
        response = self.client.get(list_url(), {"tag": " Maize "})
        titles = [p["title"] for p in response.data["results"]]
        self.assertEqual(titles, ["maize post"])

    def test_list_has_excerpt_not_full_body(self):
        make_post(self.author, body="x" * 500)
        item = self.client.get(list_url()).data["results"][0]
        self.assertNotIn("body", item)
        self.assertLessEqual(len(item["excerpt"]), 200)

    def test_author_summary_has_no_private_fields(self):
        make_post(self.author)
        item = self.client.get(list_url()).data["results"][0]
        self.assertEqual(set(item["author"]), {"id", "display_name", "tier"})
        self.assertEqual(item["author"]["display_name"], "Ade")
        self.assertEqual(item["author"]["tier"], self.author.profile.tier)

    def test_deleted_author_shown_as_deleted_user(self):
        make_post(None)
        item = self.client.get(list_url()).data["results"][0]
        self.assertIsNone(item["author"]["id"])
        self.assertEqual(item["author"]["display_name"], "Deleted user")

    def test_blank_display_name_shown_as_farmer(self):
        nameless = make_user("nameless@example.com", display_name="")
        make_post(nameless)
        item = self.client.get(list_url()).data["results"][0]
        self.assertEqual(item["author"]["display_name"], "Farmer")

    def test_guest_can_read_detail_with_body(self):
        post = make_post(self.author, body="Full text")
        response = self.client.get(detail_url(post))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["body"], "Full text")

    def test_hidden_post_detail_is_404(self):
        post = make_post(self.author, is_hidden=True)
        response = self.client.get(detail_url(post))
        self.assertEqual(response.status_code, 404)

    def test_pending_and_rejected_users_can_read(self):
        post = make_post(self.author)
        for status in ("pending", "rejected"):
            with self.subTest(status=status):
                reader = make_user(f"{status}@example.com", status=status)
                self.client.force_authenticate(reader)
                self.assertEqual(self.client.get(list_url()).status_code, 200)
                self.assertEqual(self.client.get(detail_url(post)).status_code, 200)


class PostCreateTests(APITestCase):
    def setUp(self):
        self.user = make_user("farmer@example.com", display_name="Ade")
        self.payload = {
            "post_type": "question",
            "title": "When to plant maize?",
            "body": "Is it too late in August?",
            "tags": ["Maize", " maize ", "Soil"],
        }

    def test_approved_user_can_create_post(self):
        self.client.force_authenticate(self.user)
        response = self.client.post(list_url(), self.payload, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["tags"], ["maize", "soil"])
        self.assertEqual(response.data["author"]["id"], self.user.id)
        self.assertEqual(Post.objects.count(), 1)
        self.assertEqual(Tag.objects.count(), 2)

    def test_client_cannot_set_author_or_upvotes(self):
        other = make_user("other@example.com")
        self.client.force_authenticate(self.user)
        payload = {**self.payload, "author": other.id, "upvotes": 99}
        response = self.client.post(list_url(), payload, format="json")
        self.assertEqual(response.status_code, 201)
        post = Post.objects.get()
        self.assertEqual(post.author, self.user)
        self.assertEqual(post.upvotes, 0)

    def test_guest_cannot_create(self):
        response = self.client.post(list_url(), self.payload, format="json")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(Post.objects.count(), 0)

    def test_pending_user_cannot_create(self):
        pending = make_user("pending@example.com", status="pending")
        self.client.force_authenticate(pending)
        response = self.client.post(list_url(), self.payload, format="json")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(Post.objects.count(), 0)

    def test_rejected_user_cannot_create(self):
        rejected = make_user("rejected@example.com", status="rejected")
        self.client.force_authenticate(rejected)
        response = self.client.post(list_url(), self.payload, format="json")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(Post.objects.count(), 0)

    def test_invalid_post_type_rejected(self):
        self.client.force_authenticate(self.user)
        payload = {**self.payload, "post_type": "rant"}
        response = self.client.post(list_url(), payload, format="json")
        self.assertEqual(response.status_code, 400)

    def test_missing_title_rejected(self):
        self.client.force_authenticate(self.user)
        payload = {k: v for k, v in self.payload.items() if k != "title"}
        response = self.client.post(list_url(), payload, format="json")
        self.assertEqual(response.status_code, 400)

    def test_too_many_tags_rejected(self):
        self.client.force_authenticate(self.user)
        payload = {**self.payload, "tags": ["a", "b", "c", "d", "e", "f"]}
        response = self.client.post(list_url(), payload, format="json")
        self.assertEqual(response.status_code, 400)

    def test_five_tags_accepted(self):
        self.client.force_authenticate(self.user)
        payload = {**self.payload, "tags": ["a", "b", "c", "d", "e"]}
        response = self.client.post(list_url(), payload, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(len(response.data["tags"]), 5)

    def test_tag_name_over_30_characters_rejected(self):
        self.client.force_authenticate(self.user)
        payload = {**self.payload, "tags": ["a" * 31]}
        response = self.client.post(list_url(), payload, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Post.objects.count(), 0)

    def test_tag_name_of_30_characters_accepted(self):
        self.client.force_authenticate(self.user)
        payload = {**self.payload, "tags": ["a" * 30]}
        response = self.client.post(list_url(), payload, format="json")
        self.assertEqual(response.status_code, 201)


class PostUpdateTests(APITestCase):
    def setUp(self):
        self.author = make_user("author@example.com")
        self.other = make_user("other@example.com")
        self.post = make_post(self.author, tags=["maize"])

    def test_author_can_edit_post(self):
        self.client.force_authenticate(self.author)
        response = self.client.patch(
            detail_url(self.post), {"title": "New title"}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.post.refresh_from_db()
        self.assertEqual(self.post.title, "New title")

    def test_other_user_cannot_edit_post(self):
        self.client.force_authenticate(self.other)
        response = self.client.patch(
            detail_url(self.post), {"title": "Hacked"}, format="json"
        )
        self.assertEqual(response.status_code, 403)
        self.post.refresh_from_db()
        self.assertEqual(self.post.title, "When to plant maize?")

    def test_guest_cannot_edit_post(self):
        response = self.client.patch(
            detail_url(self.post), {"title": "Hacked"}, format="json"
        )
        self.assertEqual(response.status_code, 401)

    def test_post_type_cannot_change(self):
        self.client.force_authenticate(self.author)
        response = self.client.patch(
            detail_url(self.post), {"post_type": "article"}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.post.refresh_from_db()
        self.assertEqual(self.post.post_type, "question")

    def test_sending_the_same_post_type_is_accepted(self):
        self.client.force_authenticate(self.author)
        response = self.client.patch(
            detail_url(self.post), {"post_type": "question"}, format="json"
        )
        self.assertEqual(response.status_code, 200)

    def test_patch_replaces_tags(self):
        self.client.force_authenticate(self.author)
        response = self.client.patch(
            detail_url(self.post), {"tags": ["Soil"]}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["tags"], ["soil"])
        names = list(self.post.tags.values_list("name", flat=True))
        self.assertEqual(names, ["soil"])

    def test_cannot_edit_hidden_post(self):
        self.post.is_hidden = True
        self.post.save()
        self.client.force_authenticate(self.author)
        response = self.client.patch(
            detail_url(self.post), {"title": "Edit"}, format="json"
        )
        self.assertEqual(response.status_code, 404)

    def test_rejected_author_cannot_edit(self):
        rejected = make_user("rejected@example.com", status="rejected")
        post = make_post(rejected)
        self.client.force_authenticate(rejected)
        response = self.client.patch(
            detail_url(post), {"title": "Edit"}, format="json"
        )
        self.assertEqual(response.status_code, 403)

    def test_superuser_cannot_edit_someone_elses_post(self):
        admin = make_superuser()
        self.client.force_authenticate(admin)
        response = self.client.patch(
            detail_url(self.post), {"title": "Admin edit"}, format="json"
        )
        self.assertEqual(response.status_code, 403)
        self.post.refresh_from_db()
        self.assertEqual(self.post.title, "When to plant maize?")

    def test_author_can_still_edit_after_others_commented(self):
        make_comment(self.post, self.other)
        self.client.force_authenticate(self.author)
        response = self.client.patch(
            detail_url(self.post), {"title": "Clarified"}, format="json"
        )
        self.assertEqual(response.status_code, 200)


class PostDeleteTests(APITestCase):
    def setUp(self):
        self.author = make_user("author@example.com")
        self.other = make_user("other@example.com")
        self.post = make_post(self.author)

    def test_author_can_delete_post_without_comments(self):
        self.client.force_authenticate(self.author)
        response = self.client.delete(detail_url(self.post))
        self.assertEqual(response.status_code, 204)
        self.assertFalse(Post.objects.filter(pk=self.post.pk).exists())

    def test_author_can_delete_post_with_only_own_comments(self):
        make_comment(self.post, self.author)
        make_comment(self.post, self.author)
        self.client.force_authenticate(self.author)
        response = self.client.delete(detail_url(self.post))
        self.assertEqual(response.status_code, 204)
        self.assertFalse(Post.objects.filter(pk=self.post.pk).exists())
        self.assertEqual(Comment.objects.count(), 0)

    def test_delete_blocked_when_another_user_commented(self):
        make_comment(self.post, self.other)
        self.client.force_authenticate(self.author)
        response = self.client.delete(detail_url(self.post))
        self.assertEqual(response.status_code, 409)
        self.assertEqual(
            str(response.data["detail"]), PostHasCommentsError.default_detail
        )
        self.assertEqual(response.data["detail"].code, "post_has_comments")
        self.assertTrue(Post.objects.filter(pk=self.post.pk).exists())
        self.assertEqual(Comment.objects.count(), 1)

    def test_delete_blocked_by_comment_from_deleted_user(self):
        make_comment(self.post, None)
        self.client.force_authenticate(self.author)
        response = self.client.delete(detail_url(self.post))
        self.assertEqual(response.status_code, 409)
        self.assertTrue(Post.objects.filter(pk=self.post.pk).exists())

    def test_delete_blocked_by_hidden_comment_from_another_user(self):
        make_comment(self.post, self.other, is_hidden=True)
        self.client.force_authenticate(self.author)
        response = self.client.delete(detail_url(self.post))
        self.assertEqual(response.status_code, 409)
        self.assertTrue(Post.objects.filter(pk=self.post.pk).exists())

    def test_other_user_cannot_delete_post(self):
        self.client.force_authenticate(self.other)
        response = self.client.delete(detail_url(self.post))
        self.assertEqual(response.status_code, 403)
        self.assertTrue(Post.objects.filter(pk=self.post.pk).exists())

    def test_non_author_gets_403_not_409(self):
        make_comment(self.post, self.other)
        self.client.force_authenticate(self.other)
        response = self.client.delete(detail_url(self.post))
        self.assertEqual(response.status_code, 403)

    def test_guest_cannot_delete(self):
        response = self.client.delete(detail_url(self.post))
        self.assertEqual(response.status_code, 401)
        self.assertTrue(Post.objects.filter(pk=self.post.pk).exists())

    def test_superuser_cannot_delete_someone_elses_post(self):
        admin = make_superuser()
        self.client.force_authenticate(admin)
        response = self.client.delete(detail_url(self.post))
        self.assertEqual(response.status_code, 403)
        self.assertTrue(Post.objects.filter(pk=self.post.pk).exists())

    def test_rejected_author_cannot_delete(self):
        rejected = make_user("rejected@example.com", status="rejected")
        post = make_post(rejected)
        self.client.force_authenticate(rejected)
        response = self.client.delete(detail_url(post))
        self.assertEqual(response.status_code, 403)
        self.assertTrue(Post.objects.filter(pk=post.pk).exists())

    def test_cannot_delete_hidden_post(self):
        self.post.is_hidden = True
        self.post.save()
        self.client.force_authenticate(self.author)
        response = self.client.delete(detail_url(self.post))
        self.assertEqual(response.status_code, 404)
        self.assertTrue(Post.objects.filter(pk=self.post.pk).exists())