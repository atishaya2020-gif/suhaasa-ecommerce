from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from .models import StoreSetting, StoreSettingAudit
from .registry import SETTING_DEFINITIONS, validate_value

User = get_user_model()


@override_settings(SVAASA_ADMIN_OWNER_USERNAME="owner")
class StoreSettingsTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="owner", password="StrongPass123!", is_staff=True, is_superuser=True)
        self.client.force_login(self.user)

    def test_registry_rejects_secrets_and_bad_types(self):
        self.assertNotIn("RAZORPAY_KEY_SECRET", SETTING_DEFINITIONS)
        with self.assertRaises(ValueError):
            validate_value("not_allowlisted", "secret")
        with self.assertRaises(ValueError):
            validate_value("storefront_enabled", "true")

    def test_create_update_and_audit(self):
        response = self.client.post("/api/owner/settings/", {"key": "store_name", "value": "Demo Store"}, content_type="application/json")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(StoreSettingAudit.objects.count(), 1)
        response = self.client.patch("/api/owner/settings/store_name/", {"value": "Updated Store"}, content_type="application/json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(StoreSettingAudit.objects.count(), 2)
        self.assertEqual(StoreSettingAudit.objects.latest("id").old_value, "Demo Store")

    def test_unknown_setting_is_rejected(self):
        response = self.client.post("/api/owner/settings/", {"key": "database_password", "value": "x"}, content_type="application/json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(StoreSetting.objects.count(), 0)

    def test_create_update_low_stock_threshold(self):
        # First, ensure setting exists or create it
        self.client.post("/api/owner/settings/", {"key": "low_stock_threshold", "value": 5}, content_type="application/json")
        response = self.client.patch("/api/owner/settings/low_stock_threshold/", {"value": 3}, content_type="application/json")
        self.assertEqual(response.status_code, 200, response.json())
        self.assertEqual(StoreSetting.objects.get(key="low_stock_threshold").value, 3)
