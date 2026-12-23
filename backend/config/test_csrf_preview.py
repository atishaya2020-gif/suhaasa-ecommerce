from django.test import Client, TestCase, override_settings
from .production import validate_production_environment


class PreviewCsrfWildcardTests(TestCase):
    def test_preview_wildcard_passes_production_validation(self):
        # Verify that require_origins / validate_production_environment accepts wildcard subdomains
        result = validate_production_environment(
            secret_key="a-production-secret-that-is-not-the-development-fallback",
            debug=False,
            allowed_hosts="shop.example.com",
            cors_origins="https://shop.example.com",
            csrf_origins="https://shop.example.com,https://*.svaasa-storefront.pages.dev",
            db_engine="postgresql",
            secure_cookies=True,
            db_name="svaasa_test",
            db_user="svaasa",
            db_password="not-a-real-password",
            db_host="db.internal",
            db_port="5432",
            db_sslmode="verify-full",
            db_connect_timeout=10,
        )
        self.assertIn("https://*.svaasa-storefront.pages.dev", result["csrf_origins"])

    @override_settings(
        ALLOWED_HOSTS=["svaasa-backend.onrender.com", "testserver"],
        CSRF_TRUSTED_ORIGINS=[
            "https://svaasa-storefront.com",
            "https://*.svaasa-storefront.pages.dev",
        ]
    )
    def test_csrf_trusted_origins_preview_subdomains(self):
        client = Client(enforce_csrf_checks=True)

        # 1. Obtain CSRF cookie from analytics csrf bootstrap endpoint
        bootstrap_resp = client.get(
            "/api/analytics/csrf/",
            HTTP_HOST="svaasa-backend.onrender.com",
            HTTP_ORIGIN="https://a8216445.svaasa-storefront.pages.dev",
        )
        self.assertEqual(bootstrap_resp.status_code, 200)
        csrf_token = bootstrap_resp.cookies["csrftoken"].value

        # 2. Test preview origin 1: https://a8216445.svaasa-storefront.pages.dev
        resp1 = client.post(
            "/api/analytics/track/",
            {"event": "test"},
            content_type="application/json",
            HTTP_HOST="svaasa-backend.onrender.com",
            HTTP_ORIGIN="https://a8216445.svaasa-storefront.pages.dev",
            HTTP_REFERER="https://a8216445.svaasa-storefront.pages.dev/checkout",
            HTTP_X_CSRFTOKEN=csrf_token,
        )
        self.assertIn(resp1.status_code, {200, 201, 204, 400}) # 400/200/etc means CSRF passed and view processed it

        # 3. Test preview origin 2: another subdomain https://preview999.svaasa-storefront.pages.dev
        resp2 = client.post(
            "/api/analytics/track/",
            {"event": "test"},
            content_type="application/json",
            HTTP_HOST="svaasa-backend.onrender.com",
            HTTP_ORIGIN="https://preview999.svaasa-storefront.pages.dev",
            HTTP_REFERER="https://preview999.svaasa-storefront.pages.dev/",
            HTTP_X_CSRFTOKEN=csrf_token,
        )
        self.assertNotEqual(resp2.status_code, 403)

        # 4. Test main production origin: https://svaasa-storefront.com
        resp3 = client.post(
            "/api/analytics/track/",
            {"event": "test"},
            content_type="application/json",
            HTTP_HOST="svaasa-backend.onrender.com",
            HTTP_ORIGIN="https://svaasa-storefront.com",
            HTTP_REFERER="https://svaasa-storefront.com/",
            HTTP_X_CSRFTOKEN=csrf_token,
        )
        self.assertNotEqual(resp3.status_code, 403)

        # 5. Test unrelated domain: https://evil.com (should receive 403 CSRF failure)
        resp4 = client.post(
            "/api/analytics/track/",
            {"event": "test"},
            content_type="application/json",
            HTTP_HOST="svaasa-backend.onrender.com",
            HTTP_ORIGIN="https://evil.com",
            HTTP_REFERER="https://evil.com/",
            HTTP_X_CSRFTOKEN=csrf_token,
        )
        self.assertEqual(resp4.status_code, 403)
