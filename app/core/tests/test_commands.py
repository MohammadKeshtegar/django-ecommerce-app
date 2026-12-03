"""
Test custom Django management commands.
"""

from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db.utils import OperationalError
from django.test import SimpleTestCase


@patch("core.management.commands.wait_for_db.connections")
class CommandTests(SimpleTestCase):
    """Test commands."""

    @patch("time.sleep")
    def test_wait_for_db_ready(self, patched_sleep, patched_connections):
        """Test if the database is ready"""
        patched_connections["default"].ensure_connection.return_value = None

        call_command("wait_for_db")

        patched_connections["default"].ensure_connection.assert_called_once_with()
        patched_sleep.assert_not_called()


    @patch("time.sleep")
    def test_wait_for_db_delay(self, patched_sleep, patched_connections):
        """Test if the database is available after some delay"""
        patched_connections["default"].ensure_connection.side_effect = [OperationalError, OperationalError, None]

        call_command("wait_for_db")

        self.assertEqual(patched_connections["default"].ensure_connection.call_count, 3)
        self.assertEqual(patched_sleep.call_count, 2)


    @patch("time.monotonic")
    @patch("time.sleep")
    def test_wait_for_db_timeout(self, patched_sleep, patched_monotonic, patched_connections):
        patched_connections["default"].ensure_connection.side_effect = OperationalError
        patched_monotonic.side_effect = [0, 61]

        with self.assertRaises(CommandError):
            call_command("wait_for_db")

        self.assertEqual(patched_connections["default"].ensure_connection.call_count, 1)
        patched_sleep.assert_not_called()