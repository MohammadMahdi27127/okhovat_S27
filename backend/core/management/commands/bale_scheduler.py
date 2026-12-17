"""Long-running scheduler for the four daily Bale reminder slots.

Supervisor keeps one instance alive; the process survives restarts and, after a
restart, recomputes the due slot from the wall clock inside the misfire grace
window. Delivery rows make every slot idempotent, so a second pass (or a second
worker) can never send the same message twice.
"""

import json
import logging
import time

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone

from core import bale as bale_client
from core import bale_reminders as engine

log = logging.getLogger("okhovat.bale")


class Command(BaseCommand):
    help = "زمان‌بند روزانهٔ بله (۱۰:۰۰، ۱۲:۰۰، ۲۰:۰۰، ۲۲:۰۰ به وقت تهران)."

    def add_arguments(self, parser):
        parser.add_argument("--sleep", type=int, default=30, help="فاصلهٔ بررسی ثانیه‌ای")
        parser.add_argument("--once", action="store_true", help="یک دور بررسی و خروج")
        parser.add_argument("--dry-run", action="store_true", help="بدون ارسال واقعی")

    def handle(self, *args, **options):
        dry_run = options["dry_run"]
        sleep_for = max(5, int(options["sleep"]))
        idle_reported = False
        while True:
            now = timezone.localtime()
            if not dry_run and not bale_client.configured():
                # Keep the process alive without touching delivery state.
                if not idle_reported:
                    log.warning("bale_scheduler idle: BALE_ENABLED/BALE_BOT_TOKEN not configured")
                    idle_reported = True
            else:
                idle_reported = False
                day = now.date()
                for slot in engine.due_slots(now):
                    if engine.already_ran(slot, day):
                        continue
                    try:
                        summary = engine.run_slot(slot, day, dry_run=dry_run)
                        self.stdout.write(json.dumps(summary, ensure_ascii=False), ending="\n")
                        self.stdout.flush()
                    except Exception:
                        log.exception("bale_scheduler slot failed slot=%s", slot)
            if options["once"]:
                return
            time.sleep(sleep_for)
