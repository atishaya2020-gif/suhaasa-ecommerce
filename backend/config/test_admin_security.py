from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse


User = get_user_model()


class AdminSecurityTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = Client(enforce_csrf_checks=True)
        self.staff = User.objects.create_user(
            username="admin-security",
            password="StrongPass123!",
            is_staff=True,
            is_superuser=True,
        )
        self.customer = User.objects.create_user(
            username="admin-customer",
            password="StrongPass123!",
        )

    def test_customer_cannot_access_admin(self):
        self.client.force_login(self.customer)
        response = self.client.get(reverse("admin:index"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login/", response["Location"])

    def test_admin_login_sets_session_cookie_and_logout_clears_session(self):
        login_url = reverse("admin:login")
        login_page = self.client.get(login_url)
        token = login_page.cookies["csrftoken"].value
        response = self.client.post(
            login_url,
            {"username": self.staff.username, "password": "StrongPass123!", "csrfmiddlewaretoken": token},
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn("sessionid", response.cookies)
        self.assertTrue(response.cookies["sessionid"]["httponly"])
        self.assertEqual(response.cookies["sessionid"]["samesite"], "Lax")

        csrf_token = self.client.cookies["csrftoken"].value
        logout = self.client.post(
            reverse("admin:logout"),
            {"csrfmiddlewaretoken": csrf_token},
        )
        self.assertEqual(logout.status_code, 200)
        self.assertFalse(self.client.session.get("_auth_user_id"))

    def test_admin_login_rejects_missing_csrf(self):
        response = self.client.post(
            reverse("admin:login"),
            {"username": self.staff.username, "password": "StrongPass123!"},
        )
        self.assertEqual(response.status_code, 403)

    @override_settings(REST_FRAMEWORK={"DEFAULT_THROTTLE_RATES": {}})
    @override_settings(DEPLOYMENT_ENV="production")
    @patch("config.admin_security.cache.get", side_effect=RuntimeError("cache unavailable"))
    def test_production_admin_login_fails_closed_when_cache_is_unavailable(self, cache_get):
        response = self.client.post(reverse("admin:login"), {})
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("cache unavailable", response.content.decode())

    @override_settings(DEPLOYMENT_ENV="development")
    @patch("config.admin_security.cache.get", side_effect=RuntimeError("cache unavailable"))
    def test_development_admin_login_keeps_local_fallback_when_cache_is_unavailable(self, cache_get):
        response = self.client.post(reverse("admin:login"), {})
        self.assertNotEqual(response.status_code, 503)

    def test_admin_csrf_cookie_attributes(self):
        response = self.client.get(reverse("admin-api-csrf"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("csrftoken", response.cookies)
        cookie = response.cookies["csrftoken"]
        # CSRF token must be readable by frontend JS for X-CSRFToken header
        self.assertFalse(bool(cookie["httponly"]))
        # Production settings will use None (Secure=True), otherwise default is Lax
        samesite = settings.CSRF_COOKIE_SAMESITE
        if samesite is None:
            self.assertTrue(cookie["secure"])
            self.assertEqual(cookie["samesite"], "")
        else:
            self.assertEqual(cookie["samesite"], samesite)


    def test_admin_login_throttle_rejects_repeated_attempts(self):
        url = reverse("admin:login")
        login_page = self.client.get(url)
        token = login_page.cookies["csrftoken"].value
        with patch("config.admin_security.ADMIN_LOGIN_LIMIT", 2):
            for _ in range(2):
                response = self.client.post(
                    url,
                    {"username": self.staff.username, "password": "wrong", "csrfmiddlewaretoken": token},
                )
                self.assertEqual(response.status_code, 200)
            response = self.client.post(
                url,
                {"username": self.staff.username, "password": "wrong", "csrfmiddlewaretoken": token},
            )
        self.assertEqual(response.status_code, 429)

