import threading
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

from django.contrib.auth import get_user_model
from django.db import OperationalError, close_old_connections, connections
from django.test import TransactionTestCase

from .models import GuestSession
from .views import get_or_create_user_session


class SQLiteSessionConcurrencyTests(TransactionTestCase):
    """Focused evidence for the SQLite-only session creation mitigation."""

    reset_sequences = True

    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="sqlite-concurrency-user", password="test-password-123"
        )

    def test_parallel_initialization_reuses_one_session(self):
        barrier = threading.Barrier(6)

        def create_session():
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                return get_or_create_user_session(self.user).pk
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=6) as executor:
            ids = [future.result(timeout=30) for future in [executor.submit(create_session) for _ in range(6)]]

        self.assertEqual(len(set(ids)), 1)
        self.assertEqual(GuestSession.objects.filter(user=self.user).count(), 1)

    def test_existing_session_is_reused(self):
        existing = GuestSession.objects.create(user=self.user)
        self.assertEqual(get_or_create_user_session(self.user).pk, existing.pk)
        self.assertEqual(GuestSession.objects.filter(user=self.user).count(), 1)

    def test_transient_lock_errors_are_retried_with_bound(self):
        errors = [OperationalError("database is locked")] * 2
        real_create = GuestSession.objects.create

        def flaky_create(*args, **kwargs):
            if errors:
                raise errors.pop(0)
            return real_create(*args, **kwargs)

        with mock.patch.object(GuestSession.objects, "create", side_effect=flaky_create) as create:
            session = get_or_create_user_session(self.user)

        self.assertEqual(session.user_id, self.user.pk)
        self.assertEqual(create.call_count, 3)
        self.assertLessEqual(create.call_count, 5)

    def test_exhausted_lock_retries_propagate(self):
        with mock.patch.object(
            GuestSession.objects,
            "create",
            side_effect=OperationalError("database is locked"),
        ) as create:
            with self.assertRaises(OperationalError):
                get_or_create_user_session(self.user)

        self.assertEqual(create.call_count, 5)

    def test_unrelated_operational_errors_are_not_swallowed(self):
        error = OperationalError("disk I/O error")
        with mock.patch.object(GuestSession.objects, "create", side_effect=error) as create:
            with self.assertRaisesRegex(OperationalError, "disk I/O error"):
                get_or_create_user_session(self.user)
        self.assertEqual(create.call_count, 1)

    def test_non_sqlite_path_retains_single_row_lock_attempt(self):
        with mock.patch.object(connections["default"], "vendor", "postgresql"):
            with mock.patch.object(GuestSession.objects, "create", side_effect=OperationalError("deadlock detected")) as create:
                with self.assertRaisesRegex(OperationalError, "deadlock detected"):
                    get_or_create_user_session(self.user)
        self.assertEqual(create.call_count, 1)
