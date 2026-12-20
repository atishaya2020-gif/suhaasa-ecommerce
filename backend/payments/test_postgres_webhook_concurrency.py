import threading
import unittest
from concurrent.futures import ThreadPoolExecutor

from django.db import close_old_connections, connection
from django.test import TransactionTestCase, override_settings
from django.utils import timezone

from .models import WebhookEvent
from .views import _claim_webhook_event, _complete_webhook_event, _fail_webhook_event


@override_settings(ALLOWED_HOSTS=["testserver", "localhost", "127.0.0.1"])
class PostgreSQLWebhookConcurrencyTests(TransactionTestCase):
    reset_sequences = True

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if connection.vendor != "postgresql":
            raise unittest.SkipTest("These tests require disposable PostgreSQL; SQLite cannot provide row-level lock evidence.")

    def run_claimers(self, event_ids):
        barrier = threading.Barrier(len(event_ids))

        def claim(event_id):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                return event_id, _claim_webhook_event(event_id, "payment.failed", now=timezone.now())
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=len(event_ids)) as executor:
            return [future.result(timeout=30) for future in [executor.submit(claim, event_id) for event_id in event_ids]]

    def test_same_event_id_has_one_active_claim_under_concurrency(self):
        event_id = "pg-concurrent-same-event"
        results = self.run_claimers([event_id, event_id])
        tokens = [token for _, token in results if token]
        self.assertEqual(len(tokens), 1)
        self.assertEqual(WebhookEvent.objects.filter(event_id=event_id).count(), 1)

    def test_distinct_event_ids_can_be_claimed_concurrently(self):
        event_ids = ["pg-concurrent-event-a", "pg-concurrent-event-b"]
        results = self.run_claimers(event_ids)
        self.assertTrue(all(token for _, token in results))
        self.assertEqual(WebhookEvent.objects.filter(event_id__in=event_ids).count(), 2)

    def test_active_expired_stale_and_failure_claim_lifecycle_on_postgres(self):
        event_id = "pg-claim-lifecycle"
        first = _claim_webhook_event(event_id, "payment.failed", now=timezone.now())
        self.assertTrue(first)
        self.assertIsNone(_claim_webhook_event(event_id, "payment.failed", now=timezone.now()))

        event = WebhookEvent.objects.get(event_id=event_id)
        event.lease_expires_at = timezone.now()
        event.save(update_fields=["lease_expires_at"])
        second = _claim_webhook_event(event_id, "payment.failed", now=timezone.now())
        self.assertTrue(second)
        self.assertNotEqual(first, second)
        self.assertEqual(_complete_webhook_event(event_id, first), 0)
        self.assertEqual(_fail_webhook_event(event_id, first), 0)
        self.assertEqual(_fail_webhook_event(event_id, second), 1)

        third = _claim_webhook_event(event_id, "payment.failed", now=timezone.now())
        self.assertTrue(third)
        self.assertEqual(_complete_webhook_event(event_id, third), 1)
        self.assertFalse(_claim_webhook_event(event_id, "payment.failed", now=timezone.now()))
