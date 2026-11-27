from rest_framework.response import Response
from rest_framework.test import APIRequestFactory, APITestCase, force_authenticate
from rest_framework.views import APIView

from .models import Profile, User
from .permissions import IsApproved


class ApprovedOnlyView(APIView):
    permission_classes = [IsApproved]

    def get(self, request):
        return Response({"ok": True})


class IsApprovedTests(APITestCase):
    def setUp(self):
        self.factory = APIRequestFactory()
        self.view = ApprovedOnlyView.as_view()
        self.user = User.objects.create_user(
            email="a@example.com", password="Str0ngPass!2026"
        )

    def call(self, user=None):
        request = self.factory.get("/")
        if user:
            force_authenticate(request, user=user)
        return self.view(request)

    def set_status(self, status):
        self.user.profile.approval_status = status
        self.user.profile.save()

    def test_anonymous_is_blocked(self):
        self.assertEqual(self.call().status_code, 401)

    def test_pending_user_is_blocked(self):
        self.assertEqual(self.call(self.user).status_code, 403)

    def test_rejected_user_is_blocked(self):
        self.set_status(Profile.ApprovalStatus.REJECTED)
        self.assertEqual(self.call(self.user).status_code, 403)

    def test_approved_user_is_allowed(self):
        self.set_status(Profile.ApprovalStatus.APPROVED)
        self.assertEqual(self.call(self.user).status_code, 200)