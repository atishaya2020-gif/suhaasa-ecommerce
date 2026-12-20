from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from rest_framework.test import APIClient


User = get_user_model()


@override_settings(
    REST_FRAMEWORK={
        "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.AllowAny"],
        "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework_simplejwt.authentication.JWTAuthentication"],
        "DEFAULT_THROTTLE_RATES": {"auth_login": "6/minute", "auth_register": "6/minute", "auth_refresh": "6/minute"},
    }
)
class AuthenticationSecurityTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.user = User.objects.create_user(
            username="secure@example.com",
            email="secure@example.com",
            password="StrongPass123!",
        )

    def login(self, email="secure@example.com", password="StrongPass123!", *, csrf=True):
        headers = {}
        if csrf:
            bootstrap = self.client.get("/api/analytics/csrf/")
            headers["HTTP_X_CSRFTOKEN"] = bootstrap.cookies["csrftoken"].value
        return self.client.post(
            "/api/auth/login/", {"email": email, "password": password}, format="json", **headers
        )

    def test_login_and_registration_require_csrf_tokens(self):
        client = Client(enforce_csrf_checks=True)
        response = client.post(
            "/api/auth/login/", {"email": self.user.email, "password": "StrongPass123!"}, format="json"
        )
        self.assertEqual(response.status_code, 403)
        response = client.post(
            "/api/auth/register/",
            {"email": "csrf@example.com", "password": "StrongPass123!"},
            format="json",
        )
        self.assertEqual(response.status_code, 403)

    def _csrf_client(self):
        client = Client(enforce_csrf_checks=True)
        client.get("/api/analytics/csrf/")
        return client

    def test_login_returns_access_token_but_not_refresh_token_body(self):
        response = self.login()

        self.assertEqual(response.status_code, 200)
        self.assertIn("access", response.data)
        self.assertNotIn("refresh", response.data)
        self.assertIn("suhaasa_refresh", response.cookies)
        self.assertTrue(response.cookies["suhaasa_refresh"]["httponly"])

    def test_registration_returns_cookie_refresh_token_and_preserves_shape(self):
        bootstrap = self.client.get("/api/analytics/csrf/")
        response = self.client.post(
            "/api/auth/register/",
            {"email": "new@example.com", "password": "StrongPass123!"},
            format="json",
            HTTP_X_CSRFTOKEN=bootstrap.cookies["csrftoken"].value,
        )

        self.assertEqual(response.status_code, 201)
        self.assertIn("access", response.data)
        self.assertNotIn("refresh", response.data)
        self.assertIn("suhaasa_refresh", response.cookies)

    def test_invalid_login_does_not_expose_account_details(self):
        response = self.login(password="wrong-password")

        self.assertEqual(response.status_code, 400)
        self.assertNotIn("secure@example.com", response.content.decode())
        self.assertNotIn("access", response.data)

    def test_login_is_throttled(self):
        for _ in range(25):
            self.login(password="wrong-password")
        response = self.login(password="wrong-password")

        self.assertEqual(response.status_code, 429)

    def test_refresh_rotates_cookie_and_rejects_reuse(self):
        login = self.login()
        old_refresh = login.cookies["suhaasa_refresh"].value
        self.client.cookies["suhaasa_refresh"] = old_refresh

        first = self.client.post("/api/auth/refresh/", {}, format="json")
        self.assertEqual(first.status_code, 200)
        self.assertIn("access", first.data)
        self.assertIn("suhaasa_refresh", first.cookies)
        self.assertNotEqual(first.cookies["suhaasa_refresh"].value, old_refresh)

        self.client.cookies["suhaasa_refresh"] = old_refresh
        reused = self.client.post("/api/auth/refresh/", {}, format="json")
        self.assertEqual(reused.status_code, 401)
        self.assertIn("suhaasa_refresh", reused.cookies)

    def test_logout_blacklists_refresh_and_clears_cookie(self):
        login = self.login()
        self.client.cookies["suhaasa_refresh"] = login.cookies["suhaasa_refresh"].value

        logout = self.client.post("/api/auth/logout/", {}, format="json")
        self.assertEqual(logout.status_code, 200)
        self.assertEqual(logout.cookies["suhaasa_refresh"]["max-age"], 0)

        refresh = self.client.post("/api/auth/refresh/", {}, format="json")
        self.assertEqual(refresh.status_code, 401)

    def test_refresh_without_cookie_is_unauthorized(self):
        response = self.client.post("/api/auth/refresh/", {}, format="json")
        self.assertEqual(response.status_code, 401)

    def test_authenticated_permission_boundary_remains_enforced(self):
        response = self.client.get("/api/auth/me/")
        self.assertIn(response.status_code, (401, 403))
