"""Process durable Daily Growth Google Sheets outbox jobs."""
import time

from django.core.management.base import BaseCommand

from core import growth_sheets


class Command(BaseCommand):
    help = "Send queued coach-specific Daily Growth reports to Google Sheets."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="Process at most one queued row.")
        parser.add_argument("--sleep", type=int, default=10, help="Seconds between queue checks.")

    def handle(self, *args, **options):
        if not 1 <= options["sleep"] <= 300:
            self.stderr.write("sleep must be between 1 and 300 seconds")
            return
        if options["once"]:
            growth_sheets.process_next()
            return
        self.stdout.write("growth sheets worker started")
        while True:
            try:
                if not growth_sheets.process_next():
                    time.sleep(options["sleep"])
            except Exception as error:
                # Error messages can contain sensitive URLs; retain only type.
                self.stderr.write(f"growth sheets worker recovered from {type(error).__name__}")
                time.sleep(options["sleep"])
