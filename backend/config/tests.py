from unittest.mock import patch

from django.db.utils import DatabaseError
from django.test import TestCase


class HealthEndpointTests(TestCase):
    def test_liveness_is_backward_compatible_and_does_not_require_database(self):
        with patch("config.urls.connection.cursor", side_effect=AssertionError("database should not be queried")):
            response = self.client.get("/api/health/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok", "service": "suhaasa-api"})

    def test_readiness_queries_database_and_returns_safe_response(self):
        response = self.client.get("/api/ready/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ready", "service": "suhaasa-api"})

    def test_readiness_returns_service_unavailable_on_database_failure(self):
        with patch("config.urls.connection.cursor", side_effect=DatabaseError("database details must not escape")):
            response = self.client.get("/api/ready/")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            response.json(),
            {"status": "unavailable", "service": "suhaasa-api", "dependency": "database"},
        )
        self.assertNotIn("database details", response.content.decode())
