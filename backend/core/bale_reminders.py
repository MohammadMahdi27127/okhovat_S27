"""Daily Bale reminder engine: who is eligible, what to send, and how it is recorded.

Eligibility comes from the real database, never from a cached flag:

* inactive slots (20:00, 22:00): active, non-suspended member with a usable Bale
  chat id who has neither logged in today (``AuditEvent(action="login")``) nor
  saved a growth report today (``Growth(actor, day)``).
* growth-post slots (10:00, 12:00): normal members only (no coaches, no admins),
  active and non-suspended, who have not published today's growth post
  (``Post`` with the deterministic id from ``models.growth_post_id``).

Every delivery is stored in ``BaleReminder`` with the composite key
``(actor, slot, day)``; the row is claimed with one conditional UPDATE so two
workers can never send the same message.
"""

import logging
import re
import time
from collections import Counter
from datetime import datetime, time as clock, timedelta

from django.conf import settings
from django.db.models import F, Q
from django.utils import timezone

from . import bale, models as m
from .bale_texts import message_for

log = logging.getLogger("okhovat.bale")

SLOTS = ("inactive_20", "inactive_22", "growth_post_10", "growth_post_12")
INACTIVE_SLOTS = ("inactive_20", "inactive_22")
POST_SLOTS = ("growth_post_10", "growth_post_12")
SLOT_TIMES = {
    "growth_post_10": clock(10, 0),
    "growth_post_12": clock(12, 0),
    "inactive_20": clock(20, 0),
    "inactive_22": clock(22, 0),
}
MAX_ATTEMPTS = 5
BALE_CHAT_ID = re.compile(r"^-?\d{3,20}$")


def valid_chat_id(value):
    return bool(BALE_CHAT_ID.match(str(value or "").strip()))


def day_bounds(day):
    """Timezone-aware [start, end) window of one local day."""
    zone = timezone.get_current_timezone()
    start = timezone.make_aware(datetime.combine(day, clock.min), zone)
    return start, start + timedelta(days=1)


def eligible_members(slot, day):
    """Members that could receive the slot at all (role, state and Bale id)."""
    now = timezone.now()
    members = (m.User.objects.filter(is_active=True)
               .exclude(Q(suspended_until__isnull=False, suspended_until__gt=now))
               .exclude(bale_id=""))
    if slot in POST_SLOTS:
        members = members.filter(is_admin=False, is_coach=False)
    return [user for user in members.order_by("code").iterator() if valid_chat_id(user.bale_id)]


def activity_sets(day, codes):
    """Login, growth-report and published-growth-post sets for one day."""
    start, end = day_bounds(day)
    logged_in = set(m.AuditEvent.objects.filter(action="login", created__gte=start, created__lt=end)
                    .values_list("actor_id", flat=True))
    growth = set(m.Growth.objects.filter(day=day).values_list("actor_id", flat=True))
    post_ids = [m.growth_post_id(code, day) for code in codes]
    published = set(m.Post.objects.filter(pk__in=post_ids).values_list("pk", flat=True))
    return logged_in, growth, published


def targets(slot, day):
    """Users the slot should reach right now."""
    members = eligible_members(slot, day)
    logged_in, growth, published = activity_sets(day, [user.code for user in members])
    if slot in INACTIVE_SLOTS:
        return [user for user in members if user.code not in logged_in and user.code not in growth]
    return [user for user in members if m.growth_post_id(user.code, day) not in published]


def _claim(user, slot, day, stale_minutes):
    """Atomically take ownership of one delivery row; False means someone else has it."""
    now = timezone.now()
    cutoff = now - timedelta(minutes=stale_minutes)
    claimed = (m.BaleReminder.objects.filter(actor=user, slot=slot, day=day)
               .filter(Q(status__in=["pending", "failed"]) | Q(status="sending", updated__lt=cutoff))
               .update(status="sending", attempts=F("attempts") + 1, updated=now))
    return bool(claimed)


def deliver(user, slot, day, dry_run, sender, stale_minutes, counts):
    """Send one reminder if this worker wins the claim; never raises to the caller."""
    record = m.BaleReminder.objects.filter(actor=user, slot=slot, day=day).first()
    if record and record.status == "sent":
        counts["skipped"] += 1
        return "skipped"
    if record and record.attempts >= MAX_ATTEMPTS and record.status == "failed":
        counts["skipped"] += 1
        return "skipped"
    if dry_run:
        # A dry run must not create delivery rows.
        counts["would_send"] += 1
        return "would_send"
    m.BaleReminder.objects.get_or_create(actor=user, slot=slot, day=day)
    if not _claim(user, slot, day, stale_minutes):
        counts["skipped"] += 1
        return "skipped"
    text = message_for(slot, user.name)
    try:
        result = sender(user.bale_id.strip(), text)
    except Exception:  # A broken client must not stop the rest of the batch.
        log.exception("bale_send crashed slot=%s", slot)
        m.BaleReminder.objects.filter(actor=user, slot=slot, day=day).update(
            status="failed", error="sender_crashed", updated=timezone.now())
        counts["failed"] += 1
        return "failed"
    if result.ok:
        m.BaleReminder.objects.filter(actor=user, slot=slot, day=day).update(
            status="sent", message_id=(result.message_id or "")[:40], error="", updated=timezone.now())
        counts["sent"] += 1
        return "sent"
    status = "blocked" if result.blocked else "failed"
    m.BaleReminder.objects.filter(actor=user, slot=slot, day=day).update(
        status=status, error=(result.error or "")[:200], updated=timezone.now())
    counts[status] += 1
    return status


def run_slot(slot, day=None, dry_run=False, codes=None, limit=None, stale_minutes=15,
             pause=None, sender=None):
    """Run one slot once. ``pause`` (seconds) overrides the configured rate limit."""
    if slot not in SLOTS:
        raise ValueError(f"unknown slot: {slot}")
    day = day or timezone.localdate()
    sender = sender or bale.send_message
    members = targets(slot, day)
    if codes:
        wanted = {str(code) for code in codes}
        members = [user for user in members if user.code in wanted]
    if limit is not None:
        members = members[:max(0, int(limit))]
    run = m.BaleReminderRun.objects.create(slot=slot, day=day, dry_run=dry_run, eligible=len(members))
    counts = Counter()
    if pause is None:
        rate = float(getattr(settings, "BALE_RATE_PER_SECOND", 10) or 10)
        pause = 1.0 / max(rate, 0.1)
    for index, user in enumerate(members, start=1):
        deliver(user, slot, day, dry_run, sender, stale_minutes, counts)
        if not dry_run and index < len(members) and pause > 0:
            time.sleep(pause)
    run.finished = timezone.now()
    run.sent, run.failed, run.skipped, run.blocked = (counts["sent"], counts["failed"],
                                                     counts["skipped"], counts["blocked"])
    if dry_run:
        run.note = f"would_send={counts['would_send']}"
    run.save()
    summary = {
        "slot": slot, "day": day.isoformat(), "eligible": len(members), "dry_run": dry_run,
        "sent": counts["sent"], "failed": counts["failed"], "skipped": counts["skipped"],
        "blocked": counts["blocked"], "would_send": counts["would_send"], "run_id": run.pk,
    }
    log.info("bale_slot_done %s", summary)
    return summary


def due_slots(now=None):
    """Slots whose scheduled time has passed within the misfire grace window."""
    now = timezone.localtime(now or timezone.now())
    grace = timedelta(minutes=int(getattr(settings, "BALE_MISFIRE_GRACE_MINUTES", 120) or 120))
    due = []
    for slot, at in SLOT_TIMES.items():
        scheduled = now.replace(hour=at.hour, minute=at.minute, second=0, microsecond=0)
        if scheduled <= now < scheduled + grace:
            due.append(slot)
    return sorted(due, key=lambda name: SLOT_TIMES[name])


def already_ran(slot, day):
    return m.BaleReminderRun.objects.filter(slot=slot, day=day, dry_run=False,
                                            finished__isnull=False).exists()


def next_runs(now=None):
    """Upcoming slot datetimes, for logs and status output."""
    now = timezone.localtime(now or timezone.now())
    upcoming = []
    for slot, at in SLOT_TIMES.items():
        scheduled = now.replace(hour=at.hour, minute=at.minute, second=0, microsecond=0)
        if scheduled <= now:
            scheduled += timedelta(days=1)
        upcoming.append((scheduled, slot))
    return sorted(upcoming)
