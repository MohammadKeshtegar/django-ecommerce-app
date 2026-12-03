"""
Django command to wait for the database to be available.
"""

import time

from django.core.management.base import BaseCommand, CommandError
from django.db import connections
from django.db.utils import OperationalError

# Django wraps the psycopg OperationalError, so no need to import explicitly from psycopg.

class Command(BaseCommand):
    """Django command to wait for database"""

    def handle(self, *args, **options):
        """Entrypoint for command"""
        self.stdout.write("Waiting for the database...")
        start = time.monotonic()
        timeout = 60
        while True:
            try:
                # self.check(databases=["default"]) # Old approach
                connections["default"].ensure_connection()
                break
            except OperationalError:
                # Preventing from checking for database status for ever
                if time.monotonic() - start > timeout:
                    raise CommandError("Database not available after 60 seconds.")

                self.stdout.write("Database unavailable, waiting 1 second...")
                time.sleep(1)

        self.stdout.write(self.style.SUCCESS("Database available!"))
