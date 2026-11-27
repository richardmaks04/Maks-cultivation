from rest_framework.test import APITestCase

from accounts.models import Profile, User

LIST = "/api/admin/farmers/"
PASSWORD = "Str0ngPass!2026"


def make_user(email, **extra):
    return User.objects.create_user(email=email, password=PASSWORD, **extra)


class FarmerApprovalTests(APITestCase):
    def setUp(self):
        self.moderator = make_user("mod@example.com", is_staff=True)
        self.farmer = make_user("farmer@example.com")
        self.approved = make_user("approved@example.com")
        self.approved.profile.approval_status = Profile.ApprovalStatus.APPROVED
        self.approved.profile.save()

    def approve_url(self, profile):
        return f"/api/admin/farmers/{profile.id}/approve/"

    def reject_url(self, profile):
        return f"/api/admin/farmers/{profile.id}/reject/"

    def test_list_requires_authentication(self):
        self.assertEqual(self.client.get(LIST).status_code, 401)

    def test_list_forbidden_for_regular_user(self):
        self.client.force_authenticate(self.farmer)
        self.assertEqual(self.client.get(LIST).status_code, 403)

    def test_list_defaults_to_pending_queue(self):
        self.client.force_authenticate(self.moderator)
        res = self.client.get(LIST)
        self.assertEqual(res.status_code, 200)
        emails = {row["email"] for row in res.data["results"]}
        self.assertIn("farmer@example.com", emails)
        self.assertNotIn("approved@example.com", emails)

    def test_list_can_filter_by_status(self):
        self.client.force_authenticate(self.moderator)
        res = self.client.get(LIST, {"status": "approved"})
        emails = {row["email"] for row in res.data["results"]}
        self.assertEqual(emails, {"approved@example.com"})

    def test_moderator_can_approve(self):
        self.client.force_authenticate(self.moderator)
        res = self.client.post(self.approve_url(self.farmer.profile))
        self.assertEqual(res.status_code, 200)
        self.farmer.profile.refresh_from_db()
        self.assertEqual(self.farmer.profile.approval_status, "approved")

    def test_moderator_can_reject_with_reason(self):
        self.client.force_authenticate(self.moderator)
        res = self.client.post(
            self.reject_url(self.farmer.profile),
            {"reason": "Could not verify farm location"},
            format="json",
        )
        self.assertEqual(res.status_code, 200)
        self.farmer.profile.refresh_from_db()
        self.assertEqual(self.farmer.profile.approval_status, "rejected")
        self.assertEqual(
            self.farmer.profile.rejection_reason, "Could not verify farm location"
        )

    def test_approving_a_rejected_user_clears_the_reason(self):
        self.client.force_authenticate(self.moderator)
        self.client.post(self.reject_url(self.farmer.profile), {"reason": "Unclear"}, format="json")
        self.client.post(self.approve_url(self.farmer.profile))
        self.farmer.profile.refresh_from_db()
        self.assertEqual(self.farmer.profile.approval_status, "approved")
        self.assertEqual(self.farmer.profile.rejection_reason, "")

    def test_regular_user_cannot_approve(self):
        self.client.force_authenticate(self.approved)
        res = self.client.post(self.approve_url(self.farmer.profile))
        self.assertEqual(res.status_code, 403)
        self.farmer.profile.refresh_from_db()
        self.assertEqual(self.farmer.profile.approval_status, "pending")

    def test_approve_unknown_profile_returns_404(self):
        self.client.force_authenticate(self.moderator)
        res = self.client.post("/api/admin/farmers/999999/approve/")
        self.assertEqual(res.status_code, 404)