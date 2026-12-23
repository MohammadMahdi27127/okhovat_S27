"""Tests for the role-based group reporting system (Phase 2).

Only accounts created inside this module exist; the database is never seeded by
migrations, so every expectation is deterministic.
"""
from datetime import date, timedelta
from io import BytesIO
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from openpyxl import load_workbook
from rest_framework.test import APIClient

from . import reports
from .models import Growth, ReportManager, User

PASSWORD = "Test-only$Password83"
SPORT_GROUP = "27-114"
READING_GROUP = "27-214"
EDU_GROUP = "27-118"


def xlsx_bytes(response):
    if getattr(response, "streaming_content", None) is not None:
        return b"".join(response.streaming_content)
    return response.content


class ReportFlows(TestCase):
    def setUp(self):
        cache.clear()
        self.sport_manager = User.objects.create_user("50001", PASSWORD, name="مسئول ورزش", ring="ستاد")
        self.reading_manager = User.objects.create_user("50002", PASSWORD, name="مسئول مطالعه", ring="ستاد")
        self.edu_manager = User.objects.create_user("50003", PASSWORD, name="مسئول آموزش", ring="ستاد")
        self.a = User.objects.create_user("27127", PASSWORD, name="عضو الف", ring=SPORT_GROUP)
        self.b = User.objects.create_user("27128", PASSWORD, name="عضو ب", ring=SPORT_GROUP)
        self.outsider = User.objects.create_user("27129", PASSWORD, name="عضو گروه دیگر", ring=READING_GROUP)
        self.admin = User.objects.create_user("90002", PASSWORD, name="ادمین", is_admin=True)
        ReportManager.objects.create(responsibility="sport", group=SPORT_GROUP, user=self.sport_manager)
        ReportManager.objects.create(responsibility="reading", group=READING_GROUP, user=self.reading_manager)
        ReportManager.objects.create(responsibility="education", group=EDU_GROUP, user=self.edu_manager)
        self.client = APIClient(enforce_csrf_checks=True)

    def signin(self, user):
        token = self.client.get("/api/session/").json()["csrf"]
        with patch("core.attendance.lookup", return_value={"status": "unavailable"}):
            response = self.client.post("/api/login/", {"code": user.code, "password": PASSWORD},
                                        format="json", HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 200, response.content)
        self.client.credentials(HTTP_X_CSRFTOKEN=response.json()["csrf"])

    def url(self, responsibility, group, start, end, export=False):
        suffix = "/export/" if export else "/"
        return (f"/api/reports/{responsibility}{suffix}?group={group}"
                f"&start={start.isoformat()}&end={end.isoformat()}")

    # --- authorization ---------------------------------------------------

    def test_assigned_manager_reads_only_own_group(self):
        start, end = date(2026, 1, 3), date(2026, 1, 9)
        Growth.objects.create(actor=self.a, day=start, sport=2, reading=10)
        Growth.objects.create(actor=self.outsider, day=start, sport=9, reading=900)
        self.signin(self.sport_manager)
        response = self.client.get(self.url("sport", SPORT_GROUP, start, end))
        self.assertEqual(response.status_code, 200, response.content)
        body = response.json()
        self.assertEqual(body["group"], SPORT_GROUP)
        codes = {row["code"] for row in body["members"]}
        self.assertEqual(codes, {self.a.code, self.b.code})
        self.assertNotIn(self.outsider.code, codes)

    def test_ordinary_member_is_rejected(self):
        start, end = date(2026, 1, 3), date(2026, 1, 9)
        self.signin(self.a)
        self.assertEqual(self.client.get(self.url("sport", SPORT_GROUP, start, end)).status_code, 403)
        self.assertEqual(self.client.get(self.url("sport", SPORT_GROUP, start, end, export=True)).status_code, 403)

    def test_anonymous_request_is_rejected(self):
        start, end = date(2026, 1, 3), date(2026, 1, 9)
        self.assertEqual(self.client.get(self.url("sport", SPORT_GROUP, start, end)).status_code, 403)

    def test_cross_group_and_cross_responsibility_are_rejected(self):
        start, end = date(2026, 1, 3), date(2026, 1, 9)
        self.signin(self.sport_manager)
        # Same responsibility, a group the manager is not assigned to.
        self.assertEqual(self.client.get(self.url("sport", READING_GROUP, start, end)).status_code, 403)
        # Same group, but a responsibility the manager does not hold.
        self.assertEqual(self.client.get(self.url("reading", SPORT_GROUP, start, end)).status_code, 403)

    def test_unknown_responsibility_is_rejected(self):
        self.signin(self.sport_manager)
        response = self.client.get(self.url("bogus", SPORT_GROUP, date(2026, 1, 3), date(2026, 1, 9)))
        self.assertEqual(response.status_code, 400)

    def test_missing_group_is_rejected(self):
        self.signin(self.sport_manager)
        response = self.client.get("/api/reports/sport/?start=2026-01-03&end=2026-01-09")
        self.assertEqual(response.status_code, 400)

    # --- date range validation -------------------------------------------

    def test_invalid_ranges_are_rejected(self):
        self.signin(self.sport_manager)
        cases = [
            "?group=%s&start=2026-01-09&end=2026-01-03" % SPORT_GROUP,
            "?group=%s&start=2026-01-03" % SPORT_GROUP,
            "?group=%s&end=2026-01-03" % SPORT_GROUP,
            "?group=%s&start=not-a-date&end=2026-01-03" % SPORT_GROUP,
            "?group=%s&start=2025-01-01&end=2026-06-01" % SPORT_GROUP,
        ]
        for query in cases:
            self.assertEqual(self.client.get("/api/reports/sport/" + query).status_code, 400, query)

    def test_week_start_is_saturday(self):
        # 2026-01-01 is a Thursday, so the surrounding week opens on 2025-12-27.
        self.assertEqual(reports.week_start(date(2026, 1, 1)), date(2025, 12, 27))
        self.assertEqual(reports.week_start(date(2026, 1, 3)), date(2026, 1, 3))
        self.assertEqual(reports.week_start(date(2026, 1, 4)), date(2026, 1, 3))
        # No query string falls back to the current week, never a hardcoded one.
        start, end = reports.parse_range({})
        self.assertEqual(start, reports.week_start(timezone.localdate()))
        self.assertEqual(end, timezone.localdate())

    # --- sport aggregation -----------------------------------------------

    def test_sport_totals_and_zero_vs_missing(self):
        start, end = date(2026, 1, 3), date(2026, 1, 5)  # three days
        Growth.objects.create(actor=self.a, day=start, sport=2, reading=0)
        Growth.objects.create(actor=self.a, day=start + timedelta(days=1), sport=0, reading=0)
        Growth.objects.create(actor=self.a, day=start + timedelta(days=2), sport=1, reading=0)
        # Member b submits nothing at all.
        self.signin(self.sport_manager)
        body = self.client.get(self.url("sport", SPORT_GROUP, start, end)).json()
        rows = {row["code"]: row for row in body["members"]}
        self.assertEqual(rows[self.a.code]["records"], 3)
        self.assertEqual(rows[self.a.code]["active_days"], 2)
        self.assertEqual(rows[self.a.code]["total_hours"], 3)
        self.assertEqual(rows[self.a.code]["zero_days"], 1)   # submitted a zero day
        self.assertEqual(rows[self.a.code]["missing_days"], 0)
        # A member with no records is distinct from a member who reported zero.
        self.assertEqual(rows[self.b.code]["records"], 0)
        self.assertEqual(rows[self.b.code]["active_days"], 0)
        self.assertEqual(rows[self.b.code]["missing_days"], 3)
        self.assertEqual(body["summary"]["total_hours"], 3)
        self.assertEqual(body["summary"]["members_with_activity"], 1)

    # --- reading aggregation ---------------------------------------------

    def test_reading_pages_and_days(self):
        start, end = date(2026, 1, 3), date(2026, 1, 9)
        Growth.objects.create(actor=self.outsider, day=start, sport=0, reading=30)
        Growth.objects.create(actor=self.outsider, day=start + timedelta(days=1), sport=0, reading=20)
        Growth.objects.create(actor=self.outsider, day=start + timedelta(days=2), sport=0, reading=0)
        self.signin(self.reading_manager)
        body = self.client.get(self.url("reading", READING_GROUP, start, end)).json()
        row = next(r for r in body["members"] if r["code"] == self.outsider.code)
        self.assertEqual(row["reading_days"], 2)
        self.assertEqual(row["total_pages"], 50)
        self.assertEqual(row["records"], 3)
        self.assertEqual(row["zero_days"], 1)
        self.assertEqual(body["summary"]["total_pages"], 50)

    # --- education: study + skills ---------------------------------------

    def test_education_report_for_group_with_members(self):
        learner = User.objects.create_user("27140", PASSWORD, name="درس‌خوان", ring=EDU_GROUP)
        start, end = date(2026, 1, 3), date(2026, 1, 9)
        Growth.objects.create(actor=learner, day=start, sport=0, reading=0, study=1.5, payload={"skillTitle": "خطاطی"})
        Growth.objects.create(actor=learner, day=start + timedelta(days=1), sport=0, reading=0, study=2.25, payload={})
        self.signin(self.edu_manager)
        body = self.client.get(self.url("education", EDU_GROUP, start, end)).json()
        row = next(r for r in body["members"] if r["code"] == learner.code)
        self.assertEqual(row["study_hours"], 3.75)
        self.assertEqual(row["study_days"], 2)
        self.assertEqual(row["avg_study_per_day"], 1.88)
        self.assertEqual(row["skill_activities"], 1)
        self.assertEqual(body["summary"]["total_study_hours"], 3.75)
        self.assertEqual(body["summary"]["total_skill_activities"], 1)

    def test_empty_period_reports_zero_without_activity(self):
        start, end = date(2026, 1, 3), date(2026, 1, 9)
        self.signin(self.sport_manager)
        body = self.client.get(self.url("sport", SPORT_GROUP, start, end)).json()
        self.assertEqual(body["summary"]["total_hours"], 0)
        self.assertEqual(body["summary"]["members_with_activity"], 0)
        self.assertEqual(len(body["members"]), 2)
        self.assertTrue(all(row["missing_days"] == 7 for row in body["members"]))

    # --- Excel export -----------------------------------------------------

    def test_sport_export_workbook(self):
        start, end = date(2026, 1, 3), date(2026, 1, 4)
        Growth.objects.create(actor=self.a, day=start, sport=2, reading=0)
        self.signin(self.sport_manager)
        response = self.client.get(self.url("sport", SPORT_GROUP, start, end, export=True))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"],
                         "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        self.assertIn("attachment", response["Content-Disposition"])
        workbook = load_workbook(BytesIO(xlsx_bytes(response)))
        self.assertEqual(workbook.sheetnames, ["خلاصهٔ گروه", "آمار فردی", "جزئیات روزانه"])
        detail = workbook["جزئیات روزانه"]
        self.assertEqual(detail["A2"].value, self.a.name)
        self.assertEqual(detail["E2"].value, 2)

    def test_education_export_has_four_sheets(self):
        learner = User.objects.create_user("27141", PASSWORD, name="درس‌خوان دو", ring=EDU_GROUP)
        start, end = date(2026, 1, 3), date(2026, 1, 4)
        Growth.objects.create(actor=learner, day=start, sport=0, reading=0, study=3, payload={"skillTitle": "شنا", "learned": "شنای قورباغه"})
        self.signin(self.edu_manager)
        response = self.client.get(self.url("education", EDU_GROUP, start, end, export=True))
        workbook = load_workbook(BytesIO(xlsx_bytes(response)))
        self.assertEqual(workbook.sheetnames, ["خلاصهٔ آموزش", "آمار فردی", "جزئیات درس", "جزئیات مهارت"])
        self.assertEqual(workbook["جزئیات مهارت"]["E2"].value, "شنا")

    # --- admin assignment CRUD -------------------------------------------

    def test_admin_manages_report_assignments(self):
        self.signin(self.admin)
        listing = self.client.get("/api/admin/report-managers/").json()
        self.assertEqual(len(listing["managers"]), 3)
        self.assertEqual({item["value"] for item in listing["responsibilities"]},
                         {"sport", "reading", "education"})
        created = self.client.post("/api/admin/report-managers/",
                                   {"responsibility": "reading", "code": self.b.code},
                                   format="json")
        self.assertEqual(created.status_code, 201, created.content)
        rid = created.json()["id"]
        # The group is derived from the member's own ring, never typed by the admin.
        self.assertTrue(ReportManager.objects.filter(pk=rid, group=self.b.ring).exists())
        removed = self.client.delete("/api/admin/report-managers/" + rid + "/")
        self.assertEqual(removed.status_code, 200)
        self.assertFalse(ReportManager.objects.filter(pk=rid).exists())

    def test_assignment_group_follows_member_ring(self):
        self.signin(self.admin)
        created = self.client.post("/api/admin/report-managers/",
                                   {"responsibility": "education", "code": self.a.code},
                                   format="json")
        self.assertEqual(created.status_code, 201, created.content)
        item = ReportManager.objects.get(pk=created.json()["id"])
        self.assertEqual(item.group, self.a.ring)

    def test_assignment_requires_member_with_ring(self):
        self.signin(self.admin)
        loner = User.objects.create_user("50009", PASSWORD, name="بدون حلقه")
        response = self.client.post("/api/admin/report-managers/",
                                    {"responsibility": "sport", "code": loner.code}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_non_admin_cannot_manage_assignments(self):
        self.signin(self.sport_manager)
        self.assertEqual(self.client.get("/api/admin/report-managers/").status_code, 403)
        self.assertEqual(self.client.post("/api/admin/report-managers/",
                                          {"responsibility": "sport", "code": self.a.code},
                                          format="json").status_code, 403)

    def test_session_exposes_report_roles(self):
        self.signin(self.sport_manager)
        roles = self.client.get("/api/session/").json()["reports"]
        self.assertEqual(roles, [{"responsibility": "sport", "group": SPORT_GROUP, "label": "تربیت بدنی"}])
