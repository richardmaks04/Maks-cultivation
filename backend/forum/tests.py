from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from forum.models import Comment, Post, Tag, Vote

User = get_user_model()


def make_user(email="farmer@example.com"):
    return User.objects.create_user(email=email, password="StrongPass123!")


def make_post(author, **kwargs):
    defaults = {
        "post_type": Post.PostType.QUESTION,
        "title": "When to plant maize?",
        "body": "Is it too late to plant in August?",
    }
    defaults.update(kwargs)
    return Post.objects.create(author=author, **defaults)


class TagModelTests(TestCase):
    def test_name_is_lowercased_and_stripped(self):
        tag = Tag.objects.create(name="  Maize ")
        self.assertEqual(tag.name, "maize")

    def test_name_is_unique(self):
        Tag.objects.create(name="maize")
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Tag.objects.create(name="MAIZE")

    def test_normalize_name_helper(self):
        self.assertEqual(Tag.normalize_name("  Maize "), "maize")


class PostModelTests(TestCase):
    def setUp(self):
        self.user = make_user()

    def test_defaults(self):
        post = make_post(self.user)
        self.assertEqual(post.upvotes, 0)
        self.assertFalse(post.is_hidden)

    def test_can_attach_tags(self):
        post = make_post(self.user)
        post.tags.add(Tag.objects.create(name="maize"), Tag.objects.create(name="soil"))
        self.assertEqual(post.tags.count(), 2)

    def test_invalid_post_type_rejected(self):
        post = Post(author=self.user, post_type="rant", title="x", body="y")
        with self.assertRaises(ValidationError):
            post.full_clean()

    def test_newest_post_first(self):
        first = make_post(self.user, title="first")
        second = make_post(self.user, title="second")
        self.assertEqual(list(Post.objects.all()), [second, first])

    def test_deleting_author_keeps_post(self):
        post = make_post(self.user)
        self.user.delete()
        post.refresh_from_db()
        self.assertIsNone(post.author)


class CommentModelTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.post = make_post(self.user)

    def test_is_hidden_defaults_to_false(self):
        comment = Comment.objects.create(post=self.post, author=self.user, body="Hi")
        self.assertFalse(comment.is_hidden)

    def test_reply_links_to_parent(self):
        parent = Comment.objects.create(post=self.post, author=self.user, body="Top")
        reply = Comment.objects.create(
            post=self.post, author=self.user, body="Reply", parent=parent
        )
        self.assertEqual(list(parent.replies.all()), [reply])

    def test_deleting_parent_deletes_replies(self):
        parent = Comment.objects.create(post=self.post, author=self.user, body="Top")
        Comment.objects.create(
            post=self.post, author=self.user, body="Reply", parent=parent
        )
        parent.delete()
        self.assertEqual(Comment.objects.count(), 0)

    def test_deleting_post_deletes_comments(self):
        Comment.objects.create(post=self.post, author=self.user, body="Hi")
        self.post.delete()
        self.assertEqual(Comment.objects.count(), 0)

    def test_deleting_author_keeps_comment(self):
        other = make_user("other@example.com")
        comment = Comment.objects.create(post=self.post, author=other, body="Hi")
        other.delete()
        comment.refresh_from_db()
        self.assertIsNone(comment.author)


class VoteModelTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.post = make_post(self.user)

    def test_one_vote_per_user_per_post(self):
        Vote.objects.create(user=self.user, post=self.post)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Vote.objects.create(user=self.user, post=self.post)

    def test_different_users_can_vote_on_same_post(self):
        other = make_user("other@example.com")
        Vote.objects.create(user=self.user, post=self.post)
        Vote.objects.create(user=other, post=self.post)
        self.assertEqual(self.post.votes.count(), 2)

    def test_deleting_post_deletes_votes(self):
        Vote.objects.create(user=self.user, post=self.post)
        self.post.delete()
        self.assertEqual(Vote.objects.count(), 0)

    def test_deleting_user_deletes_their_votes(self):
        other = make_user("other@example.com")
        Vote.objects.create(user=other, post=self.post)
        other.delete()
        self.assertEqual(Vote.objects.count(), 0)


class AdminRegistrationTests(TestCase):
    def test_forum_models_are_registered(self):
        for model in (Tag, Post, Comment, Vote):
            with self.subTest(model=model.__name__):
                self.assertTrue(admin.site.is_registered(model))