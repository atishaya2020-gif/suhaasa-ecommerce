from unittest import TestCase

from .production import resolve_deployment_environment, validate_production_environment


class ProductionEnvironmentValidationTests(TestCase):
    def valid_values(self):
        return {
            "secret_key": "a-production-secret-that-is-not-the-development-fallback",
            "debug": False,
            "allowed_hosts": "shop.example.com,api.example.com",
            "cors_origins": "https://shop.example.com",
            "csrf_origins": "https://shop.example.com",
            "db_engine": "postgresql",
            "secure_cookies": True,
            "db_name": "svaasa_test",
            "db_user": "svaasa",
            "db_password": "not-a-real-password",
            "db_host": "db.internal",
            "db_port": "5432",
            "db_sslmode": "verify-full",
            "db_connect_timeout": 10,
        }

    def assert_invalid(self, **overrides):
        values = self.valid_values()
        values.update(overrides)
        with self.assertRaises(ValueError):
            validate_production_environment(**values)

    def test_missing_environment_is_rejected(self):
        with self.assertRaises(ValueError):
            resolve_deployment_environment(None)

    def test_empty_environment_is_rejected(self):
        with self.assertRaises(ValueError):
            resolve_deployment_environment("  ")

    def test_invalid_environment_is_rejected(self):
        with self.assertRaises(ValueError):
            resolve_deployment_environment("prodution")

    def test_explicit_development_environment_is_supported(self):
        self.assertEqual(resolve_deployment_environment("development"), "development")

    def test_explicit_production_environment_is_supported(self):
        self.assertEqual(resolve_deployment_environment("production"), "production")

    def test_valid_production_configuration(self):
        result = validate_production_environment(**self.valid_values())
        self.assertEqual(result["allowed_hosts"], ["shop.example.com", "api.example.com"])

    def test_missing_secret_is_rejected(self):
        self.assert_invalid(secret_key="")

    def test_insecure_secret_is_rejected(self):
        # Too short
        self.assert_invalid(secret_key="short")
        # Too few unique characters
        self.assert_invalid(secret_key="a" * 50)
        # Starts with django-insecure-
        self.assert_invalid(secret_key="django-insecure-" + "a" * 50)

    def test_development_fallback_secret_is_rejected(self):
        self.assert_invalid(secret_key="dev-only-change-me")

    def test_debug_true_is_rejected(self):
        self.assert_invalid(debug=True)

    def test_missing_hosts_are_rejected(self):
        self.assert_invalid(allowed_hosts="")

    def test_missing_cors_origins_are_rejected(self):
        self.assert_invalid(cors_origins="")

    def test_missing_csrf_origins_are_rejected(self):
        self.assert_invalid(csrf_origins="")

    def test_wildcard_credentialed_cors_is_rejected(self):
        self.assert_invalid(cors_origins="*")

    def test_invalid_database_engine_is_rejected(self):
        self.assert_invalid(db_engine="postgres")

    def test_sqlite_is_rejected_in_production(self):
        self.assert_invalid(db_engine="sqlite")

    def test_insecure_production_cookies_are_rejected(self):
        self.assert_invalid(secure_cookies=False)

    def test_missing_postgresql_database_name_is_rejected(self):
        self.assert_invalid(db_name="")

    def test_missing_postgresql_database_user_is_rejected(self):
        self.assert_invalid(db_user="")

    def test_missing_postgresql_database_password_is_rejected(self):
        self.assert_invalid(db_password="")

    def test_missing_postgresql_database_host_is_rejected(self):
        self.assert_invalid(db_host="")

    def test_invalid_postgresql_port_is_rejected(self):
        self.assert_invalid(db_port="not-a-port")

    def test_invalid_postgresql_sslmode_is_rejected(self):
        self.assert_invalid(db_sslmode="unsafe")

    def test_samesite_parsing(self):
        from .production import parse_samesite
        self.assertEqual(parse_samesite(None), "Lax")
        self.assertEqual(parse_samesite("none"), None)
        self.assertEqual(parse_samesite("lax"), "Lax")
        self.assertEqual(parse_samesite("STRICT"), "Strict")
        with self.assertRaises(ValueError):
            parse_samesite("invalid")

