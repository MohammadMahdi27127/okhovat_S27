"""Read-only preflight of legacy User.bale_id values.

Run this before deploying the uniqueness constraint on bale_id. It never
writes anything; it reports duplicate and malformed chat ids and exits
non-zero when duplicates would break the constraint.
"""

import json

from django.core.management.base import BaseCommand, CommandError

from core import models as m
from core.bale_reminders import valid_chat_id


class Command(BaseCommand):
    help = "بررسی فقط‌خواندنی شناسه‌های بله قبل از اعمال قید یکتایی."

    def handle(self, *args, **options):
        rows = list(m.User.objects.exclude(bale_id="").values_list("code", "bale_id").iterator())
        invalid = [{"code": code, "bale_id": value}
                   for code, value in rows if not valid_chat_id(value)]
        by_value = {}
        for code, value in rows:
            by_value.setdefault(str(value).strip(), []).append(code)
        duplicates = [{"bale_id": value, "codes": codes}
                      for value, codes in sorted(by_value.items()) if len(codes) > 1]
        report = {
            "linked_users": len(rows),
            "invalid_count": len(invalid),
            "invalid": invalid[:50],
            "duplicate_count": len(duplicates),
            "duplicates": duplicates[:50],
        }
        self.stdout.write(json.dumps(report, ensure_ascii=False))
        if duplicates:
            raise CommandError(
                f"{len(duplicates)} duplicate bale_id value(s) found; "
                "resolve them before applying the uniqueness constraint."
            )
