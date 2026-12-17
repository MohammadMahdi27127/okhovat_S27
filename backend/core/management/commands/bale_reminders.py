"""Run one Bale reminder slot manually (also used by the scheduler)."""

import json
from datetime import date

from django.core.management.base import BaseCommand, CommandError

from core import bale as bale_client
from core import bale_reminders as engine


class Command(BaseCommand):
    help = "ارسال یک نوبت یادآوری بله (۲۰:۰۰/۲۲:۰۰ غیرفعالی، ۱۰:۰۰/۱۲:۰۰ پست رشد)."

    def add_arguments(self, parser):
        parser.add_argument("--slot", required=True, choices=engine.SLOTS,
                            help="نوبت یادآوری")
        parser.add_argument("--date", help="تاریخ محلی به شکل YYYY-MM-DD (پیش‌فرض: امروز تهران)")
        parser.add_argument("--user", action="append", dest="users", metavar="CODE",
                            help="فقط برای این کد گروهی (قابل تکرار)")
        parser.add_argument("--limit", type=int, help="حداکثر تعداد گیرنده")
        parser.add_argument("--pause", type=float,
                            help="فاصلهٔ ثانیه بین ارسال‌ها (پیش‌فرض از BALE_RATE_PER_SECOND)")
        parser.add_argument("--stale-minutes", type=int, default=15,
                            help="قفل «در حال ارسال» قدیمی‌تر از این مقدار آزاد می‌شود")
        parser.add_argument("--dry-run", action="store_true", help="بدون ارسال واقعی")
        parser.add_argument("--preview", action="store_true",
                            help="فقط فهرست گیرندگان واجد شرایط را نشان بده")

    def handle(self, *args, **options):
        day = date.fromisoformat(options["date"]) if options.get("date") else None
        codes = options.get("users")
        if options["preview"]:
            from django.utils import timezone
            day = day or timezone.localdate()
            members = engine.targets(options["slot"], day)
            if codes:
                members = [user for user in members if user.code in set(codes)]
            payload = [{"code": user.code, "name": user.name, "bale_id": user.bale_id}
                       for user in members]
            self.stdout.write(json.dumps({"slot": options["slot"], "day": day.isoformat(),
                                          "eligible": len(payload), "members": payload},
                                         ensure_ascii=False))
            return
        if not options["dry_run"] and not bale_client.configured():
            raise CommandError("BALE_ENABLED یا BALE_BOT_TOKEN تنظیم نشده است؛ "
                               "برای مشاهدهٔ گیرندگان از --preview یا --dry-run استفاده کنید.")
        summary = engine.run_slot(
            options["slot"], day=day, dry_run=options["dry_run"], codes=codes,
            limit=options.get("limit"), stale_minutes=options.get("stale_minutes", 15),
            pause=options.get("pause"),
        )
        self.stdout.write(json.dumps(summary, ensure_ascii=False))
