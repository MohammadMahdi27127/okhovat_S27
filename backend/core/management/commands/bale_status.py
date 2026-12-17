"""Report Bale reminder state: configuration, today's deliveries and last runs."""

import json

from django.core.management.base import BaseCommand
from django.utils import timezone

from core import bale as bale_client
from core import bale_reminders as engine
from core import models as m


class Command(BaseCommand):
    help = "وضعیت یادآوری‌های بله: آخرین اجراها، شمارش امروز و نوبت‌های بعدی."

    def handle(self, *args, **options):
        day = timezone.localdate()
        today = {}
        for slot in engine.SLOTS:
            rows = m.BaleReminder.objects.filter(slot=slot, day=day)
            today[slot] = {
                "eligible_now": len(engine.targets(slot, day)),
                "sent": rows.filter(status="sent").count(),
                "failed": rows.filter(status="failed").count(),
                "blocked": rows.filter(status="blocked").count(),
                "pending": rows.filter(status__in=["pending", "sending"]).count(),
            }
        runs = [{
            "id": run.pk, "slot": run.slot, "day": run.day.isoformat(),
            "started": run.started.isoformat(), "finished": run.finished.isoformat() if run.finished else None,
            "dry_run": run.dry_run, "eligible": run.eligible, "sent": run.sent,
            "failed": run.failed, "skipped": run.skipped, "blocked": run.blocked, "note": run.note,
        } for run in m.BaleReminderRun.objects.all()[:20]]
        next_runs = [{"slot": slot, "at": at.isoformat()} for at, slot in engine.next_runs()[:4]]
        self.stdout.write(json.dumps({
            "enabled": bale_client.configured(),
            "timezone": timezone.get_current_timezone_name(),
            "day": day.isoformat(),
            "today": today,
            "last_runs": runs,
            "next_runs": next_runs,
        }, ensure_ascii=False, default=str))
