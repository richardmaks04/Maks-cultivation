from django.test import TestCase
from django.urls import reverse

from forum import services
from forum.factories import make_comment, make_post, make_superuser, make_user
from forum.models import Comment, Post


class AdminModerationActionTests(TestCase):
    def setUp(self):
        self.admin_user = make_superuser("admin@example.com")
        self.client.force_login(self.admin_user)
        self.author = make_user("author@example.com")
        self.post = make_post(self.author)
        self.comment = make_comment(self.post, self.author)

    def run_action(self, model_name, action, obj):
        url = reverse(f"admin:forum_{model_name}_changelist")
        data = {"action": action, "_selected_action": [obj.pk]}
        return self.client.post(url, data, follow=True)

    def test_hide_selected_posts_action(self):
        response = self.run_action("post", "hide_selected_posts", self.post)
        self.assertEqual(response.status_code, 200)
        post = Post.objects.get(pk=self.post.pk)
        self.assertTrue(post.is_hidden)
        self.assertEqual(post.hidden_by, self.admin_user)
        self.assertIsNotNone(post.hidden_at)

    def test_hide_action_skips_posts_that_are_already_hidden(self):
        other_moderator = make_user("mod@example.com")
        services.hide_post(post=self.post, moderator=other_moderator, reason="first")
        self.run_action("post", "hide_selected_posts", self.post)
        post = Post.objects.get(pk=self.post.pk)
        self.assertEqual(post.hidden_by, other_moderator)
        self.assertEqual(post.hidden_reason, "first")

    def test_unhide_selected_posts_action(self):
        services.hide_post(post=self.post, moderator=self.admin_user)
        self.run_action("post", "unhide_selected_posts", self.post)
        post = Post.objects.get(pk=self.post.pk)
        self.assertFalse(post.is_hidden)
        self.assertIsNone(post.hidden_at)
        self.assertIsNone(post.hidden_by)

    def test_hide_selected_comments_action(self):
        self.run_action("comment", "hide_selected_comments", self.comment)
        comment = Comment.objects.get(pk=self.comment.pk)
        self.assertTrue(comment.is_hidden)
        self.assertEqual(comment.hidden_by, self.admin_user)

    def test_unhide_selected_comments_action(self):
        services.hide_comment(comment=self.comment, moderator=self.admin_user)
        self.run_action("comment", "unhide_selected_comments", self.comment)
        comment = Comment.objects.get(pk=self.comment.pk)
        self.assertFalse(comment.is_hidden)
        self.assertIsNone(comment.hidden_by)

    def test_is_hidden_is_read_only_on_the_post_change_page(self):
        url = reverse("admin:forum_post_change", args=[self.post.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'name="is_hidden"')

    def test_is_hidden_is_read_only_on_the_comment_change_page(self):
        url = reverse("admin:forum_comment_change", args=[self.comment.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'name="is_hidden"')