from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from forum.factories import make_comment, make_post, make_user
from forum.models import Comment, Post


class HiddenStateTests(TestCase):
    """Rules for the hidden fields on Post and Comment, checked on both models."""

    def setUp(self):
        self.author = make_user("author@example.com")
        self.moderator = make_user("mod@example.com")
        self.post = make_post(self.author)
        self.comment = make_comment(self.post, self.author)

    def targets(self):
        return ((Post, self.post), (Comment, self.comment))

    def test_hidden_row_without_hidden_at_is_rejected_by_the_database(self):
        for model, obj in self.targets():
            with self.subTest(model=model.__name__):
                with self.assertRaises(IntegrityError):
                    with transaction.atomic():
                        model.objects.filter(pk=obj.pk).update(is_hidden=True)

    def test_visible_row_with_moderation_data_is_rejected_by_the_database(self):
        changes = (
            ("hidden_at", {"hidden_at": timezone.now()}),
            ("hidden_by", {"hidden_by": self.moderator}),
            ("hidden_reason", {"hidden_reason": "Spam"}),
        )
        for model, obj in self.targets():
            for field, update in changes:
                with self.subTest(model=model.__name__, field=field):
                    with self.assertRaises(IntegrityError):
                        with transaction.atomic():
                            model.objects.filter(pk=obj.pk).update(**update)

    def test_hidden_row_may_lack_a_moderator_and_a_reason(self):
        for model, obj in self.targets():
            with self.subTest(model=model.__name__):
                model.objects.filter(pk=obj.pk).update(
                    is_hidden=True, hidden_at=timezone.now()
                )
                obj.refresh_from_db()
                self.assertTrue(obj.is_hidden)

    def test_save_fills_hidden_at_when_hidden(self):
        for model, obj in self.targets():
            with self.subTest(model=model.__name__):
                obj.is_hidden = True
                obj.save()
                obj.refresh_from_db()
                self.assertIsNotNone(obj.hidden_at)

    def test_save_clears_moderation_data_when_unhidden(self):
        for model, obj in self.targets():
            with self.subTest(model=model.__name__):
                obj.is_hidden = True
                obj.hidden_by = self.moderator
                obj.hidden_reason = "Spam"
                obj.save()
                obj.is_hidden = False
                obj.save()
                obj.refresh_from_db()
                self.assertIsNone(obj.hidden_at)
                self.assertIsNone(obj.hidden_by)
                self.assertEqual(obj.hidden_reason, "")

    def test_deleting_the_moderator_keeps_the_row_hidden(self):
        for model, obj in self.targets():
            with self.subTest(model=model.__name__):
                moderator = make_user(f"mod-{model.__name__}@example.com")
                obj.is_hidden = True
                obj.hidden_by = moderator
                obj.save()
                moderator.delete()
                obj.refresh_from_db()
                self.assertTrue(obj.is_hidden)
                self.assertIsNone(obj.hidden_by)
                self.assertIsNotNone(obj.hidden_at)