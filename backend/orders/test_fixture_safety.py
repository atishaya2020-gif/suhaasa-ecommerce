from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings


User = get_user_model()


@override_settings(DEPLOYMENT_ENV="demo", SVAASA_DEMO_MODE=True)
class PlaywrightFixtureSafetyTests(TestCase):
    def fixture_env(self):
        return {
            "PLAYWRIGHT_ADMIN_USERNAME": "playwright-admin-test",
            "PLAYWRIGHT_ADMIN_PASSWORD": "generated-admin-password",
            "PLAYWRIGHT_TEST_PASSWORD": "generated-test-password",
        }

    def run_fixture_command(self):
        with patch.dict("os.environ", self.fixture_env(), clear=False):
            call_command("ensure_playwright_fixtures", stdout=StringIO())

    def test_production_environment_is_rejected(self):
        with override_settings(DEPLOYMENT_ENV="production"):
            with patch.dict("os.environ", self.fixture_env(), clear=False):
                with self.assertRaises(CommandError):
                    call_command("ensure_playwright_fixtures", stdout=StringIO())

    def test_demo_environment_is_required(self):
        with override_settings(DEPLOYMENT_ENV="development"):
            with patch.dict("os.environ", self.fixture_env(), clear=False):
                with self.assertRaises(CommandError):
                    call_command("ensure_playwright_fixtures", stdout=StringIO())

    def test_demo_mode_is_required(self):
        with override_settings(SVAASA_DEMO_MODE=False):
            with patch.dict("os.environ", self.fixture_env(), clear=False):
                with self.assertRaises(CommandError):
                    call_command("ensure_playwright_fixtures", stdout=StringIO())

    def test_existing_real_account_is_not_promoted_or_password_reset(self):
        existing = User.objects.create_user(
            username="playwright-admin-test",
            email="real-owner@example.com",
            password="original-password",
            is_staff=False,
            is_superuser=False,
        )
        with patch.dict("os.environ", self.fixture_env(), clear=False):
            with self.assertRaises(CommandError):
                call_command("ensure_playwright_fixtures", stdout=StringIO())

        existing.refresh_from_db()
        self.assertFalse(existing.is_staff)
        self.assertFalse(existing.is_superuser)
        self.assertTrue(existing.check_password("original-password"))

    def test_missing_credentials_are_rejected(self):
        with patch.dict(
            "os.environ",
            {
                "PLAYWRIGHT_ADMIN_USERNAME": "",
                "PLAYWRIGHT_ADMIN_PASSWORD": "",
                "PLAYWRIGHT_TEST_PASSWORD": "",
            },
            clear=False,
        ):
            with self.assertRaises(CommandError):
                call_command("ensure_playwright_fixtures", stdout=StringIO())
