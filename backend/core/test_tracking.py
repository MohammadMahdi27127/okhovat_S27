"""Privacy, persistence, and Google Sheets outbox tests for student tracking."""
from datetime import date
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from . import growth_sheets
from .models import (
    CoachSheetDestination, CoachStudentAssignment, Growth, GrowthSheetSync,
    StudentTrackingConfig, User,
)

PASSWORD = "Test-only$Password83"


class TrackingFlows(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = User.objects.create_user("90002", PASSWORD, name="مدیر", is_admin=True)
        self.coach = User.objects.create_user("90010", PASSWORD, name="مربی الف", is_coach=True)
        self.other_coach = User.objects.create_user("90011", PASSWORD, name="مربی ب", is_coach=True)
        self.student = User.objects.create_user("27127", PASSWORD, name="عضو الف", ring="الف")
        self.other_student = User.objects.create_user("27128", PASSWORD, name="عضو ب", ring="ب")
        self.assignment = CoachStudentAssignment.objects.create(
            coach=self.coach, student=self.student, assigned_by=self.admin
        )
        self.client = APIClient(enforce_csrf_checks=True)

    def signin(self, user):
        token = self.client.get("/api/session/").json()["csrf"]
        response = self.client.post(
            "/api/login/", {"code": user.code, "password": PASSWORD},
            format="json", HTTP_X_CSRFTOKEN=token,
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.client.credentials(HTTP_X_CSRFTOKEN=response.json()["csrf"])

    def test_coach_search_is_limited_to_explicit_assignments(self):
        CoachStudentAssignment.objects.create(
            coach=self.other_coach, student=self.other_student, assigned_by=self.admin
        )
        self.signin(self.coach)
        response = self.client.get("/api/coach/tracking/students/?search=عضو")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual([item["code"] for item in response.json()["students"]], [self.student.code])
        by_code = self.client.get("/api/coach/tracking/students/?search=27128")
        self.assertEqual(by_code.json()["students"], [])

    def test_unassigned_students_and_other_coaches_are_denied(self):
        self.signin(self.coach)
        self.assertEqual(
            self.client.get(f"/api/coach/tracking/students/{self.other_student.code}/").status_code,
            404,
        )
        self.signin(self.other_coach)
        self.assertEqual(
            self.client.get(f"/api/coach/tracking/students/{self.student.code}/").status_code,
            404,
        )

    def test_config_is_independent_per_student(self):
        second = User.objects.create_user("27129", PASSWORD, name="عضو ج", ring="الف")
        CoachStudentAssignment.objects.create(coach=self.coach, student=second, assigned_by=self.admin)
        self.signin(self.coach)
        first_response = self.client.put(
            f"/api/coach/tracking/students/{self.student.code}/",
            {"parameters": ["study", "sport", "responsibility"], "active": True}, format="json",
        )
        second_response = self.client.put(
            f"/api/coach/tracking/students/{second.code}/",
            {"parameters": ["skill", "reading"], "active": True}, format="json",
        )
        self.assertEqual(first_response.status_code, 200, first_response.content)
        self.assertEqual(second_response.status_code, 200, second_response.content)
        configs = {
            row.assignment.student_id: set(row.parameters)
            for row in StudentTrackingConfig.objects.select_related("assignment")
        }
        self.assertEqual(configs[self.student.code], {"study", "sport", "responsibility"})
        self.assertEqual(configs[second.code], {"skill", "reading"})

    def test_config_rejects_unknown_or_duplicate_fields_and_empty_active_set(self):
        self.signin(self.coach)
        url = f"/api/coach/tracking/students/{self.student.code}/"
        for body in (
            {"parameters": ["custom_metric"], "active": True},
            {"parameters": ["study", "study"], "active": True},
            {"parameters": [], "active": True},
        ):
            self.assertEqual(self.client.put(url, body, format="json").status_code, 400)

    def test_student_cannot_edit_config_and_sees_only_own_active_parameters(self):
        StudentTrackingConfig.objects.create(
            assignment=self.assignment, parameters=["study", "skill"], active=True
        )
        other_config = CoachStudentAssignment.objects.create(
            coach=self.other_coach, student=self.other_student, assigned_by=self.admin
        )
        StudentTrackingConfig.objects.create(
            assignment=other_config, parameters=["sport"], active=True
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

    def test_disabled_assignment_and_config_hide_student_fields(self):
        StudentTrackingConfig.objects.create(
            assignment=self.assignment, parameters=["reading"], active=True
        )
        self.assignment.active = False
        self.assignment.save(update_fields=["active", "updated"])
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
            assignment=self.assignment, parameters=["study", "skill"], active=True
        )
        CoachSheetDestination.objects.create(
            coach=self.coach, spreadsheet_id="Abcdefghijklmnopqrstuvwxyz_123456"
        )
        self.signin(self.student)
        response = self.client.put("/api/growth/", self.growth_payload(), format="json")
        self.assertEqual(response.status_code, 200, response.content)
        record = Growth.objects.get(actor=self.student)
        job = GrowthSheetSync.objects.get(student=self.student, coach=self.coach)
        self.assertEqual(record.study, 2.25)
        self.assertEqual(job.status, "pending")
        self.assertEqual(job.parameters, ["skill", "study"])
        self.assertEqual(job.spreadsheet_id, "Abcdefghijklmnopqrstuvwxyz_123456")
        self.assertEqual(job.payload["study"], 2.25)
        self.assertEqual(job.payload["skillTitle"], "خطاطی")
        self.assertEqual(job.payload["proofName"], "evidence.jpg")
        self.assertNotIn("sport", job.payload)
        self.assertNotIn("proof", job.payload)

    def test_sheets_failure_does_not_roll_back_growth_and_is_retryable(self):
        StudentTrackingConfig.objects.create(
            assignment=self.assignment, parameters=["study"], active=True
        )
        CoachSheetDestination.objects.create(
            coach=self.coach, spreadsheet_id="Abcdefghijklmnopqrstuvwxyz_123456"
        )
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

    def test_revoked_assignment_stops_queued_export_before_google_auth(self):
        job = GrowthSheetSync.objects.create(
            coach=self.coach, student=self.student, day=date(2026, 1, 3),
            spreadsheet_id="old-private-sheet", payload={"study": 2},
        )
        self.assignment.active = False
        self.assignment.save(update_fields=["active", "updated"])
        with patch("core.growth_sheets._credentials") as credentials:
            self.assertTrue(growth_sheets.process_next())
        credentials.assert_not_called()
        job.refresh_from_db()
        self.assertEqual(job.status, "failed")
        self.assertEqual(job.last_error, "tracking_access_revoked")

    def test_queued_export_moves_to_the_coachs_current_sheet(self):
        job = GrowthSheetSync.objects.create(
            coach=self.coach, student=self.student, day=date(2026, 1, 4),
            spreadsheet_id="old-private-sheet", payload={"study": 2},
        )
        CoachSheetDestination.objects.create(
            coach=self.coach, spreadsheet_id="new-private-sheet"
        )
        with patch("core.growth_sheets._credentials") as credentials:
            self.assertTrue(growth_sheets.process_next())
        credentials.assert_not_called()
        job.refresh_from_db()
        self.assertEqual(job.status, "pending")
        self.assertEqual(job.spreadsheet_id, "new-private-sheet")
        self.assertEqual(job.attempts, 0)

    def test_growth_updates_same_daily_outbox_row(self):
        StudentTrackingConfig.objects.create(
            assignment=self.assignment, parameters=["study"], active=True
        )
        self.signin(self.student)
        first = self.growth_payload()
        self.assertEqual(self.client.put("/api/growth/", first, format="json").status_code, 200)
        second = dict(first, study=3.75)
        self.assertEqual(self.client.put("/api/growth/", second, format="json").status_code, 200)
        self.assertEqual(GrowthSheetSync.objects.filter(student=self.student).count(), 1)
        self.assertEqual(GrowthSheetSync.objects.get(student=self.student).payload["study"], 3.75)
        self.assertEqual(Growth.objects.filter(actor=self.student).count(), 1)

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
                "token", "spreadsheet", "پیگیری - روزانه", row, "90010:27127:2026-12-23"
            )
        args, kwargs = request.call_args
        self.assertEqual(args[0], "POST")
        self.assertIn(":append", args[1])
        self.assertEqual(kwargs["body"], {"values": [row]})
        self.assertEqual(kwargs["params"]["valueInputOption"], "RAW")

    def test_admin_assignments_and_private_spreadsheets(self):
        self.signin(self.admin)
        assignment = self.client.post("/api/admin/coach-students/", {
            "coach": self.coach.code, "student": self.other_student.code,
        }, format="json")
        self.assertEqual(assignment.status_code, 201, assignment.content)
        duplicate_owner = self.client.post("/api/admin/coach-students/", {
            "coach": self.other_coach.code, "student": self.student.code,
        }, format="json")
        self.assertEqual(duplicate_owner.status_code, 200)
        self.assertEqual(
            CoachStudentAssignment.objects.get(student=self.student).coach_id,
            self.other_coach.code,
        )
        sheet_id = "Abcdefghijklmnopqrstuvwxyz_123456"
        configured = self.client.post("/api/admin/coach-sheets/", {
            "coach": self.coach.code, "spreadsheet_id": sheet_id,
        }, format="json")
        self.assertEqual(configured.status_code, 201, configured.content)
        duplicate_sheet = self.client.post("/api/admin/coach-sheets/", {
            "coach": self.other_coach.code, "spreadsheet_id": sheet_id,
        }, format="json")
        self.assertEqual(duplicate_sheet.status_code, 400)

    def test_student_and_coach_only_see_their_own_sheet_url(self):
        CoachSheetDestination.objects.create(
            coach=self.coach, spreadsheet_id="Abcdefghijklmnopqrstuvwxyz_123456"
        )
        self.signin(self.coach)
        response = self.client.get("/api/coach/tracking/students/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["google_sheet_url"],
            "https://docs.google.com/spreadsheets/d/Abcdefghijklmnopqrstuvwxyz_123456/edit",
        )
        self.signin(self.student)
        self.assertEqual(self.client.get("/api/growth/tracking/").json(), {"parameters": []})

    def test_manual_retry_only_affects_assigned_student_failed_jobs(self):
        job = GrowthSheetSync.objects.create(
            coach=self.coach, student=self.student, day=date(2026, 1, 2),
            status="failed", attempts=8, last_error="temporary",
        )
        self.signin(self.coach)
        response = self.client.post(
            f"/api/coach/tracking/students/{self.student.code}/retry/", {}, format="json"
        )
        self.assertEqual(response.status_code, 200, response.content)
        job.refresh_from_db()
        self.assertEqual(job.status, "pending")
        self.assertEqual(job.attempts, 0)
        self.assertEqual(job.last_error, "")
        self.assertEqual(
            self.client.post(
                f"/api/coach/tracking/students/{self.other_student.code}/retry/", {}, format="json"
            ).status_code,
            404,
        )

    def test_unauthorized_users_cannot_manage_assignments_or_sheet_destinations(self):
        self.signin(self.coach)
        self.assertEqual(self.client.get("/api/admin/coach-students/").status_code, 403)
        self.assertEqual(self.client.post("/api/admin/coach-sheets/", {}, format="json").status_code, 403)
        self.signin(self.student)
        self.assertEqual(self.client.get("/api/coach/tracking/students/").status_code, 403)
