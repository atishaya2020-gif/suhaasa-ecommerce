import importlib
import os
import sys
from unittest.mock import patch

from django.test import TestCase, override_settings
from config.production import validate_production_environment, validate_cloudinary_configuration


class ProductionCloudinaryStorageValidationTests(TestCase):
    def test_missing_cloudinary_config_fails_in_production(self):
        with self.assertRaises(ValueError):
            validate_cloudinary_configuration(
                cloud_name="",
                api_key="test",
                api_secret="test",
            )
        with self.assertRaises(ValueError):
            validate_cloudinary_configuration(
                cloud_name="my-cloud",
                api_key="",
                api_secret="test",
            )
        with self.assertRaises(ValueError):
            validate_cloudinary_configuration(
                cloud_name="my-cloud",
                api_key="test",
                api_secret="",
            )

    def test_valid_cloudinary_configuration(self):
        # Should not raise
        validate_cloudinary_configuration(
            cloud_name="my-cloud",
            api_key="test-key",
            api_secret="test-secret",
        )

    def test_production_environment_validates_cloudinary_when_enabled(self):
        with self.assertRaises(ValueError):
            validate_production_environment(
                secret_key="a" * 50,
                debug=False,
                allowed_hosts="example.com",
                cors_origins="https://example.com",
                csrf_origins="https://example.com",
                db_engine="postgresql",
                secure_cookies=True,
                ssl_redirect=True,
                trusted_proxy_ssl=True,
                db_name="db",
                db_user="user",
                db_password="pw",
                db_host="localhost",
                use_cloudinary=True,
                cloud_name="", # missing
                api_key="test",
                api_secret="test",
            )

    def _production_environ(self, **overrides):
        environ = {
            "DJANGO_ENV": "production",
            "DJANGO_SECRET_KEY": "a-production-secret-that-is-not-the-development-fallback",
            "DJANGO_DEBUG": "False",
            "DJANGO_ALLOWED_HOSTS": "api.example.com",
            "CORS_ALLOWED_ORIGINS": "https://shop.example.com",
            "CSRF_TRUSTED_ORIGINS": "https://shop.example.com",
            "DB_ENGINE": "postgresql",
            "DB_NAME": "svaasa",
            "DB_USER": "svaasa",
            "DB_PASSWORD": "not-a-real-password",
            "DB_HOST": "db.internal",
            "DB_PORT": "5432",
            "DB_SSLMODE": "require",
            "DJANGO_SECURE_COOKIES": "True",
            "DJANGO_SECURE_SSL_REDIRECT": "True",
            "DJANGO_TRUSTED_PROXY_SSL": "True",
            "SVAASA_DEMO_MODE": "False",
        }
        environ.update(overrides)
        return environ

    def _reload_settings(self, environ):
        for module_name in list(sys.modules):
            if module_name == "config.settings" or module_name.startswith("config.settings."):
                sys.modules.pop(module_name, None)
        with patch.dict(os.environ, environ, clear=False):
            return importlib.import_module("config.settings")

    def test_production_settings_import_defines_cloudinary_before_validation(self):
        settings_module = self._reload_settings(self._production_environ(USE_CLOUDINARY="False"))
        self.assertFalse(settings_module.USE_CLOUDINARY)
        self.assertEqual(
            settings_module.STORAGES["default"]["BACKEND"],
            "django.core.files.storage.FileSystemStorage",
        )

    def test_production_settings_enable_cloudinary_storage_when_configured(self):
        settings_module = self._reload_settings(self._production_environ(
            USE_CLOUDINARY="True",
            CLOUDINARY_CLOUD_NAME="example-cloud",
            CLOUDINARY_API_KEY="example-key",
            CLOUDINARY_API_SECRET="example-secret",
        ))
        self.assertTrue(settings_module.USE_CLOUDINARY)
        self.assertEqual(
            settings_module.STORAGES["default"]["BACKEND"],
            "cloudinary_storage.storage.MediaCloudinaryStorage",
        )
        self.assertEqual(settings_module.CLOUDINARY_STORAGE["CLOUD_NAME"], "example-cloud")

    def test_production_settings_reject_missing_cloudinary_credentials(self):
        with self.assertRaises(ValueError):
            self._reload_settings(self._production_environ(USE_CLOUDINARY="True"))
