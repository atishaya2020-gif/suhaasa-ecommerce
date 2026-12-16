from io import StringIO

from django.core.management import call_command
from django.test import TestCase


class OperationalStatusCommandTests(TestCase):
    def test_status_command_is_read_only_and_reports_sections(self):
        output = StringIO()
        call_command("operational_status", stdout=output)
        text = output.getvalue()
        self.assertIn("read-only", text)
        self.assertIn("NORMAL pending payment reservations:", text)
        self.assertIn("MANUAL payment reconciliation:", text)
        self.assertIn("MANUAL refund reconciliation:", text)
        self.assertIn("MANUAL webhook retry/review:", text)
        self.assertIn("CONFIRMED inventory problems", text)
