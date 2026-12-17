"""Tests for the Bale reminder mission: eligibility, idempotency and delivery.

No real network call is made: every sender is injected or the client is disabled.
"""

import json
from datetime import datetime, time as clock, timedelta
from io import StringIO
from unittest.mock import patch

from django.core.cache import cache
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.utils import timezone

from . import bale, bale_reminders as engine, models as m
from .bale import BaleResult
from .bale_texts import DEFAULT_TEXTS, message_for


class BaleReminderTests(TestCase):
    def setUp(self):
        cache.clear()
        self.member = m.User.objects.create_user("27127", "Test-only$Password83", name="عضو",
                                                  ring="الف", team="آموزش", bale_id="123456789")
        self.peer = m.User.objects.create_user("27128", "Test-only$Password83", name="همراه",
                                                ring="الف", bale_id="123456788")
        self.coach = m.User.objects.create_user("90001", "Test-only$Password83", name="مربی",
                                                 is_coach=True, bale_id="123456787")
        self.admin = m.User.objects.create_user("90002", "Test-only$Password83", name="ادمین",
                                                 is_admin=True, bale_id="123456786")
        self.nobale = m.User.objects.create_user("27129", "Test-only$Password83", name="بدون بله")
        self.day = timezone.localdate()
        self.sent = []

    # --- helpers -----------------------------------------------------------------
    def sender(self, fail_for=(), blocked_for=(), crash_for=()):
        def send(chat_id, text):
            self.sent.append((chat_id, text))
            if chat_id in crash_for:
                raise RuntimeError("network down")
            if chat_id in fail_for:
                return BaleResult(False, 500, "internal", retryable=True)
            if chat_id in blocked_for:
                return BaleResult(False, 403, "bot was blocked by the user", blocked=True)
            return BaleResult(True, 200, message_id="msg-" + str(len(self.sent)))
        return send

    def run_slot(self, slot, **kwargs):
        kwargs.setdefault("sender", self.sender())
        kwargs.setdefault("pause", 0)
        return engine.run_slot(slot, day=self.day, **kwargs)

    def login_today(self, user, at=None):
        return m.AuditEvent.objects.create(actor=user, action="login",
                                           created=at or timezone.now())

    def growth_today(self, user):
        return m.Growth.objects.create(actor=user, day=self.day, sport=1, reading=10)

    def publish_growth(self, user):
        return m.Post.objects.create(pk=m.growth_post_id(user.code, self.day), actor=user,
                                     payload={"type": "رشد فردی", "growthDay": self.day.isoformat()})

    def chat_ids(self):
        return {chat for chat, _ in self.sent}

    # --- P03: inactivity detection -----------------------------------------------
    def test_inactive_slot_reaches_only_members_without_login_or_growth(self):
        self.login_today(self.peer)
        self.growth_today(self.coach)
        summary = self.run_slot("inactive_20")
        self.assertEqual(summary["eligible"], 2)  # member + admin (peer/coach are active today)
        self.assertEqual(self.chat_ids(), {self.member.bale_id, self.admin.bale_id})
        self.assertEqual(summary["sent"], 2)
        self.assertNotIn(self.nobale.bale_id, self.chat_ids())

    def test_growth_activity_alone_counts_as_active(self):
        self.growth_today(self.member)
        self.run_slot("inactive_20")
        self.assertNotIn(self.member.bale_id, self.chat_ids())

    def test_login_from_a_previous_day_does_not_count_as_active_today(self):
        start, _ = engine.day_bounds(self.day)
        self.login_today(self.member, at=start - timedelta(hours=1))
        self.run_slot("inactive_20")
        self.assertIn(self.member.bale_id, self.chat_ids())

    def test_login_is_read_from_the_audit_table(self):
        self.login_today(self.member)
        self.assertNotIn(self.member.code, {u.code for u in engine.targets("inactive_20", self.day)})

    def test_members_without_a_valid_bale_id_are_skipped(self):
        self.member.bale_id = "not-a-chat-id"
        self.member.save(update_fields=["bale_id"])
        self.run_slot("inactive_20")
        self.assertNotIn("not-a-chat-id", self.chat_ids())
        self.assertEqual(self.chat_ids(), {self.peer.bale_id, self.coach.bale_id, self.admin.bale_id})

    def test_suspended_and_inactive_accounts_get_nothing(self):
        self.peer.suspended_until = timezone.now() + timedelta(days=1)
        self.peer.save(update_fields=["suspended_until"])
        self.admin.is_active = False
        self.admin.save(update_fields=["is_active"])
        self.run_slot("inactive_20")
        self.assertEqual(self.chat_ids(), {self.member.bale_id, self.coach.bale_id})

    def test_state_change_between_20_and_22_stops_the_second_message(self):
        self.run_slot("inactive_20")
        self.assertIn(self.member.bale_id, self.chat_ids())
        # The member logs in after the 20:00 message.
        self.login_today(self.member)
        self.sent.clear()
        summary = self.run_slot("inactive_22")
        self.assertEqual(summary["sent"], 3)  # peer, coach and admin are still inactive
        self.assertNotIn(self.member.bale_id, self.chat_ids())
        self.assertEqual(m.BaleReminder.objects.filter(actor=self.member, slot="inactive_22").count(), 0)

    # --- P04/P05: growth-post slots ----------------------------------------------
    def test_growth_post_slots_skip_coaches_and_admins(self):
        self.run_slot("growth_post_10")
        self.assertEqual(self.chat_ids(), {self.member.bale_id, self.peer.bale_id})
        self.assertFalse(m.BaleReminder.objects.filter(actor__in=[self.coach, self.admin]).exists())

    def test_growth_post_slot_skips_whoever_published_today(self):
        self.publish_growth(self.member)
        summary = self.run_slot("growth_post_10")
        self.assertEqual(summary["sent"], 1)
        self.assertNotIn(self.member.bale_id, self.chat_ids())
        # Between 10:00 and 12:00 the peer publishes, so only ... nobody is left.
        self.publish_growth(self.peer)
        summary = self.run_slot("growth_post_12")
        self.assertEqual(summary["sent"], 0)
        self.assertEqual(summary["eligible"], 0)

    def test_a_normal_post_does_not_count_as_a_growth_post(self):
        m.Post.objects.create(actor=self.member, payload={"type": "شخصی", "title": "سلام"})
        self.run_slot("growth_post_10")
        self.assertIn(self.member.bale_id, self.chat_ids())

    # --- P06: reliability --------------------------------------------------------
    def test_rerunning_the_same_slot_sends_nothing_extra(self):
        first = self.run_slot("inactive_20")
        calls = len(self.sent)
        second = self.run_slot("inactive_20")
        self.assertEqual(first["sent"], first["eligible"])
        self.assertEqual(second["sent"], 0)
        self.assertEqual(len(self.sent), calls)
        self.assertEqual(m.BaleReminder.objects.filter(slot="inactive_20", status="sent", day=self.day).count(),
                         first["eligible"])

    def test_one_failing_member_does_not_stop_the_batch(self):
        summary = self.run_slot("inactive_20", sender=self.sender(fail_for={self.member.bale_id}))
        self.assertEqual(summary["failed"], 1)
        self.assertGreaterEqual(summary["sent"], 1)
        self.assertIn(self.peer.bale_id, self.chat_ids())
        failed = m.BaleReminder.objects.get(actor=self.member, slot="inactive_20", day=self.day)
        self.assertEqual(failed.status, "failed")
        self.assertIn("internal", failed.error)

    def test_a_crashing_client_is_recorded_and_does_not_abort(self):
        summary = self.run_slot("inactive_20", sender=self.sender(crash_for={self.member.bale_id}))
        self.assertEqual(summary["failed"], 1)
        self.assertIn(self.peer.bale_id, self.chat_ids())
        self.assertEqual(m.BaleReminder.objects.get(actor=self.member, slot="inactive_20",
                                                    day=self.day).error, "sender_crashed")

    def test_blocked_bot_is_recorded_without_touching_the_member(self):
        summary = self.run_slot("inactive_20", sender=self.sender(blocked_for={self.member.bale_id}))
        self.assertEqual(summary["blocked"], 1)
        record = m.BaleReminder.objects.get(actor=self.member, slot="inactive_20", day=self.day)
        self.assertEqual(record.status, "blocked")
        self.member.refresh_from_db()
        self.assertEqual(self.member.bale_id, "123456789")

    def test_two_workers_cannot_claim_the_same_delivery(self):
        m.BaleReminder.objects.get_or_create(actor=self.member, slot="inactive_20", day=self.day)
        self.assertTrue(engine._claim(self.member, "inactive_20", self.day, 15))
        self.assertFalse(engine._claim(self.member, "inactive_20", self.day, 15))
        self.assertEqual(m.BaleReminder.objects.get(actor=self.member, slot="inactive_20",
                                                    day=self.day).status, "sending")

    def test_a_stale_sending_claim_is_recoverable_after_restart(self):
        record, _ = m.BaleReminder.objects.get_or_create(actor=self.member, slot="inactive_20", day=self.day)
        m.BaleReminder.objects.filter(pk=record.pk).update(
            status="sending", updated=timezone.now() - timedelta(minutes=30))
        self.assertTrue(engine._claim(self.member, "inactive_20", self.day, 15))

    def test_dry_run_sends_nothing_and_leaves_state_untouched(self):
        summary = self.run_slot("inactive_20", dry_run=True)
        self.assertEqual(self.sent, [])
        self.assertEqual(summary["would_send"], summary["eligible"])
        self.assertFalse(m.BaleReminder.objects.exists())

    def test_delivered_row_blocks_a_late_second_attempt(self):
        self.run_slot("inactive_20")
        record = m.BaleReminder.objects.get(actor=self.member, slot="inactive_20", day=self.day)
        self.assertEqual(record.status, "sent")
        self.sent.clear()
        counts = {"sent": 0, "failed": 0, "skipped": 0, "blocked": 0, "would_send": 0}
        outcome = engine.deliver(self.member, "inactive_20", self.day, False, self.sender(), 15, counts)
        self.assertEqual(outcome, "skipped")
        self.assertEqual(len(self.sent), 0)

    # --- configuration and scheduling -------------------------------------------
    def test_slot_times_and_grace_window(self):
        zone = timezone.get_current_timezone()
        at_10 = timezone.make_aware(datetime.combine(self.day, clock(10, 30)), zone)
        self.assertEqual(engine.due_slots(at_10), ["growth_post_10"])
        self.assertEqual(engine.due_slots(timezone.make_aware(datetime.combine(self.day, clock(12, 1)), zone)),
                         ["growth_post_12"])
        # 20:00 is already outside the 120-minute grace window by 23:59.
        self.assertEqual(engine.due_slots(timezone.make_aware(datetime.combine(self.day, clock(23, 59)), zone)),
                         ["inactive_22"])
        self.assertEqual(engine.due_slots(timezone.make_aware(datetime.combine(self.day, clock(9, 0)), zone)), [])
        upcoming = engine.next_runs(timezone.make_aware(datetime.combine(self.day, clock(11, 0)), zone))
        self.assertEqual(upcoming[0][1], "growth_post_12")
        self.assertEqual(timezone.get_current_timezone_name(), "Asia/Tehran")

    def test_texts_exist_for_all_slots_and_can_be_overridden(self):
        self.assertEqual(set(DEFAULT_TEXTS), set(engine.SLOTS))
        text = message_for("inactive_20", "عضو")
        self.assertIn("عضو", text)
        self.assertNotIn("{name}", text)
        with override_settings(BALE_MESSAGE_TEXTS={"inactive_20": "سلام {name}، امروز را ثبت کن."}):
            self.assertEqual(message_for("inactive_20", "عضو آزمایشی"), "سلام عضو آزمایشی، امروز را ثبت کن.")

    @override_settings(BALE_ENABLED=False, BALE_BOT_TOKEN="")
    def test_client_is_disabled_without_a_token(self):
        with patch("core.bale.requests.post") as post:
            result = bale.send_message("123456789", "متن")
        self.assertFalse(result.ok)
        self.assertEqual(result.error, "bale_disabled")
        post.assert_not_called()

    def test_command_preview_needs_no_token(self):
        out = StringIO()
        call_command("bale_reminders", "--slot", "inactive_20", "--preview", stdout=out)
        payload = json.loads(out.getvalue())
        self.assertEqual(payload["eligible"], 4)  # member, peer, coach, admin

    def test_command_refuses_real_send_without_token(self):
        with self.assertRaises(CommandError):
            call_command("bale_reminders", "--slot", "inactive_20")

    def test_command_dry_run_outputs_a_summary(self):
        out = StringIO()
        call_command("bale_reminders", "--slot", "inactive_20", "--dry-run", stdout=out)
        payload = json.loads(out.getvalue())
        self.assertTrue(payload["dry_run"])
        self.assertEqual(payload["would_send"], 4)
        self.assertFalse(m.BaleReminder.objects.exists())
        self.assertFalse(m.BaleReminderRun.objects.filter(dry_run=False).exists())

    def test_status_command_reports_today_counts(self):
        self.run_slot("inactive_20")
        out = StringIO()
        call_command("bale_status", stdout=out)
        payload = json.loads(out.getvalue())
        self.assertEqual(payload["today"]["inactive_20"]["sent"], 4)
        self.assertFalse(payload["enabled"])
        self.assertEqual(len(payload["next_runs"]), 4)

    def test_scheduler_once_is_a_noop_while_delivery_is_disabled(self):
        with override_settings(BALE_ENABLED=False, BALE_BOT_TOKEN=""):
            call_command("bale_scheduler", "--once", stdout=StringIO())
        self.assertFalse(m.BaleReminderRun.objects.exists())
