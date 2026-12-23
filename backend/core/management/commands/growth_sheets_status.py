"""Diagnose the shared Google Sheets reporting pipeline without writing anything."""

import json
import os

from django.core.management.base import BaseCommand

from core import google_auth
from core import growth_sheets
from core import models as m


class Command(BaseCommand):
    help = "وضعیت گزارش مشترک Google Sheets: اعتبارنامه، مقصد، اعضای پیگیری‌شده و صف."

    def handle(self, *args, **options):
        path = os.getenv(google_auth.FILE_ENV, "").strip()
        report = {
            # "json_env", "file_path", or "none"; never exposes the JSON value.
            "credential_source": google_auth.credential_source(),
            "credentials_path": path or None,
            "auth": None,
            "spreadsheet_id": m.ReportSheetDestination.objects.values_list(
                "spreadsheet_id", flat=True
            ).first(),
            "spreadsheet": None,
            "tracked_members": [],
            "jobs": [],
        }
        token = None
        try:
            token = growth_sheets._credentials()
            report["auth"] = "ok"
        except growth_sheets.SheetSyncError as error:
            report["auth"] = error.code
        if token and report["spreadsheet_id"]:
            try:
                sheets = growth_sheets._sheet_metadata(token, report["spreadsheet_id"])
                report["spreadsheet"] = {
                    "tabs": [item["properties"]["title"] for item in sheets],
                }
            except growth_sheets.SheetSyncError as error:
                report["spreadsheet"] = {"error": error.code}
        configs = m.StudentTrackingConfig.objects.filter(
            active=True, student__is_active=True, student__is_coach=False, student__is_admin=False,
        ).select_related("student")
        report["tracked_members"] = [
            {"code": config.student_id, "name": config.student.name} for config in configs[:50]
        ]
        report["jobs"] = [{
            "member": job.student_id, "day": job.day.isoformat(), "status": job.status,
            "attempts": job.attempts, "error": job.last_error or None,
        } for job in m.GrowthSheetSync.objects.order_by("-day")[:50]]
        self.stdout.write(json.dumps(report, ensure_ascii=False, default=str))
