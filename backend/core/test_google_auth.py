"""Credential loading and integration tests for the shared Google auth loader."""
import json
import os
from datetime import date
from io import StringIO
from unittest.mock import MagicMock, patch

from django.core.management import call_command
from django.test import TestCase

from . import attendance, google_auth, growth_sheets
from .models import (
    GrowthSheetSync, ReportSheetDestination, StudentTrackingConfig, User,
)

PASSWORD = "Test-only$Password83"
SHEET_ID = "Abcdefghijklmnopqrstuvwxyz_123456"
SECRET = "SECRET-PRIVATE-KEY-MATERIAL"
VALID_INFO = {
    "type": "service_account",
    "project_id": "okhovat-test",
    "private_key_id": "key-id",
    "private_key": f"-----BEGIN PRIVATE KEY-----\n{SECRET}\n-----END PRIVATE KEY-----\n",
    "client_email": "service@okhovat-test.iam.gserviceaccount.com",
    "client_id": "1234567890",
    "token_uri": "https://oauth2.googleapis.com/token",
}


class GoogleAuthEnvTestCase(TestCase):
    """Start every test with neither Google credential variable set."""

    def setUp(self):
        super().setUp()
        environment = patch.dict(os.environ, {}, clear=False)
        environment.start()
        self.addCleanup(environment.stop)
        os.environ.pop(google_auth.JSON_ENV, None)
        os.environ.pop(google_auth.FILE_ENV, None)


class GoogleCredentialLoading(GoogleAuthEnvTestCase):
    def test_json_credentials_use_service_account_info(self):
        os.environ[google_auth.JSON_ENV] = json.dumps(VALID_INFO)
        with patch(
            "google.oauth2.service_account.Credentials.from_service_account_info"
        ) as build:
            result = google_auth.load_service_account(["scope-a"])
        build.assert_called_once()
        passed_info, = build.call_args.args
        self.assertEqual(passed_info["client_email"], VALID_INFO["client_email"])
        self.assertEqual(build.call_args.kwargs["scopes"], ["scope-a"])
        self.assertIs(result, build.return_value)

    def test_file_path_credentials_use_service_account_file(self):
        os.environ[google_auth.FILE_ENV] = "/tmp/key.json"
        with patch(
            "google.oauth2.service_account.Credentials.from_service_account_file"
        ) as build:
            google_auth.load_service_account(["scope-b"])
        build.assert_called_once_with("/tmp/key.json", scopes=["scope-b"])

    def test_json_takes_priority_when_both_variables_are_set(self):
        os.environ[google_auth.JSON_ENV] = json.dumps(VALID_INFO)
        os.environ[google_auth.FILE_ENV] = "/tmp/key.json"
        with patch(
            "google.oauth2.service_account.Credentials.from_service_account_info"
        ) as info_build, patch(
            "google.oauth2.service_account.Credentials.from_service_account_file"
        ) as file_build:
            google_auth.load_service_account(["scope"])
        info_build.assert_called_once()
        file_build.assert_not_called()

    def test_invalid_json_does_not_fall_back_to_the_file_path(self):
        os.environ[google_auth.JSON_ENV] = "{not valid json"
        os.environ[google_auth.FILE_ENV] = "/tmp/key.json"
        with patch(
            "google.oauth2.service_account.Credentials.from_service_account_file"
        ) as file_build:
            with self.assertRaises(google_auth.GoogleCredentialsError) as raised:
                google_auth.load_service_account(["scope"])
        self.assertEqual(raised.exception.code, "google_credentials_invalid")
        self.assertNotIn("not valid json", str(raised.exception))
        file_build.assert_not_called()

    def test_json_that_is_not_an_object_is_rejected(self):
        for payload in ('["a", "b"]', '"just a string"', "42"):
            with self.subTest(payload=payload):
                os.environ[google_auth.JSON_ENV] = payload
                with self.assertRaises(google_auth.GoogleCredentialsError) as raised:
                    google_auth.load_service_account(["scope"])
                self.assertEqual(raised.exception.code, "google_credentials_invalid")

    def test_missing_required_fields_are_rejected(self):
        for field in ("type", "project_id", "private_key", "client_email", "token_uri"):
            with self.subTest(field=field):
                incomplete = {key: value for key, value in VALID_INFO.items() if key != field}
                os.environ[google_auth.JSON_ENV] = json.dumps(incomplete)
                with self.assertRaises(google_auth.GoogleCredentialsError) as raised:
                    google_auth.load_service_account(["scope"])
                self.assertEqual(raised.exception.code, "google_credentials_invalid")

    def test_non_service_account_type_is_rejected(self):
        os.environ[google_auth.JSON_ENV] = json.dumps(dict(VALID_INFO, type="authorized_user"))
        with self.assertRaises(google_auth.GoogleCredentialsError) as raised:
            google_auth.load_service_account(["scope"])
        self.assertEqual(raised.exception.code, "google_credentials_invalid")

    def test_missing_both_variables_is_a_clear_error(self):
        self.assertEqual(google_auth.credential_source(), "none")
        with self.assertRaises(google_auth.GoogleCredentialsError) as raised:
            google_auth.load_service_account(["scope"])
        self.assertEqual(raised.exception.code, "google_credentials_missing")

    def test_secret_material_never_appears_in_errors(self):
        os.environ[google_auth.JSON_ENV] = json.dumps({
            "type": "service_account",
            "private_key": VALID_INFO["private_key"],
        })
        with self.assertRaises(google_auth.GoogleCredentialsError) as raised:
            google_auth.load_service_account(["scope"])
        self.assertEqual(raised.exception.code, "google_credentials_invalid")
        self.assertNotIn(SECRET, str(raised.exception))

    def test_build_failure_reports_only_the_exception_class(self):
        os.environ[google_auth.JSON_ENV] = json.dumps(VALID_INFO)
        with patch(
            "google.oauth2.service_account.Credentials.from_service_account_info",
            side_effect=RuntimeError(f"boom {SECRET}"),
        ):
            with self.assertRaises(google_auth.GoogleCredentialsError) as raised:
                google_auth.load_service_account(["scope"])
        self.assertEqual(raised.exception.code, "google_auth_runtimeerror")
        self.assertNotIn(SECRET, str(raised.exception))


class GoogleCredentialIntegrations(GoogleAuthEnvTestCase):
    def setUp(self):
        super().setUp()
        self.student = User.objects.create_user("27127", PASSWORD, name="عضو الف")

    def status(self):
        output = StringIO()
        call_command("growth_sheets_status", stdout=output)
        return json.loads(output.getvalue())

    def test_growth_sheets_uses_the_shared_loader_with_write_scope(self):
        credentials = MagicMock()
        credentials.token = "token-from-loader"
        with patch.object(
            google_auth, "load_service_account", return_value=credentials
        ) as load:
            token = growth_sheets._credentials()
        load.assert_called_once_with([growth_sheets.SHEETS_SCOPE])
        credentials.refresh.assert_called_once()
        self.assertEqual(token, "token-from-loader")

    def test_growth_sheets_surfaces_a_missing_credentials_error(self):
        with self.assertRaises(growth_sheets.SheetSyncError) as raised:
            growth_sheets._credentials()
        self.assertEqual(raised.exception.code, "google_credentials_missing")

    def test_attendance_uses_the_shared_loader_with_read_only_scope(self):
        os.environ[google_auth.FILE_ENV] = "/tmp/key.json"
        response = MagicMock()
        response.read.return_value = json.dumps(
            {"valueRanges": [{"valueRange": {"values": [["27127", "89%"]]}}]}
        ).encode()
        response.__enter__.return_value = response
        credentials = MagicMock()
        credentials.token = "read-only-token"
        with patch.object(
            google_auth, "load_service_account", return_value=credentials
        ) as load, patch("core.attendance.urlopen", return_value=response):
            rows = attendance.read_rows()
        load.assert_called_once_with([attendance.SHEETS_READONLY_SCOPE])
        self.assertEqual(rows, [["27127", "89%"]])

    def test_attendance_falls_back_to_csv_without_credentials(self):
        response = MagicMock()
        response.read.return_value = b"code,name\n27127,ok\n"
        response.__enter__.return_value = response
        with patch("core.attendance.urlopen", return_value=response), patch.object(
            google_auth, "load_service_account"
        ) as load:
            rows = list(attendance.read_rows())
        load.assert_not_called()
        self.assertEqual(rows, [["code", "name"], ["27127", "ok"]])

    def test_missing_credentials_keep_a_queued_job_retryable(self):
        StudentTrackingConfig.objects.create(
            student=self.student, parameters=["study"], active=True
        )
        ReportSheetDestination.objects.create(spreadsheet_id=SHEET_ID)
        job = GrowthSheetSync.objects.create(
            student=self.student, day=date(2026, 1, 7), spreadsheet_id=SHEET_ID,
            payload={"study": 1},
        )
        with self.assertLogs("okhovat.growth_sheets", level="WARNING"):
            self.assertTrue(growth_sheets.process_next())
        job.refresh_from_db()
        self.assertEqual(job.status, "retry")
        self.assertEqual(job.last_error, "google_credentials_missing")
        self.assertEqual(job.attempts, 1)

    def test_status_distinguishes_json_source_without_exposing_content(self):
        os.environ[google_auth.JSON_ENV] = json.dumps(VALID_INFO)
        with patch.object(growth_sheets, "_credentials", return_value="token"):
            report = self.status()
        self.assertEqual(report["credential_source"], "json_env")
        self.assertNotIn(SECRET, json.dumps(report))

    def test_status_distinguishes_file_path_source(self):
        os.environ[google_auth.FILE_ENV] = "/tmp/key.json"
        with patch.object(growth_sheets, "_credentials", return_value="token"):
            report = self.status()
        self.assertEqual(report["credential_source"], "file_path")
        self.assertEqual(report["credentials_path"], "/tmp/key.json")

    def test_status_reports_invalid_json_safely(self):
        os.environ[google_auth.JSON_ENV] = '{"type": "service_account", broken'
        report = self.status()
        self.assertEqual(report["credential_source"], "json_env")
        self.assertEqual(report["auth"], "google_credentials_invalid")
        self.assertNotIn("broken", json.dumps(report))
