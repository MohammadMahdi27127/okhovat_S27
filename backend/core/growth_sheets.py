"""Private, idempotent Google Sheets reporting for coach-assigned students."""
import logging
import os
from datetime import date
from datetime import timedelta
from urllib.parse import quote

import requests
from django.db import transaction
from django.db.models import OuterRef, Subquery
from django.utils import timezone

from . import models as m

log = logging.getLogger("okhovat.growth_sheets")

PARAMETER_FIELDS = {
    "study": ("study",),
    "sport": ("sport",),
    "reading": ("reading",),
    "skill": ("skillTitle", "learned", "practice", "proofName"),
    "responsibility": ("responsibility",),
    "leisure": ("leisure",),
}
SHEET_MARKER = "اخوت | پیگیری افراد خاص | v1"
DAILY_HEADERS = [
    "تاریخ", "نام عضو", "کد گروهی", "مربی", "درس (ساعت)", "ورزش (ساعت)",
    "مطالعه (صفحه)", "عنوان مهارت", "یادگیری", "تمرین", "مسئولیت‌پذیری",
    "اوقات فراغت", "نام مستند مهارت", "زمان ثبت", "شناسه همگام‌سازی",
]
DASHBOARD_HEADERS = [
    "نام عضو", "کد گروهی", "مربی", "شاخص‌های پیگیری", "آخرین گزارش",
    "وضعیت پیگیری", "وضعیت همگام‌سازی",
]
API = "https://sheets.googleapis.com/v4"
MAX_ATTEMPTS = 8


class SheetSyncError(Exception):
    def __init__(self, code):
        self.code = code[:80]
        super().__init__(self.code)


def growth_snapshot(data, parameters):
    """Keep only selected, existing GrowthInput fields; never export proof URLs."""
    fields = {field for parameter in parameters for field in PARAMETER_FIELDS[parameter]}
    result = {
        "day": data["day"].isoformat(),
        "submitted_at": timezone.now().isoformat(),
    }
    for field in fields:
        if field in data:
            result[field] = data[field]
    return result


def _credentials():
    path = os.getenv("GOOGLE_APPLICATION_CREDENTIALS", "").strip()
    if not path:
        raise SheetSyncError("google_credentials_missing")
    try:
        from google.auth.transport.requests import Request as GoogleRequest
        from google.oauth2.service_account import Credentials
        credentials = Credentials.from_service_account_file(
            path, scopes=["https://www.googleapis.com/auth/spreadsheets"]
        )
        credentials.refresh(GoogleRequest())
    except Exception as error:
        # Avoid logging exception strings: transport errors may contain URLs or
        # authentication details. Only the exception class is retained.
        raise SheetSyncError("google_auth_" + type(error).__name__.lower()) from None
    return credentials.token


def _request(method, url, token, *, body=None, params=None):
    try:
        response = requests.request(
            method, url, headers={"Authorization": "Bearer " + token},
            json=body, params=params, timeout=(4, 20),
        )
    except requests.RequestException as error:
        raise SheetSyncError("google_network_" + type(error).__name__.lower()) from None
    if not response.ok:
        raise SheetSyncError(f"google_http_{response.status_code}")
    if not response.content:
        return {}
    try:
        return response.json()
    except ValueError:
        raise SheetSyncError("google_invalid_response") from None


def _range(title, cells):
    return "'" + title.replace("'", "''") + "'!" + cells


def _get_values(token, spreadsheet_id, title, cells):
    url = f"{API}/spreadsheets/{quote(spreadsheet_id, safe='')}/values/{quote(_range(title, cells), safe='')}"
    return _request("GET", url, token).get("values", [])


def _update_values(token, spreadsheet_id, title, cells, values):
    url = f"{API}/spreadsheets/{quote(spreadsheet_id, safe='')}/values/{quote(_range(title, cells), safe='')}"
    return _request("PUT", url, token, params={"valueInputOption": "RAW"}, body={"values": values})


def _batch(token, spreadsheet_id, requests_body):
    url = f"{API}/spreadsheets/{quote(spreadsheet_id, safe='')}:batchUpdate"
    return _request("POST", url, body={"requests": requests_body})


def _sheet_metadata(token, spreadsheet_id):
    url = f"{API}/spreadsheets/{quote(spreadsheet_id, safe='')}"
    try:
        return _request("GET", url, token, params={
            "fields": "sheets.properties(sheetId,title,gridProperties)"
        }).get("sheets", [])
    except SheetSyncError as error:
        if error.code == "google_http_404":
            raise SheetSyncError("spreadsheet_not_found") from None
        raise


def _initialization_requests(sheet_id, columns, *, daily):
    requests_body = [
        {"updateSheetProperties": {"properties": {
            "sheetId": sheet_id,
            "gridProperties": {"frozenRowCount": 2},
            "rightToLeft": True,
        }, "fields": "gridProperties.frozenRowCount,rightToLeft"}},
        {"repeatCell": {"range": {
            "sheetId": sheet_id, "startRowIndex": 0, "endRowIndex": 1,
            "startColumnIndex": 0, "endColumnIndex": columns,
        }, "cell": {"userEnteredFormat": {
            "backgroundColor": {"red": 0.04, "green": 0.35, "blue": 0.28},
            "textFormat": {"foregroundColor": {"red": 1, "green": 1, "blue": 1},
                           "bold": True, "fontSize": 14},
            "horizontalAlignment": "RIGHT",
        }}, "fields": "userEnteredFormat"}},
        {"repeatCell": {"range": {
            "sheetId": sheet_id, "startRowIndex": 1, "endRowIndex": 2,
            "startColumnIndex": 0, "endColumnIndex": columns,
        }, "cell": {"userEnteredFormat": {
            "backgroundColor": {"red": 0.85, "green": 0.93, "blue": 0.9},
            "textFormat": {"foregroundColor": {"red": 0.05, "green": 0.2, "blue": 0.16},
                           "bold": True},
            "horizontalAlignment": "RIGHT", "wrapStrategy": "WRAP",
        }}, "fields": "userEnteredFormat"}},
        {"addBanding": {"bandedRange": {
            "range": {"sheetId": sheet_id, "startRowIndex": 1, "startColumnIndex": 0,
                      "endColumnIndex": columns},
            "rowProperties": {
                "headerColor": {"red": 0.85, "green": 0.93, "blue": 0.9},
                "firstBandColor": {"red": 1, "green": 1, "blue": 1},
                "secondBandColor": {"red": 0.95, "green": 0.98, "blue": 0.96},
            },
        }}},
        {"setBasicFilter": {"filter": {
            "range": {"sheetId": sheet_id, "startRowIndex": 1, "startColumnIndex": 0,
                      "endColumnIndex": columns}
        }}},
        {"updateDimensionProperties": {"range": {
            "sheetId": sheet_id, "dimension": "COLUMNS", "startIndex": 0, "endIndex": columns,
        }, "properties": {"pixelSize": 150}, "fields": "pixelSize"}},
    ]
    if daily:
        requests_body.extend([
            {"updateDimensionProperties": {"range": {
                "sheetId": sheet_id, "dimension": "COLUMNS",
                "startIndex": 14, "endIndex": 15,
            }, "properties": {"hiddenByUser": True}, "fields": "hiddenByUser"}},
            {"repeatCell": {"range": {
                "sheetId": sheet_id, "startRowIndex": 2, "startColumnIndex": 0, "endColumnIndex": 1,
            }, "cell": {"userEnteredFormat": {"numberFormat": {"type": "DATE", "pattern": "yyyy/mm/dd"}}},
             "fields": "userEnteredFormat.numberFormat"}},
            {"repeatCell": {"range": {
                "sheetId": sheet_id, "startRowIndex": 2, "startColumnIndex": 4, "endColumnIndex": 6,
            }, "cell": {"userEnteredFormat": {"numberFormat": {"type": "NUMBER", "pattern": "0.00"}}},
             "fields": "userEnteredFormat.numberFormat"}},
        ])
    return requests_body


def _ensure_sheets(token, spreadsheet_id):
    metadata = _sheet_metadata(token, spreadsheet_id)
    titles = {item["properties"]["title"]: item["properties"]["sheetId"] for item in metadata}
    specifications = [
        ("پیگیری - داشبورد", DASHBOARD_HEADERS, False),
        ("پیگیری - روزانه", DAILY_HEADERS, True),
    ]
    for title, headers, _ in specifications:
        if title in titles:
            values = _get_values(token, spreadsheet_id, title, "A1:O2")
            if len(values) < 2 or values[0][0] != SHEET_MARKER or values[1][:len(headers)] != headers:
                # Never clear or repurpose a tab that we cannot identify as
                # one initialized by this integration.
                raise SheetSyncError("sheet_name_conflict")

    # Google applies batchUpdate atomically. A worker retry can therefore
    # never encounter a half-created tab without its marker and headers.
    next_sheet_id = max(titles.values(), default=0) + 1
    create_requests = []
    for title, headers, daily in specifications:
        if title in titles:
            continue
        sheet_id = next_sheet_id
        next_sheet_id += 1
        create_requests.append({"addSheet": {"properties": {
            "sheetId": sheet_id, "title": title,
            "gridProperties": {"rowCount": 1000, "columnCount": 20, "frozenRowCount": 2},
            "rightToLeft": True,
        }}})
        create_requests.append({"updateCells": {
            "start": {"sheetId": sheet_id, "rowIndex": 0, "columnIndex": 0},
            "rows": [
                {"values": [{"userEnteredValue": {"stringValue": SHEET_MARKER}}]},
                {"values": [{"userEnteredValue": {"stringValue": header}} for header in headers]},
            ],
            "fields": "userEnteredValue",
        }})
        create_requests.extend(_initialization_requests(sheet_id, len(headers), daily=daily))
    if create_requests:
        _batch(token, spreadsheet_id, create_requests)
    names = [title for title, _, _ in specifications]
    return names[0], names[1]


def _append_idempotently(token, spreadsheet_id, title, row, key):
    keys = _get_values(token, spreadsheet_id, title, "O:O")
    row_number = next(
        (index + 1 for index, cells in enumerate(keys) if cells and cells[0] == key),
        None,
    )
    if row_number:
        _update_values(token, spreadsheet_id, title, f"A{row_number}:O{row_number}", [row])
    else:
        url = f"{API}/spreadsheets/{quote(spreadsheet_id, safe='')}/values/{quote(_range(title, 'A:O'), safe='')}:append"
        _request("POST", url, token, params={
            "valueInputOption": "RAW", "insertDataOption": "INSERT_ROWS"
        }, body={"values": [row]})


def _dashboard_rows(coach_id):
    assignments = m.CoachStudentAssignment.objects.filter(
        coach_id=coach_id, active=True, student__is_active=True
    ).select_related("student", "coach", "tracking_config").annotate(
        latest_submission=Subquery(
            m.Growth.objects.filter(actor_id=OuterRef("student_id"))
            .order_by("-day").values("day")[:1]
        ),
        sync_status=Subquery(
            m.GrowthSheetSync.objects.filter(
                coach_id=coach_id,
                student_id=OuterRef("student_id"),
            ).order_by("-day").values("status")[:1]
        ),
    ).order_by("student__name", "student_id")[:1000]
    rows = []
    for assignment in assignments:
        try:
            config = assignment.tracking_config
        except m.StudentTrackingConfig.DoesNotExist:
            continue
        if not config.active:
            continue
        latest = assignment.latest_submission
        sync_status = assignment.sync_status or "در انتظار گزارش"
        sync_status = {
            "pending": "در انتظار", "processing": "در حال ارسال",
            "retry": "تلاش دوباره", "synced": "همگام‌شده", "failed": "ناموفق",
        }.get(sync_status, sync_status)
        labels = dict(m.GROWTH_TRACKING_PARAMETERS)
        rows.append([
            assignment.student.name, assignment.student_id,
            assignment.coach.name, "، ".join(labels.get(key, key) for key in config.parameters),
            latest.isoformat() if latest else "", "فعال", sync_status,
        ])
    return rows


def _sync_row(job, token):
    if not job.spreadsheet_id:
        raise SheetSyncError("spreadsheet_not_configured")
    dashboard, daily = _ensure_sheets(token, job.spreadsheet_id)
    values = job.payload
    parameter_values = {
        "study": values.get("study", ""),
        "sport": values.get("sport", ""),
        "reading": values.get("reading", ""),
        "skillTitle": values.get("skillTitle", ""),
        "learned": values.get("learned", ""),
        "practice": values.get("practice", ""),
        "responsibility": values.get("responsibility", ""),
        "leisure": values.get("leisure", ""),
    }
    key = f"{job.coach_id}:{job.student_id}:{job.day.isoformat()}"
    sheet_date = (job.day - date(1899, 12, 30)).days
    row = [
        sheet_date, job.student.name, job.student_id, job.coach.name,
        parameter_values["study"], parameter_values["sport"], parameter_values["reading"],
        parameter_values["skillTitle"], parameter_values["learned"], parameter_values["practice"],
        parameter_values["responsibility"], parameter_values["leisure"],
        values.get("proofName", ""), values.get("submitted_at", ""), key,
    ]
    _append_idempotently(token, job.spreadsheet_id, daily, row, key)

    dashboard_values = _get_values(token, job.spreadsheet_id, dashboard, "A1:G1000")
    dashboard_rows = _dashboard_rows(job.coach_id)
    if dashboard_values and dashboard_values[0][0] == SHEET_MARKER and dashboard_values[1][:7] == DASHBOARD_HEADERS:
        # Only rewrite data rows in the integration-owned tab. The marker and
        # exact headers are checked immediately before this operation.
        clear_url = f"{API}/spreadsheets/{quote(job.spreadsheet_id, safe='')}/values/{quote(_range(dashboard, 'A3:G1000'), safe='')}:clear"
        _request("POST", clear_url, token, body={})
        if dashboard_rows:
            _update_values(token, job.spreadsheet_id, dashboard, "A3", dashboard_rows)


def process_next():
    """Claim and process one due outbox row; return False when the queue is empty."""
    now = timezone.now()
    with transaction.atomic():
        # Recover a worker terminated after claiming a job but before recording
        # its result; the stable row key makes replay harmless.
        m.GrowthSheetSync.objects.filter(
            status="processing", updated__lt=now - timedelta(minutes=5)
        ).update(
            status="retry", next_attempt_at=now, last_error="worker_interrupted",
            updated=now,
        )
        job = (
            m.GrowthSheetSync.objects.select_for_update(skip_locked=True)
            .filter(status__in=["pending", "retry"], next_attempt_at__lte=now)
            .order_by("created").first()
        )
        if job is None:
            return False
        job.status = "processing"
        job.attempts += 1
        job.save(update_fields=["status", "attempts", "updated"])
        job_id = job.pk
    job = m.GrowthSheetSync.objects.select_related("coach", "student").get(pk=job_id)
    if not _prepare_job_for_sync(job):
        return True
    try:
        token = _credentials()
        _sync_row(job, token)
    except SheetSyncError as error:
        _mark_failure(job_id, error.code)
    except Exception as error:
        _mark_failure(job_id, "internal_" + type(error).__name__.lower())
    else:
        m.GrowthSheetSync.objects.filter(pk=job_id).update(
            status="synced", last_error="", synced_at=timezone.now(), updated=timezone.now()
        )
        log.info("growth_sheet_synced coach=%s student=%s day=%s",
                 job.coach_id, job.student_id, job.day.isoformat())
    return True


def _mark_failure(job_id, code):
    job = m.GrowthSheetSync.objects.get(pk=job_id)
    exhausted = job.attempts >= MAX_ATTEMPTS
    delay = min(60 * (2 ** min(job.attempts, 8)), 6 * 60 * 60)
    job.status = "failed" if exhausted else "retry"
    job.last_error = code[:80]
    job.next_attempt_at = timezone.now() + timedelta(seconds=delay)
    job.save(update_fields=["status", "last_error", "next_attempt_at", "updated"])
    log.warning("growth_sheet_sync_failed coach=%s student=%s code=%s attempt=%s",
                job.coach_id, job.student_id, code, job.attempts)


def _prepare_job_for_sync(job):
    """Recheck authorization and destination immediately before any Google write."""
    authorized = m.CoachStudentAssignment.objects.filter(
        coach_id=job.coach_id, student_id=job.student_id, active=True,
        coach__is_active=True, coach__is_coach=True,
        student__is_active=True, student__is_coach=False,
    ).exists()
    now = timezone.now()
    if not authorized:
        m.GrowthSheetSync.objects.filter(pk=job.pk).update(
            status="failed", last_error="tracking_access_revoked", updated=now
        )
        return False
    destination = m.CoachSheetDestination.objects.filter(
        coach_id=job.coach_id
    ).values_list("spreadsheet_id", flat=True).first()
    if not destination:
        m.GrowthSheetSync.objects.filter(pk=job.pk).update(
            status="failed", last_error="spreadsheet_not_configured", updated=now
        )
        return False
    if destination != job.spreadsheet_id:
        m.GrowthSheetSync.objects.filter(pk=job.pk).update(
            spreadsheet_id=destination, status="pending", attempts=0,
            next_attempt_at=now, last_error="", updated=now,
        )
        return False
    return True
