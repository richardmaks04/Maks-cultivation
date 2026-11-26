from rest_framework.test import APITestCase

from .models import User

REGISTER = "/api/auth/register/"
LOGIN = "/api/auth/login/"
REFRESH = "/api/auth/refresh/"
ME = "/api/auth/me/"
PASSWORD = "Str0ngPass!2026"


class AuthTests(APITestCase):
    def register(self, email="farmer@example.com", **extra):
        data = {"email": email, "password": PASSWORD, **extra}
        return self.client.post(REGISTER, data, format="json")

    def login(self, email="farmer@example.com", password=PASSWORD):
        return self.client.post(LOGIN, {"email": email, "password": password}, format="json")

    def authenticate(self):
        self.register()
        token = self.login().data["access"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def test_register_creates_pending_novice_profile(self):
        res = self.register(display_name="Ada", location="Oyo")
        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.data["profile"]["approval_status"], "pending")
        self.assertEqual(res.data["profile"]["tier"], "novice")
        self.assertEqual(res.data["profile"]["display_name"], "Ada")
        self.assertNotIn("password", res.data)

    def test_register_duplicate_email_rejected(self):
        self.register()
        self.assertEqual(self.register().status_code, 400)

    def test_register_weak_password_rejected(self):
        res = self.client.post(REGISTER, {"email": "a@example.com", "password": "123"}, format="json")
        self.assertEqual(res.status_code, 400)
        self.assertEqual(User.objects.count(), 0)

    def test_login_returns_tokens(self):
        self.register()
        res = self.login()
        self.assertEqual(res.status_code, 200)
        self.assertIn("access", res.data)
        self.assertIn("refresh", res.data)

    def test_login_wrong_password_rejected(self):
        self.register()
        self.assertEqual(self.login(password="wrong-password").status_code, 401)

    def test_refresh_returns_new_access_token(self):
        self.register()
        refresh = self.login().data["refresh"]
        res = self.client.post(REFRESH, {"refresh": refresh}, format="json")
        self.assertEqual(res.status_code, 200)
        self.assertIn("access", res.data)

    def test_me_requires_authentication(self):
        self.assertEqual(self.client.get(ME).status_code, 401)

    def test_me_returns_user_and_profile(self):
        self.authenticate()
        res = self.client.get(ME)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["email"], "farmer@example.com")
        self.assertEqual(res.data["profile"]["approval_status"], "pending")

    def test_me_can_update_bio_but_not_tier_or_status(self):
        self.authenticate()
        res = self.client.patch(
            ME,
            {"profile": {"bio": "Maize farmer", "tier": "expert", "approval_status": "approved"}},
            format="json",
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["profile"]["bio"], "Maize farmer")
        self.assertEqual(res.data["profile"]["tier"], "novice")
        self.assertEqual(res.data["profile"]["approval_status"], "pending")