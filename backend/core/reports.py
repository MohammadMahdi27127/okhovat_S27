"""Role-based group reporting for the three reporting responsibilities.

Every function is scoped to a single group (a ``User.ring`` value) and a
validated date range.  Authorization is never derived from request input: a
caller must hold a ``ReportManager`` row for the exact
(responsibility, group) pair before any data is read.

Only fields that physically exist in the database are reported.  Metrics such
as reading duration, book titles or skill duration are intentionally absent
because ``Growth`` does not store them.
"""
import math
from datetime import date, timedelta

from django.db.models import Count, Q, Sum
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Font
from rest_framework.exceptions import PermissionDenied, ValidationError

from . import models as m

RESPONSIBILITIES = dict(m.REPORT_RESPONSIBILITIES)
MAX_RANGE_DAYS = 366
HEADER_FONT = Font(bold=True)


# --- date helpers ---------------------------------------------------------

def _jalali(value):
    """Gregorian -> Jalali (Solar Hijri) date tuple; no external dependency."""
    gy, gm, gd = value.year, value.month, value.day
    g_d_m = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    gy2 = gy + 1 if gm > 2 else gy
    days = 355666 + 365 * gy + (gy2 + 3) // 4 - (gy2 + 99) // 100 + (gy2 + 399) // 400 + gd + g_d_m[gm - 1]
    jy = -1595 + 33 * (days // 12053)
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        return jy, 1 + days // 31, 1 + days % 31
    return jy, 7 + (days - 186) // 30, 1 + (days - 186) % 30


def jalali_text(value):
    jy, jm, jd = _jalali(value)
    return f"{jy:04d}/{jm:02d}/{jd:02d}"


def week_start(day):
    """Saturday, matching ``core.assistant.periods`` week boundaries."""
    return day - timedelta(days=(day.weekday() + 2) % 7)


def default_range():
    today = timezone.localdate()
    return week_start(today), today


def parse_range(query):
    start_raw = (query.get("start") or "").strip()
    end_raw = (query.get("end") or "").strip()
    if not start_raw and not end_raw:
        return default_range()
    if not start_raw or not end_raw:
        raise ValidationError("تاریخ شروع و پایان هر دو لازم است.")
    try:
        start, end = date.fromisoformat(start_raw), date.fromisoformat(end_raw)
    except ValueError:
        raise ValidationError("قالب تاریخ درست نیست.")
    if start > end:
        raise ValidationError("تاریخ شروع باید پیش از تاریخ پایان باشد.")
    if (end - start).days + 1 > MAX_RANGE_DAYS:
        raise ValidationError("بازهٔ گزارش حداکثر یک سال است.")
    return start, end


# --- authorization --------------------------------------------------------

def roles_for(user):
    """The (responsibility, group) pairs the user is responsible for."""
    return list(m.ReportManager.objects.filter(user=user).values_list("responsibility", "group"))


def require_manager(user, responsibility, group):
    if responsibility not in RESPONSIBILITIES:
        raise ValidationError("نوع گزارش معتبر نیست.")
    if not group:
        raise ValidationError("گروه انتخاب نشده است.")
    if user.is_admin:
        return
    if not m.ReportManager.objects.filter(user=user, responsibility=responsibility, group=group).exists():
        raise PermissionDenied("دسترسی به گزارش این گروه برای حساب شما فعال نیست.")


# --- aggregation ----------------------------------------------------------

def group_members(group):
    return list(m.User.objects.filter(is_active=True, ring=group).only("code", "name", "ring"))


def _totals(members, start, end):
    # Aliases must differ from the model fields: a name clash would make the
    # filtered counts below resolve ``sport``/``study``/``reading`` to the SUM
    # annotations instead of the columns, nesting aggregates and failing.
    rows = m.Growth.objects.filter(actor__in=members, day__range=(start, end)).values("actor_id").annotate(
        sport_total=Sum("sport"), study_total=Sum("study"), reading_total=Sum("reading"),
        records=Count("day"),
        sport_days=Count("day", filter=Q(sport__gt=0)),
        study_days=Count("day", filter=Q(study__gt=0)),
        reading_days=Count("day", filter=Q(reading__gt=0)),
    )
    return {row["actor_id"]: row for row in rows}


def _skill_days(members, start, end):
    """Days per member that carry a skill title; payload is JSON, so decode here."""
    counts = {}
    rows = m.Growth.objects.filter(actor__in=members, day__range=(start, end)).values_list("actor_id", "payload")
    for actor_id, payload in rows:
        if isinstance(payload, dict) and str(payload.get("skillTitle") or "").strip():
            counts[actor_id] = counts.get(actor_id, 0) + 1
    return counts


def _columns(pairs):
    return [{"key": key, "label": label} for key, label in pairs]


def _span(start, end):
    days = (end - start).days + 1
    return days, max(1, math.ceil(days / 7))


# --- per-responsibility reports ------------------------------------------

def sport_report(group, start, end):
    members = group_members(group)
    totals = _totals(members, start, end)
    days, weeks = _span(start, end)
    rows = []
    for member in members:
        agg = totals.get(member.pk, {})
        active = agg.get("sport_days", 0)
        hours = agg.get("sport_total") or 0
        records = agg.get("records", 0)
        rows.append({
            "code": member.code, "name": member.name, "ring": member.ring,
            "active_days": active,
            "total_hours": round(hours, 2),
            "avg_per_active_day": round(hours / active, 2) if active else None,
            "weekly_hours": round(hours / weeks, 2),
            "records": records,
            "zero_days": records - active,
            "missing_days": days - records,
        })
    rows.sort(key=lambda row: (-row["total_hours"], row["name"]))
    summary = {
        "group": group, "start": start, "end": end, "days": days, "weeks": weeks,
        "members": len(members),
        "members_with_activity": sum(1 for row in rows if row["active_days"]),
        "total_hours": round(sum(row["total_hours"] for row in rows), 2),
        "total_active_days": sum(row["active_days"] for row in rows),
        "total_records": sum(row["records"] for row in rows),
        "total_missing_days": sum(row["missing_days"] for row in rows),
    }
    cards = [
        {"label": "اعضای گروه", "value": summary["members"]},
        {"label": "اعضای دارای فعالیت", "value": summary["members_with_activity"]},
        {"label": "مجموع ساعت ورزش", "value": summary["total_hours"], "unit": "ساعت"},
        {"label": "مجموع روزهای فعال", "value": summary["total_active_days"]},
    ]
    columns = _columns([
        ("active_days", "روزهای فعال"), ("total_hours", "مجموع ساعت ورزش"),
        ("avg_per_active_day", "میانگین روزانه"), ("weekly_hours", "میانگین هفتگی"),
        ("records", "گزارش‌های ثبت‌شده"), ("zero_days", "روزهای ثبت‌شده با صفر"),
        ("missing_days", "روزهای بدون گزارش"),
    ])
    return {"responsibility": "sport", "group": group, "start": start, "end": end,
            "columns": columns, "cards": cards, "members": rows, "summary": summary}


def reading_report(group, start, end):
    members = group_members(group)
    totals = _totals(members, start, end)
    days, weeks = _span(start, end)
    rows = []
    for member in members:
        agg = totals.get(member.pk, {})
        reading_days = agg.get("reading_days", 0)
        pages = agg.get("reading_total") or 0
        records = agg.get("records", 0)
        rows.append({
            "code": member.code, "name": member.name, "ring": member.ring,
            "reading_days": reading_days,
            "total_pages": pages,
            "avg_pages_per_reading_day": round(pages / reading_days, 2) if reading_days else None,
            "records": records,
            "zero_days": records - reading_days,
            "missing_days": days - records,
        })
    rows.sort(key=lambda row: (-row["total_pages"], row["name"]))
    summary = {
        "group": group, "start": start, "end": end, "days": days, "weeks": weeks,
        "members": len(members),
        "members_with_activity": sum(1 for row in rows if row["reading_days"]),
        "total_pages": sum(row["total_pages"] for row in rows),
        "total_reading_days": sum(row["reading_days"] for row in rows),
        "total_records": sum(row["records"] for row in rows),
        "total_missing_days": sum(row["missing_days"] for row in rows),
    }
    cards = [
        {"label": "اعضای گروه", "value": summary["members"]},
        {"label": "اعضای دارای مطالعه", "value": summary["members_with_activity"]},
        {"label": "مجموع صفحات", "value": summary["total_pages"], "unit": "صفحه"},
        {"label": "مجموع روزهای مطالعه", "value": summary["total_reading_days"]},
    ]
    columns = _columns([
        ("reading_days", "روزهای مطالعه"), ("total_pages", "مجموع صفحات"),
        ("avg_pages_per_reading_day", "میانگین صفحات در روز"),
        ("records", "گزارش‌های ثبت‌شده"), ("zero_days", "روزهای ثبت‌شده با صفر"),
        ("missing_days", "روزهای بدون گزارش"),
    ])
    return {"responsibility": "reading", "group": group, "start": start, "end": end,
            "columns": columns, "cards": cards, "members": rows, "summary": summary}


def education_report(group, start, end):
    members = group_members(group)
    totals = _totals(members, start, end)
    skills = _skill_days(members, start, end)
    days, weeks = _span(start, end)
    rows = []
    for member in members:
        agg = totals.get(member.pk, {})
        study_days = agg.get("study_days", 0)
        hours = agg.get("study_total") or 0
        records = agg.get("records", 0)
        rows.append({
            "code": member.code, "name": member.name, "ring": member.ring,
            "study_hours": round(hours, 2),
            "study_days": study_days,
            "avg_study_per_day": round(hours / study_days, 2) if study_days else None,
            "weekly_study": round(hours / weeks, 2),
            "skill_activities": skills.get(member.pk, 0),
            "records": records,
            "missing_days": days - records,
        })
    rows.sort(key=lambda row: (-row["study_hours"], row["name"]))
    summary = {
        "group": group, "start": start, "end": end, "days": days, "weeks": weeks,
        "members": len(members),
        "members_with_activity": sum(1 for row in rows if row["study_days"] or row["skill_activities"]),
        "total_study_hours": round(sum(row["study_hours"] for row in rows), 2),
        "total_study_days": sum(row["study_days"] for row in rows),
        "total_skill_activities": sum(row["skill_activities"] for row in rows),
        "total_records": sum(row["records"] for row in rows),
        "total_missing_days": sum(row["missing_days"] for row in rows),
    }
    cards = [
        {"label": "اعضای گروه", "value": summary["members"]},
        {"label": "مجموع ساعت درس", "value": summary["total_study_hours"], "unit": "ساعت"},
        {"label": "مجموع روزهای درس", "value": summary["total_study_days"]},
        {"label": "مجموع فعالیت‌های مهارتی", "value": summary["total_skill_activities"]},
    ]
    columns = _columns([
        ("study_hours", "مجموع ساعت درس"), ("study_days", "روزهای درس"),
        ("avg_study_per_day", "میانگین درس روزانه"), ("weekly_study", "میانگین هفتگی درس"),
        ("skill_activities", "فعالیت‌های مهارتی"),
        ("records", "گزارش‌های ثبت‌شده"), ("missing_days", "روزهای بدون گزارش"),
    ])
    return {"responsibility": "education", "group": group, "start": start, "end": end,
            "columns": columns, "cards": cards, "members": rows, "summary": summary}


def build(responsibility, group, start, end):
    if responsibility == "sport":
        return sport_report(group, start, end)
    if responsibility == "reading":
        return reading_report(group, start, end)
    if responsibility == "education":
        return education_report(group, start, end)
    raise ValidationError("نوع گزارش معتبر نیست.")


# --- daily details --------------------------------------------------------

def _detail_rows(group, start, end, column):
    rows = (m.Growth.objects
            .filter(actor__ring=group, actor__is_active=True, day__range=(start, end), **{column + "__gt": 0})
            .select_related("actor").order_by("day", "actor__name"))
    return list(rows)


# --- Excel ----------------------------------------------------------------

def _write(ws, row, values):
    for index, value in enumerate(values, start=1):
        cell = ws.cell(row=row, column=index, value=value)
        if isinstance(value, date):
            cell.number_format = "yyyy-mm-dd"
    return row + 1


def _header(ws, titles):
    row = _write(ws, 1, titles)
    for cell in ws[1]:
        cell.font = HEADER_FONT
    ws.freeze_panes = "A2"
    return row


def _summary_sheet(wb, title, rows):
    ws = wb.create_sheet(title)
    _header(ws, ["شاخص", "مقدار"])
    for label, value in rows:
        _write(ws, ws.max_row + 1, [label, value])
    for column, width in zip("AB", (32, 26)):
        ws.column_dimensions[column].width = width


def _period(start, end):
    return f"{jalali_text(start)} تا {jalali_text(end)}"


def _sport_workbook(result, group, start, end):
    work = result["summary"]
    wb = Workbook()
    wb.remove(wb.active)
    _summary_sheet(wb, "خلاصهٔ گروه", [
        ("گروه", group), ("بازهٔ گزارش", _period(start, end)),
        ("تعداد اعضا", work["members"]),
        ("اعضای دارای فعالیت", work["members_with_activity"]),
        ("مجموع ساعت ورزش", work["total_hours"]),
        ("مجموع روزهای فعال", work["total_active_days"]),
        ("تعداد گزارش‌های ثبت‌شده", work["total_records"]),
        ("روزهای بدون گزارش (مجموع)", work["total_missing_days"]),
    ])
    ws = wb.create_sheet("آمار فردی")
    _header(ws, ["نام", "کد گروهی", "روزهای فعال", "مجموع ساعت ورزش", "میانگین روزانه",
                 "میانگین هفتگی", "گزارش‌های ثبت‌شده", "روزهای ثبت‌شده با صفر", "روزهای بدون گزارش"])
    for row in result["members"]:
        _write(ws, ws.max_row + 1, [row["name"], row["code"], row["active_days"], row["total_hours"],
                                    row["avg_per_active_day"], row["weekly_hours"], row["records"],
                                    row["zero_days"], row["missing_days"]])
    ws = wb.create_sheet("جزئیات روزانه")
    _header(ws, ["نام", "کد گروهی", "تاریخ", "تاریخ شمسی", "ساعت ورزش"])
    for record in _detail_rows(group, start, end, "sport"):
        _write(ws, ws.max_row + 1, [record.actor.name, record.actor_id, record.day,
                                    jalali_text(record.day), record.sport])
    return wb


def _reading_workbook(result, group, start, end):
    work = result["summary"]
    wb = Workbook()
    wb.remove(wb.active)
    _summary_sheet(wb, "خلاصهٔ گروه", [
        ("گروه", group), ("بازهٔ گزارش", _period(start, end)),
        ("تعداد اعضا", work["members"]),
        ("اعضای دارای مطالعه", work["members_with_activity"]),
        ("مجموع صفحات", work["total_pages"]),
        ("مجموع روزهای مطالعه", work["total_reading_days"]),
        ("تعداد گزارش‌های ثبت‌شده", work["total_records"]),
        ("روزهای بدون گزارش (مجموع)", work["total_missing_days"]),
    ])
    ws = wb.create_sheet("آمار فردی")
    _header(ws, ["نام", "کد گروهی", "روزهای مطالعه", "مجموع صفحات", "میانگین صفحات در روز",
                 "گزارش‌های ثبت‌شده", "روزهای ثبت‌شده با صفر", "روزهای بدون گزارش"])
    for row in result["members"]:
        _write(ws, ws.max_row + 1, [row["name"], row["code"], row["reading_days"], row["total_pages"],
                                    row["avg_pages_per_reading_day"], row["records"],
                                    row["zero_days"], row["missing_days"]])
    ws = wb.create_sheet("جزئیات مطالعه")
    _header(ws, ["نام", "کد گروهی", "تاریخ", "تاریخ شمسی", "صفحه مطالعه"])
    for record in _detail_rows(group, start, end, "reading"):
        _write(ws, ws.max_row + 1, [record.actor.name, record.actor_id, record.day,
                                    jalali_text(record.day), record.reading])
    return wb


def _education_workbook(result, group, start, end):
    work = result["summary"]
    wb = Workbook()
    wb.remove(wb.active)
    _summary_sheet(wb, "خلاصهٔ آموزش", [
        ("گروه", group), ("بازهٔ گزارش", _period(start, end)),
        ("تعداد اعضا", work["members"]),
        ("مجموع ساعت درس", work["total_study_hours"]),
        ("مجموع روزهای درس", work["total_study_days"]),
        ("مجموع فعالیت‌های مهارتی", work["total_skill_activities"]),
        ("تعداد گزارش‌های ثبت‌شده", work["total_records"]),
        ("روزهای بدون گزارش (مجموع)", work["total_missing_days"]),
    ])
    ws = wb.create_sheet("آمار فردی")
    _header(ws, ["نام", "کد گروهی", "مجموع ساعت درس", "روزهای درس", "میانگین درس روزانه",
                 "میانگین هفتگی درس", "فعالیت‌های مهارتی", "گزارش‌های ثبت‌شده", "روزهای بدون گزارش"])
    for row in result["members"]:
        _write(ws, ws.max_row + 1, [row["name"], row["code"], row["study_hours"], row["study_days"],
                                    row["avg_study_per_day"], row["weekly_study"], row["skill_activities"],
                                    row["records"], row["missing_days"]])
    ws = wb.create_sheet("جزئیات درس")
    _header(ws, ["نام", "کد گروهی", "تاریخ", "تاریخ شمسی", "ساعت درس"])
    for record in _detail_rows(group, start, end, "study"):
        _write(ws, ws.max_row + 1, [record.actor.name, record.actor_id, record.day,
                                    jalali_text(record.day), record.study])
    ws = wb.create_sheet("جزئیات مهارت")
    _header(ws, ["نام", "کد گروهی", "تاریخ", "تاریخ شمسی", "عنوان مهارت", "آموخته‌ها", "تمرین"])
    rows = (m.Growth.objects
            .filter(actor__ring=group, actor__is_active=True, day__range=(start, end))
            .select_related("actor").order_by("day", "actor__name"))
    for record in rows:
        payload = record.payload if isinstance(record.payload, dict) else {}
        title = str(payload.get("skillTitle") or "").strip()
        if not title:
            continue
        _write(ws, ws.max_row + 1, [record.actor.name, record.actor_id, record.day, jalali_text(record.day),
                                    title, str(payload.get("learned") or ""), str(payload.get("practice") or "")])
    return wb


def build_workbook(responsibility, result, group, start, end):
    if responsibility == "sport":
        return _sport_workbook(result, group, start, end)
    if responsibility == "reading":
        return _reading_workbook(result, group, start, end)
    return _education_workbook(result, group, start, end)
