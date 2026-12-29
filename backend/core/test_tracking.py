"""Privacy, persistence, and Google Sheets outbox tests for member tracking."""
import json
import os
from datetime import date
from io import StringIO
from unittest.mock import patch

from django.core.cache import cache
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from . import growth_sheets
from .models import (
    Growth, GrowthSheetSync, ReportSheetDestination, StudentTrackingConfig, User,
)

PASSWORD = "Test-only$Password83"
SHEET_ID = "Abcdefghijklmnopqrstuvwxyz_123456"


class FakeResponse:
    """Stand-in for ``requests.Response`` so no test ever reaches Google."""

    def __init__(self, payload=None, status_code=200):
        self.status_code = status_code
        self.ok = status_code < 400
        self.payload = {} if payload is None else payload
        self.content = json.dumps(self.payload).encode()

    def json(self):
        return self.payload


class TrackingFlows(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = User.objects.create_user("90002", PASSWORD, name="مدیر", is_admin=True)
        self.coach = User.objects.create_user("90010", PASSWORD, name="مربی الف", is_coach=True)
        self.other_coach = User.objects.create_user("90011", PASSWORD, name="مربی ب", is_coach=True)
        self.student = User.objects.create_user("27127", PASSWORD, name="عضو الف", ring="الف")
        self.other_student = User.objects.create_user("27128", PASSWORD, name="عضو ب", ring="ب")
        self.client = APIClient(enforce_csrf_checks=True)

    def signin(self, user):
        token = self.client.get("/api/session/").json()["csrf"]
        response = self.client.post(
            "/api/login/", {"code": user.code, "password": PASSWORD},
            format="json", HTTP_X_CSRFTOKEN=token,
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.client.credentials(HTTP_X_CSRFTOKEN=response.json()["csrf"])

    def tracked_codes(self, query=""):
        response = self.client.get("/api/coach/tracking/students/?search=" + query)
        self.assertEqual(response.status_code, 200, response.content)
        return [item["code"] for item in response.json()["students"]]

    def test_every_coach_reaches_every_active_member_without_assignment(self):
        self.signin(self.coach)
        self.assertEqual(
            sorted(self.tracked_codes("عضو")), [self.student.code, self.other_student.code]
        )
        self.assertEqual(self.tracked_codes("27128"), [self.other_student.code])
        self.signin(self.other_coach)
        self.assertEqual(
            sorted(self.tracked_codes("عضو")), [self.student.code, self.other_student.code]
        )

    def test_coach_and_admin_accounts_are_not_trackable_members(self):
        self.signin(self.coach)
        self.assertNotIn(self.other_coach.code, self.tracked_codes("مربی"))
        self.assertNotIn(self.admin.code, self.tracked_codes("مدیر"))
        self.assertEqual(
            self.client.get(f"/api/coach/tracking/students/{self.other_coach.code}/").status_code,
            404,
        )

    def test_inactive_member_disappears_from_the_tracking_list(self):
        self.other_student.is_active = False
        self.other_student.save(update_fields=["is_active"])
        self.signin(self.coach)
        self.assertEqual(self.tracked_codes("عضو"), [self.student.code])
        self.assertEqual(
            self.client.get(
                f"/api/coach/tracking/students/{self.other_student.code}/"
            ).status_code,
            404,
        )

    def test_students_and_anonymous_users_cannot_reach_coach_tracking(self):
        self.signin(self.student)
        self.assertEqual(self.client.get("/api/coach/tracking/students/").status_code, 403)
        self.assertEqual(
            self.client.get(f"/api/coach/tracking/students/{self.student.code}/").status_code, 403,
        )
        self.client.credentials()
        self.assertEqual(self.client.get("/api/coach/tracking/students/").status_code, 403)

    def test_config_is_independent_per_student(self):
        self.signin(self.coach)
        first_response = self.client.put(
            f"/api/coach/tracking/students/{self.student.code}/",
            {"parameters": ["study", "sport", "responsibility"], "active": True}, format="json",
        )
        second_response = self.client.put(
            f"/api/coach/tracking/students/{self.other_student.code}/",
            {"parameters": ["skill", "reading"], "active": True}, format="json",
        )
        self.assertEqual(first_response.status_code, 200, first_response.content)
        self.assertEqual(second_response.status_code, 200, second_response.content)
        configs = {row.student_id: set(row.parameters) for row in StudentTrackingConfig.objects.all()}
        self.assertEqual(configs[self.student.code], {"study", "sport", "responsibility"})
        self.assertEqual(configs[self.other_student.code], {"skill", "reading"})

    def test_a_second_coach_updates_the_same_config_instead_of_duplicating_it(self):
        self.signin(self.coach)
        self.client.put(
            f"/api/coach/tracking/students/{self.student.code}/",
            {"parameters": ["study"], "active": True}, format="json",
        )
        self.signin(self.other_coach)
        response = self.client.put(
            f"/api/coach/tracking/students/{self.student.code}/",
            {"parameters": ["reading"], "active": True}, format="json",
        )
        self.assertEqual(response.status_code, 200, response.content)
        config = StudentTrackingConfig.objects.get(student=self.student)
        self.assertEqual(config.parameters, ["reading"])
        self.assertEqual(config.updated_by_id, self.other_coach.code)
        with self.assertRaises(IntegrityError), transaction.atomic():
            StudentTrackingConfig.objects.create(student=self.student, parameters=["sport"])

    def test_config_rejects_unknown_or_duplicate_fields_and_empty_active_set(self):
        self.signin(self.coach)
        url = f"/api/coach/tracking/students/{self.student.code}/"
        for body in (
            {"parameters": ["custom_metric"], "active": True},
            {"parameters": ["study", "study"], "active": True},
            {"parameters": [], "active": True},
        ):
            self.assertEqual(self.client.put(url, body, format="json").status_code, 400)
        self.assertEqual(StudentTrackingConfig.objects.count(), 0)

    def test_student_cannot_edit_config_and_sees_only_own_active_parameters(self):
        StudentTrackingConfig.objects.create(
            student=self.student, parameters=["study", "skill"], active=True
        )
        StudentTrackingConfig.objects.create(
            student=self.other_student, parameters=["sport"], active=True
        )
        self.signin(self.student)
        self.assertEqual(
            self.client.get("/api/growth/tracking/").json()["parameters"], ["study", "skill"]
        )
        self.assertEqual(
            self.client.put(
                f"/api/coach/tracking/students/{self.student.code}/",
                {"parameters": ["reading"], "active": True}, format="json",
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(f"/api/coach/tracking/students/{self.other_student.code}/").status_code,
            403,
        )

    def test_disabled_config_hides_the_member_fields(self):
        StudentTrackingConfig.objects.create(
            student=self.student, parameters=["reading"], active=False
        )
        self.signin(self.student)
        self.assertEqual(self.client.get("/api/growth/tracking/").json()["parameters"], [])

    def growth_payload(self, day=None):
        return {
            "day": (day or timezone.localdate()).isoformat(),
            "dateJalali": "۱۴۰۵/۱۰/۲",
            "sport": 1.5, "study": 2.25, "reading": 18,
            "skillTitle": "خطاطی", "learned": "تمرین خوش‌نویسی",
            "practice": "یک صفحه", "responsibility": "مرتب‌کردن کتابخانه",
            "leisure": "بازی", "proof": "", "proofName": "evidence.jpg",
        }

    def test_growth_is_saved_and_queued_in_one_database_transaction(self):
        StudentTrackingConfig.objects.create(
            student=self.student, parameters=["study", "skill"],
            active=True, updated_by=self.coach,
        )
        ReportSheetDestination.objects.create(spreadsheet_id=SHEET_ID)
        self.signin(self.student)
        response = self.client.put("/api/growth/", self.growth_payload(), format="json")
        self.assertEqual(response.status_code, 200, response.content)
        record = Growth.objects.get(actor=self.student)
        job = GrowthSheetSync.objects.get(student=self.student)
        self.assertEqual(record.study, 2.25)
        self.assertEqual(job.status, "pending")
        self.assertEqual(job.parameters, ["skill", "study"])
        self.assertEqual(job.spreadsheet_id, SHEET_ID)
        self.assertEqual(job.coach_id, self.coach.code)
        self.assertEqual(job.payload["study"], 2.25)
        self.assertEqual(job.payload["skillTitle"], "خطاطی")
        self.assertEqual(job.payload["proofName"], "evidence.jpg")
        self.assertNotIn("sport", job.payload)
        self.assertNotIn("proof", job.payload)

    def test_member_without_a_config_submits_growth_without_any_sheet_job(self):
        ReportSheetDestination.objects.create(spreadsheet_id=SHEET_ID)
        self.signin(self.student)
        self.assertEqual(
            self.client.put("/api/growth/", self.growth_payload(), format="json").status_code, 200
        )
        self.assertTrue(Growth.objects.filter(actor=self.student).exists())
        self.assertFalse(GrowthSheetSync.objects.exists())

    def test_sheets_failure_does_not_roll_back_growth_and_is_retryable(self):
        StudentTrackingConfig.objects.create(
            student=self.student, parameters=["study"], active=True, updated_by=self.coach
        )
        ReportSheetDestination.objects.create(spreadsheet_id=SHEET_ID)
        self.signin(self.student)
        response = self.client.put("/api/growth/", self.growth_payload(), format="json")
        self.assertEqual(response.status_code, 200)
        with patch("core.growth_sheets._credentials",
                   side_effect=growth_sheets.SheetSyncError("google_credentials_missing")):
            self.assertTrue(growth_sheets.process_next())
        self.assertTrue(Growth.objects.filter(actor=self.student).exists())
        job = GrowthSheetSync.objects.get(student=self.student)
        self.assertEqual(job.status, "retry")
        self.assertEqual(job.last_error, "google_credentials_missing")
        self.assertEqual(job.attempts, 1)

    def test_disabled_tracking_stops_a_queued_export_before_google_auth(self):
        job = GrowthSheetSync.objects.create(
            coach=self.coach, student=self.student, day=date(2026, 1, 3),
            spreadsheet_id=SHEET_ID, payload={"study": 2},
        )
        StudentTrackingConfig.objects.create(
            student=self.student, parameters=["study"], active=False
        )
        with patch("core.growth_sheets._credentials") as credentials:
            self.assertTrue(growth_sheets.process_next())
        credentials.assert_not_called()
        job.refresh_from_db()
        self.assertEqual(job.status, "failed")
        self.assertEqual(job.last_error, "tracking_disabled")

    def test_queued_export_moves_to_the_shared_sheet_when_it_changes(self):
        StudentTrackingConfig.objects.create(
            student=self.student, parameters=["study"], active=True
        )
        job = GrowthSheetSync.objects.create(
            coach=self.coach, student=self.student, day=date(2026, 1, 4),
            spreadsheet_id="old-shared-sheet", payload={"study": 2},
        )
        ReportSheetDestination.objects.create(spreadsheet_id="new-shared-sheet")
        with patch("core.growth_sheets._credentials") as credentials:
            self.assertTrue(growth_sheets.process_next())
        credentials.assert_not_called()
        job.refresh_from_db()
        self.assertEqual(job.status, "pending")
        self.assertEqual(job.spreadsheet_id, "new-shared-sheet")
        self.assertEqual(job.attempts, 0)

    def test_missing_shared_sheet_is_recorded_without_losing_the_job(self):
        StudentTrackingConfig.objects.create(
            student=self.student, parameters=["study"], active=True
        )
        job = GrowthSheetSync.objects.create(
            coach=self.coach, student=self.student, day=date(2026, 1, 6), payload={"study": 2},
        )
        with patch("core.growth_sheets._credentials") as credentials:
            self.assertTrue(growth_sheets.process_next())
        credentials.assert_not_called()
        job.refresh_from_db()
        self.assertEqual(job.last_error, "spreadsheet_not_configured")

    def test_growth_updates_same_daily_outbox_row(self):
        StudentTrackingConfig.objects.create(
            student=self.student, parameters=["study"], active=True, updated_by=self.coach
        )
        self.signin(self.student)
        first = self.growth_payload()
        self.assertEqual(self.client.put("/api/growth/", first, format="json").status_code, 200)
        second = dict(first, study=3.75)
        self.assertEqual(self.client.put("/api/growth/", second, format="json").status_code, 200)
        self.assertEqual(GrowthSheetSync.objects.filter(student=self.student).count(), 1)
        self.assertEqual(GrowthSheetSync.objects.get(student=self.student).payload["study"], 3.75)
        self.assertEqual(Growth.objects.filter(actor=self.student).count(), 1)

    def test_shared_sheet_row_is_keyed_per_member_and_day(self):
        StudentTrackingConfig.objects.create(
            student=self.student, parameters=["study"], active=True, updated_by=self.coach
        )
        ReportSheetDestination.objects.create(spreadsheet_id=SHEET_ID)
        GrowthSheetSync.objects.create(
            coach=self.coach, student=self.student, day=date(2026, 1, 5),
            spreadsheet_id=SHEET_ID, payload={"study": 3, "submitted_at": "now"},
        )
        with patch("core.growth_sheets._credentials", return_value="token"), patch(
            "core.growth_sheets._ensure_sheets", return_value=("dashboard", "daily")
        ), patch("core.growth_sheets._get_values", return_value=[]), patch(
            "core.growth_sheets._request"
        ) as request:
            self.assertTrue(growth_sheets.process_next())
        appended = [call for call in request.call_args_list if ":append" in call.args[1]]
        self.assertEqual(len(appended), 1)
        row = appended[0].kwargs["body"]["values"][0]
        self.assertEqual(row[-1], f"{self.student.code}:2026-01-05")
        self.assertEqual(row[2], self.student.code)
        self.assertEqual(GrowthSheetSync.objects.get(student=self.student).status, "synced")

    def test_sync_retry_updates_existing_google_row_instead_of_appending(self):
        with patch("core.growth_sheets._get_values", return_value=[
            ["marker"], ["header"], ["existing:student:2026-12-01"],
        ]), patch("core.growth_sheets._update_values") as update, patch(
            "core.growth_sheets._request"
        ) as request:
            growth_sheets._append_idempotently(
                "token", "spreadsheet", "پیگیری - روزانه", ["row"], "existing:student:2026-12-01"
            )
        update.assert_called_once_with(
            "token", "spreadsheet", "پیگیری - روزانه", "A3:O3", [["row"]]
        )
        request.assert_not_called()

    def test_new_sheet_tabs_are_created_with_markers_and_formatting_atomically(self):
        existing = [{"properties": {"title": "Sheet1", "sheetId": 0}}]
        with patch("core.growth_sheets._sheet_metadata", return_value=existing), patch(
            "core.growth_sheets._get_values", return_value=[]
        ), patch("core.growth_sheets._batch") as batch, patch(
            "core.growth_sheets._update_values"
        ) as separate_write:
            result = growth_sheets._ensure_sheets("token", "spreadsheet")

        self.assertEqual(result, ("پیگیری - داشبورد", "پیگیری - روزانه"))
        requests_body = batch.call_args.args[2]
        self.assertEqual(
            sum("addSheet" in request for request in requests_body), 2
        )
        marker_writes = [
            request["updateCells"] for request in requests_body if "updateCells" in request
        ]
        self.assertEqual(len(marker_writes), 2)
        self.assertTrue(all(
            rows["rows"][0]["values"][0]["userEnteredValue"]["stringValue"]
            == growth_sheets.SHEET_MARKER
            for rows in marker_writes
        ))
        self.assertTrue(any("addBanding" in request for request in requests_body))
        self.assertTrue(any("setBasicFilter" in request for request in requests_body))
        separate_write.assert_not_called()

    def test_unknown_existing_tab_name_is_never_modified(self):
        metadata = [
            {"properties": {"title": "پیگیری - داشبورد", "sheetId": 1}},
            {"properties": {"title": "Sheet1", "sheetId": 0}},
        ]
        with patch("core.growth_sheets._sheet_metadata", return_value=metadata), patch(
            "core.growth_sheets._get_values",
            return_value=[["user content"], ["custom headers"]],
        ), patch("core.growth_sheets._batch") as batch:
            with self.assertRaises(growth_sheets.SheetSyncError) as raised:
                growth_sheets._ensure_sheets("token", "spreadsheet")
        self.assertEqual(raised.exception.code, "sheet_name_conflict")
        batch.assert_not_called()

    def test_missing_daily_key_appends_one_idempotency_keyed_row(self):
        row = ["2026-12-23", "member", "27127"]
        with patch("core.growth_sheets._get_values", return_value=[]), patch(
            "core.growth_sheets._request"
        ) as request:
            growth_sheets._append_idempotently(
                "token", "spreadsheet", "پیگیری - روزانه", row, "27127:2026-12-23"
            )
        args, kwargs = request.call_args
        self.assertEqual(args[0], "POST")
        self.assertIn(":append", args[1])
        self.assertEqual(kwargs["body"], {"values": [row]})
        self.assertEqual(kwargs["params"]["valueInputOption"], "RAW")

    def test_admin_configures_a_single_shared_sheet(self):
        self.signin(self.admin)
        created = self.client.post(
            "/api/admin/report-sheet/", {"spreadsheet_id": SHEET_ID}, format="json"
        )
        self.assertEqual(created.status_code, 201, created.content)
        updated = self.client.post(
            "/api/admin/report-sheet/", {"spreadsheet_id": SHEET_ID}, format="json"
        )
        self.assertEqual(updated.status_code, 200, updated.content)
        self.assertEqual(ReportSheetDestination.objects.count(), 1)
        self.assertEqual(
            self.client.get("/api/admin/report-sheet/").json(),
            {"sheet": {"spreadsheet_id": SHEET_ID}},
        )
        self.assertEqual(
            self.client.post(
                "/api/admin/report-sheet/", {"spreadsheet_id": "too-short"}, format="json"
            ).status_code,
            400,
        )
        self.assertEqual(self.client.delete("/api/admin/report-sheet/").status_code, 200)
        self.assertEqual(ReportSheetDestination.objects.count(), 0)

    def test_shared_sheet_url_is_only_exposed_when_configured(self):
        self.signin(self.coach)
        self.assertIsNone(self.client.get("/api/coach/tracking/students/").json()["google_sheet_url"])
        ReportSheetDestination.objects.create(spreadsheet_id=SHEET_ID)
        response = self.client.get("/api/coach/tracking/students/")
        self.assertEqual(
            response.json()["google_sheet_url"],
            f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/edit",
        )
        self.signin(self.student)
        self.assertEqual(self.client.get("/api/growth/tracking/").json(), {"parameters": [], "indicators": []})

    def test_manual_retry_only_affects_failed_jobs_of_that_member(self):
        job = GrowthSheetSync.objects.create(
            coach=self.coach, student=self.student, day=date(2026, 1, 2),
            status="failed", attempts=8, last_error="temporary",
        )
        other = GrowthSheetSync.objects.create(
            coach=self.coach, student=self.other_student, day=date(2026, 1, 2),
            status="failed", attempts=8, last_error="temporary",
        )
        ReportSheetDestination.objects.create(spreadsheet_id=SHEET_ID)
        self.signin(self.coach)
        response = self.client.post(
            f"/api/coach/tracking/students/{self.student.code}/retry/", {}, format="json"
        )
        self.assertEqual(response.status_code, 200, response.content)
        job.refresh_from_db()
        self.assertEqual(job.status, "pending")
        self.assertEqual(job.attempts, 0)
        self.assertEqual(job.last_error, "")
        self.assertEqual(job.spreadsheet_id, SHEET_ID)
        other.refresh_from_db()
        self.assertEqual(other.status, "failed")

    def test_only_admins_can_configure_the_shared_sheet(self):
        self.signin(self.coach)
        self.assertEqual(self.client.get("/api/admin/report-sheet/").status_code, 403)
        self.assertEqual(
            self.client.post(
                "/api/admin/report-sheet/", {"spreadsheet_id": SHEET_ID}, format="json"
            ).status_code,
            403,
        )
        self.assertEqual(self.client.delete("/api/admin/report-sheet/").status_code, 403)
        self.assertEqual(
            self.client.post(
                f"/api/coach/tracking/students/{self.other_coach.code}/retry/", {}, format="json"
            ).status_code,
            404,
        )


class GrowthSheetsStatusCommand(TestCase):
    def report(self):
        output = StringIO()
        call_command("growth_sheets_status", stdout=output)
        return json.loads(output.getvalue())

    def test_reports_missing_credentials_without_crashing(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GOOGLE_APPLICATION_CREDENTIALS", None)
            os.environ.pop("GOOGLE_SERVICE_ACCOUNT_JSON", None)
            report = self.report()
        self.assertEqual(report["credential_source"], "none")
        self.assertIsNone(report["credentials_path"])
        self.assertEqual(report["auth"], "google_credentials_missing")
        self.assertIsNone(report["spreadsheet_id"])
        self.assertIsNone(report["spreadsheet"])
        self.assertEqual(report["tracked_members"], [])
        self.assertEqual(report["jobs"], [])

    def test_reports_destination_tabs_members_and_job_errors(self):
        student = User.objects.create_user("27127", PASSWORD, name="عضو الف")
        coach = User.objects.create_user("90010", PASSWORD, name="مربی الف", is_coach=True)
        StudentTrackingConfig.objects.create(
            student=student, parameters=["study"], updated_by=coach
        )
        ReportSheetDestination.objects.create(spreadsheet_id=SHEET_ID)
        GrowthSheetSync.objects.create(
            student=student, day=date(2026, 1, 5), status="failed", attempts=8,
            last_error="google_http_403",
        )
        with patch.dict(os.environ, {"GOOGLE_APPLICATION_CREDENTIALS": "/tmp/key.json"}), patch(
            "core.growth_sheets._credentials", return_value="token"
        ), patch("core.growth_sheets._sheet_metadata", return_value=[
            {"properties": {"title": "Sheet1", "sheetId": 0}},
        ]):
            report = self.report()
        self.assertEqual(report["auth"], "ok")
        self.assertEqual(report["credential_source"], "file_path")
        self.assertEqual(report["spreadsheet"], {"tabs": ["Sheet1"]})
        self.assertEqual(report["tracked_members"], [{"code": "27127", "name": "عضو الف"}])
        self.assertEqual(report["jobs"][0]["status"], "failed")
        self.assertEqual(report["jobs"][0]["error"], "google_http_403")


class GoogleSheetsSyncPath(TestCase):
    """Regression coverage for the real Google Sheets write path.

    The production failure (``internal_typeerror``) happened inside ``_batch``
    before any HTTP call, so these tests exercise the real ``_batch``/``_request``
    chain and only stub the network boundary (``requests.request``) and the
    credential refresh.
    """

    def setUp(self):
        cache.clear()
        self.student = User.objects.create_user("27148", PASSWORD, name="عضو پیگیری", ring="الف")
        self.coach = User.objects.create_user("90010", PASSWORD, name="مربی الف", is_coach=True)
        StudentTrackingConfig.objects.create(
            student=self.student, parameters=["study", "sport"], active=True, updated_by=self.coach
        )
        ReportSheetDestination.objects.create(spreadsheet_id=SHEET_ID)

    def queue_job(self, **overrides):
        values = dict(
            coach=self.coach, student=self.student, day=date(2026, 12, 23),
            spreadsheet_id=SHEET_ID,
            payload={"study": 2.5, "sport": 1, "submitted_at": "2026-12-23T09:00:00+00:00"},
        )
        values.update(overrides)
        return GrowthSheetSync.objects.create(**values)

    def run_sync(self, **http):
        with patch("core.growth_sheets._credentials", return_value="token"), patch(
            "requests.request"
        ) as request:
            request.return_value = FakeResponse(**http)
            growth_sheets.process_next()
        return request

    # --- the exact production regression ---------------------------------

    def test_batch_update_forwards_the_access_token(self):
        with patch("core.growth_sheets._request") as request:
            growth_sheets._batch("the-token", "spreadsheet", [{"addSheet": {}}])
        args, kwargs = request.call_args
        self.assertEqual(args[0], "POST")
        self.assertIn(":batchUpdate", args[1])
        # Regression: without the token, _request raises
        # ``TypeError: missing 1 required positional argument: 'token'``.
        self.assertEqual(args[2], "the-token")
        self.assertEqual(kwargs["body"], {"requests": [{"addSheet": {}}]})

    def test_sync_completes_through_the_real_batch_update_path(self):
        self.queue_job()
        request = self.run_sync()
        job = GrowthSheetSync.objects.get(student=self.student)
        self.assertEqual(job.status, "synced", job.last_error)
        self.assertEqual(job.last_error, "")
        batch = [call for call in request.call_args_list if ":batchUpdate" in call.args[1]]
        self.assertEqual(len(batch), 1)
        self.assertEqual(batch[0].kwargs["headers"]["Authorization"], "Bearer token")

    # --- worksheet creation, headers, formatting --------------------------

    def test_new_tabs_carry_marker_headers_and_formatting(self):
        self.queue_job()
        request = self.run_sync()
        body = next(
            call for call in request.call_args_list if ":batchUpdate" in call.args[1]
        ).kwargs["json"]["requests"]
        self.assertEqual(sum("addSheet" in item for item in body), 2)
        rows = [
            [cell["userEnteredValue"]["stringValue"] for cell in row["values"]]
            for item in body if "updateCells" in item
            for row in item["updateCells"]["rows"]
        ]
        self.assertIn(growth_sheets.SHEET_MARKER, [row[0] for row in rows])
        self.assertIn(growth_sheets.DAILY_HEADERS, rows)
        self.assertIn(growth_sheets.DASHBOARD_HEADERS, rows)
        # Persian headers must survive JSON serialisation unchanged.
        self.assertIn("تاریخ", growth_sheets.DAILY_HEADERS)
        self.assertTrue(any("addBanding" in item for item in body))
        self.assertTrue(any("setBasicFilter" in item for item in body))
        self.assertTrue(any(
            item.get("updateSheetProperties", {}).get("properties", {})
            .get("gridProperties", {}).get("frozenRowCount") == 2
            for item in body
        ))

    # --- row append: date serialisation and Persian text -------------------

    def test_daily_row_serialises_the_date_number_and_persian_name(self):
        self.queue_job()
        request = self.run_sync()
        appended = [call for call in request.call_args_list if ":append" in call.args[1]]
        self.assertEqual(len(appended), 1)
        self.assertEqual(appended[0].kwargs["params"], {
            "valueInputOption": "RAW", "insertDataOption": "INSERT_ROWS",
        })
        row = appended[0].kwargs["json"]["values"][0]
        self.assertEqual(row[0], (date(2026, 12, 23) - date(1899, 12, 30)).days)
        self.assertEqual(row[1], "عضو پیگیری")
        self.assertEqual(row[2], "27148")
        self.assertEqual(row[-1], "27148:2026-12-23")

    # --- duplicate prevention --------------------------------------------

    def test_existing_row_is_updated_instead_of_duplicated(self):
        self.queue_job()
        # Column O alone is read for the idempotency key, so each row is one cell.
        existing = [["other"], ["header"], ["27148:2026-12-23"]]
        with patch("core.growth_sheets._credentials", return_value="token"), patch(
            "core.growth_sheets._get_values", return_value=existing
        ), patch("requests.request") as request:
            request.return_value = FakeResponse()
            growth_sheets.process_next()
        self.assertFalse(any(":append" in call.args[1] for call in request.call_args_list))
        updated = [call for call in request.call_args_list if call.args[0] == "PUT"]
        self.assertEqual(len(updated), 1)
        # Row 3 is rewritten in place; the ':' in A3:O3 is URL-encoded in the path.
        self.assertIn("A3%3AO3", updated[0].args[1])
        self.assertEqual(updated[0].kwargs["json"]["values"][0][-1], "27148:2026-12-23")

    # --- retry and safe error handling -----------------------------------

    def test_internal_error_is_coded_safely_and_scheduled_for_retry(self):
        self.queue_job()
        with patch("core.growth_sheets._credentials", return_value="token"), patch(
            "core.growth_sheets._ensure_sheets", side_effect=TypeError("boom-secret-token")
        ):
            self.assertTrue(growth_sheets.process_next())
        job = GrowthSheetSync.objects.get(student=self.student)
        self.assertEqual(job.status, "retry")
        self.assertEqual(job.attempts, 1)
        self.assertEqual(job.last_error, "internal_typeerror")
        self.assertNotIn("secret", job.last_error)
        self.assertGreater(job.next_attempt_at, timezone.now())

    def test_exhausted_attempts_mark_the_job_failed(self):
        self.queue_job(attempts=7)
        with patch("core.growth_sheets._credentials", return_value="token"), patch(
            "core.growth_sheets._ensure_sheets", side_effect=TypeError("boom")
        ):
            self.assertTrue(growth_sheets.process_next())
        job = GrowthSheetSync.objects.get(student=self.student)
        self.assertEqual(job.attempts, 8)
        self.assertEqual(job.status, "failed")
        self.assertEqual(job.last_error, "internal_typeerror")
