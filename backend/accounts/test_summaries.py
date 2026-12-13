from django.contrib.auth import get_user_model
from django.test import TestCase

from .summaries import user_summary

User = get_user_model()


class UserSummaryTests(TestCase):
    def test_deleted_user(self):
        self.assertEqual(
            user_summary(None),
            {"id": None, "display_name": "Deleted user", "tier": None},
        )

    def test_user_without_profile(self):
        user = User.objects.create_user(email="c@example.com", password="StrongPass123")
        user.profile.delete()
        user = User.objects.get(pk=user.pk)  # drop the cached profile
        self.assertEqual(
            user_summary(user),
            {"id": user.id, "display_name": "Farmer", "tier": None},
        )    

    def test_blank_display_name_becomes_farmer(self):
        user = User.objects.create_user(email="a@example.com", password="StrongPass123")
        self.assertEqual(
            user_summary(user),
            {"id": user.id, "display_name": "Farmer", "tier": "novice"},
        )

    def test_named_user(self):
        user = User.objects.create_user(email="b@example.com", password="StrongPass123")
        user.profile.display_name = "  Ade  "
        user.profile.save()
        self.assertEqual(user_summary(user)["display_name"], "Ade")