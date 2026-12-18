"""Tests for the single-use Bale account-linking flow.

No real network call is made: the webhook is exercised through the Django
test client and the deep link is checked structurally only.
"""

import json
from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.utils import timezone

from . import bale_linking as linking, models as m

SECRET = "s" * 40
UPDATE_URL = f"/api/bale/webhook/{SECRET}/"


def private_update(text, chat_id=555000111, kind="message"):
    return {kind: {"chat": {"id": chat_id, "type": "private"}, "text": text}}


@override_settings(BALE_WEBHOOK_SECRET=SECRET, BALE_BOT_USERNAME="testbot")
class BaleLinkTokenTests(TestCase):
    def setUp(self):
        self.user = m.User.objects.create_user("27127", "Test-only$Password83", name="عضو")
        self.other = m.User.objects.create_user("27128", "Test-only$Password83", name="دیگری")

    def login(self, user=None):
        self.client.force_login(user or self.user)

    def test_create_token_returns_deep_link_and_pending_status(self):
        self.login()
        response = self.client.post("/api/bale/link/", {}, content_type="application/json")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload["link_url"].startswith("https://ble.ir/testbot?start="))
        raw = payload["link_url"].split("=", 1)[1]
        self.assertGreaterEqual(len(raw), 40)
        status = self.client.get("/api/bale/link/").json()
        self.assertEqual(status["state"], "pending")
        self.assertIn("expires_in", status)
        # Only the hash is stored.
        self.assertFalse(m.BaleLinkToken.objects.filter(token_hash=raw).exists())
        self.assertEqual(m.BaleLinkToken.objects.filter(user=self.user).count(), 1)

    def test_status_never_leaks_token_hash_or_chat_id(self):
        self.login()
        self.client.post("/api/bale/link/", {}, content_type="application/json")
        body = self.client.get("/api/bale/link/").content.decode()
        token = m.BaleLinkToken.objects.get(user=self.user)
        self.assertNotIn(token.token_hash, body)
        self.assertNotIn("token", body)
        self.assertNotIn("bale_id", body)
        self.user.bale_id = "424242424"
        self.user.save(update_fields=["bale_id"])
        body = self.client.get("/api/bale/link/").content.decode()
        self.assertNotIn("424242424", body)

    def test_link_requires_authentication(self):
        response = self.client.get("/api/bale/link/")
        self.assertIn(response.status_code, (401, 403))

    def test_new_token_replaces_the_outstanding_one(self):
        self.login()
        first = self.client.post("/api/bale/link/", {}, content_type="application/json").json()
        second = self.client.post("/api/bale/link/", {}, content_type="application/json").json()
        self.assertEqual(m.BaleLinkToken.objects.filter(user=self.user, used_at__isnull=True).count(), 1)
        raw_first = first["link_url"].split("=", 1)[1]
        raw_second = second["link_url"].split("=", 1)[1]
        self.assertNotEqual(raw_first, raw_second)
        self.assertIsNone(linking.consume_token(raw_first, "555000111"))
        self.assertIsNotNone(linking.consume_token(raw_second, "555000111"))

    def test_unlink_clears_chat_and_pending_tokens(self):
        self.user.bale_id = "555000111"
        self.user.save(update_fields=["bale_id"])
        self.login()
        response = self.client.post("/api/bale/unlink/", {}, content_type="application/json")
        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.bale_id, "")


@override_settings(BALE_WEBHOOK_SECRET=SECRET, BALE_BOT_USERNAME="testbot")
class BaleWebhookTests(TestCase):
    def setUp(self):
        self.user = m.User.objects.create_user("27127", "Test-only$Password83", name="عضو")
        self.other = m.User.objects.create_user("27128", "Test-only$Password83", name="دیگری")
        self.token = linking.create_link_token(self.user)
        self.raw = self.token

    def post_update(self, update, secret=SECRET, **extra):
        return self.client.post(f"/api/bale/webhook/{secret}/",
                                data=json.dumps(update), content_type="application/json", **extra)

    def test_wrong_secret_is_404(self):
        response = self.post_update(private_update("/start " + self.raw), secret="wrong-secret-value")
        self.assertEqual(response.status_code, 404)
        self.user.refresh_from_db()
        self.assertEqual(self.user.bale_id, "")

    def test_missing_secret_setting_is_404(self):
        with override_settings(BALE_WEBHOOK_SECRET=""):
            response = self.post_update(private_update("/start " + self.raw))
        self.assertEqual(response.status_code, 404)

    def test_private_start_links_the_user(self):
        response = self.post_update(private_update("/start " + self.raw, chat_id=777000999))
        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.bale_id, "777000999")
        self.assertTrue(m.AuditEvent.objects.filter(actor=self.user, action="bale_linked").exists())

    def test_start_with_bot_suffix_is_accepted(self):
        response = self.post_update(private_update("/start@testbot " + self.raw, chat_id=777000998))
        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.bale_id, "777000998")

    def test_replayed_update_does_not_relink(self):
        self.post_update(private_update("/start " + self.raw, chat_id=777000999))
        # Same raw token delivered again (or another chat trying to reuse it).
        self.other.bale_id = ""
        response = self.post_update(private_update("/start " + self.raw, chat_id=888000111))
        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.bale_id, "777000999")

    def test_group_chat_is_ignored(self):
        update = {"message": {"chat": {"id": -100123, "type": "group"}, "text": "/start " + self.raw}}
        response = self.post_update(update)
        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.bale_id, "")

    def test_non_start_messages_are_ignored(self):
        for text in ("سلام", "/help", "/start", ""):
            response = self.post_update(private_update(text, chat_id=777000997))
            self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.bale_id, "")

    def test_expired_token_is_rejected(self):
        m.BaleLinkToken.objects.filter(user=self.user).update(
            expires_at=timezone.now() - timedelta(seconds=1))
        response = self.post_update(private_update("/start " + self.raw, chat_id=777000996))
        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.bale_id, "")

    def test_unknown_token_is_ignored(self):
        response = self.post_update(private_update("/start totally-unknown-token", chat_id=777000995))
        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.bale_id, "")

    def test_linking_detaches_the_previous_owner_of_the_chat(self):
        self.other.bale_id = "777000994"
        self.other.save(update_fields=["bale_id"])
        self.post_update(private_update("/start " + self.raw, chat_id=777000994))
        self.user.refresh_from_db()
        self.other.refresh_from_db()
        self.assertEqual(self.user.bale_id, "777000994")
        self.assertEqual(self.other.bale_id, "")

    def test_oversized_body_is_413(self):
        big = json.dumps(private_update("/start " + self.raw)).ljust(70 * 1024, " ")
        response = self.client.post(UPDATE_URL, data=big, content_type="application/json",
                                    CONTENT_LENGTH=str(len(big)))
        self.assertEqual(response.status_code, 413)
        self.user.refresh_from_db()
        self.assertEqual(self.user.bale_id, "")

    def test_malformed_json_is_400(self):
        response = self.client.post(UPDATE_URL, data="{not json", content_type="application/json")
        self.assertEqual(response.status_code, 400)

    def test_webhook_is_not_throttled_and_needs_no_session(self):
        updates = [private_update("ping", chat_id=900000000 + i) for i in range(35)]
        for update in updates:
            response = self.post_update(update)
            self.assertEqual(response.status_code, 200)


@override_settings(BALE_WEBHOOK_SECRET=SECRET, BALE_BOT_USERNAME="testbot")
class BaleRolesNoLongerEditChatIdTests(TestCase):
    def setUp(self):
        self.admin = m.User.objects.create_user("90002", "Test-only$Password83", name="ادمین", is_admin=True)
        self.member = m.User.objects.create_user("27127", "Test-only$Password83", name="عضو", bale_id="111222333")
        self.client.force_login(self.admin)

    def put_roles(self, payload):
        return self.client.put(f"/api/admin/members/{self.member.code}/roles/",
                               data=json.dumps(payload), content_type="application/json")

    def base_payload(self, **extra):
        payload = {"is_coach": False, "is_admin": False, "is_ring_leader": False,
                   "is_workgroup_manager": False, "is_concerned_member": False,
                   "ring": "الف", "team": "آموزش"}
        payload.update(extra)
        return payload

    def test_roles_accepts_normal_fields_without_bale_id(self):
        response = self.put_roles(self.base_payload())
        self.assertEqual(response.status_code, 200)
        self.member.refresh_from_db()
        self.assertEqual(self.member.bale_id, "111222333")  # untouched

    def test_roles_rejects_explicit_bale_id_field(self):
        response = self.put_roles(self.base_payload(bale_id="999999999"))
        self.assertEqual(response.status_code, 400)
        self.member.refresh_from_db()
        self.assertEqual(self.member.bale_id, "111222333")

    def test_duplicate_bale_id_is_rejected_by_the_database(self):
        other = m.User.objects.create_user("27128", "Test-only$Password83", name="دیگری")
        other.bale_id = "111222333"
        with self.assertRaises(Exception):
            other.save(update_fields=["bale_id"])


class BaleLinkPreflightCommandTests(TestCase):
    def test_reports_duplicates_and_fails(self):
        from django.core.management import call_command
        from django.core.management.base import CommandError
        from django.db import connection
        from io import StringIO

        # Preflight exists for databases that predate the uniqueness constraint;
        # drop the index here to reproduce that pre-migration state.
        with connection.cursor() as cursor:
            cursor.execute("DROP INDEX IF EXISTS one_user_per_bale_id")
        m.User.objects.create_user("27127", "Test-only$Password83", name="الف", bale_id="123")
        second = m.User.objects.create_user("27128", "Test-only$Password83", name="ب")
        m.User.objects.filter(pk=second.pk).update(bale_id="123")
        out = StringIO()
        with self.assertRaises(CommandError):
            call_command("bale_link_preflight", stdout=out)
        self.assertIn('"duplicate_count": 1', out.getvalue())

    def test_clean_database_passes(self):
        from django.core.management import call_command
        from io import StringIO

        m.User.objects.create_user("27127", "Test-only$Password83", name="الف", bale_id="123")
        m.User.objects.create_user("27128", "Test-only$Password83", name="ب", bale_id="not-digits")
        out = StringIO()
        call_command("bale_link_preflight", stdout=out)
        self.assertIn('"duplicate_count": 0', out.getvalue())
        self.assertIn('"invalid_count": 1', out.getvalue())


class BaleWebhookCommandTests(TestCase):
    ENV = dict(BALE_WEBHOOK_SECRET=SECRET, BALE_BOT_TOKEN="bot-token-value", BALE_BOT_USERNAME="testbot")

    def run_command(self, *args, api_result=(True, {"ok": True, "result": True})):
        from django.core.management import call_command
        from io import StringIO

        out = StringIO()
        with override_settings(**self.ENV):
            with patch("core.bale.call_api", return_value=api_result) as api:
                call_command("bale_webhook", *args, stdout=out)
        return out.getvalue(), api

    def test_register_never_prints_the_secret(self):
        printed, api = self.run_command("register", "--url", "https://example.com",
                                        api_result=(True, {"ok": True, "result": {}}))
        payload = api.call_args
        self.assertEqual(payload[0][0], "setWebhook")
        self.assertEqual(payload[0][1]["url"],
                         f"https://example.com/api/bale/webhook/{SECRET}/")
        self.assertNotIn(SECRET, printed)
        self.assertIn("***", printed)
        self.assertNotIn("bot-token-value", printed)

    def test_register_accepts_boolean_result(self):
        # Bale answers setWebhook with result: true; this used to crash.
        printed, _ = self.run_command("register", "--url", "https://example.com")
        self.assertIn('"action": "register"', printed)
        self.assertIn('"ok": true', printed)
        self.assertNotIn(SECRET, printed)

    def test_register_reports_pending_count_from_dict_result(self):
        printed, _ = self.run_command("register", "--url", "https://example.com",
                                      api_result=(True, {"ok": True, "result": {"pending_update_count": 3}}))
        self.assertIn('"pending_update_count": 3', printed)

    def test_register_reports_success_without_any_result_payload(self):
        printed, _ = self.run_command("register", "--url", "https://example.com",
                                      api_result=(True, {"ok": True}))
        self.assertIn('"action": "register"', printed)
        self.assertIn('"pending_update_count": null', printed)

    def test_register_api_error_raises_and_prints_nothing_secret(self):
        from django.core.management import call_command
        from django.core.management.base import CommandError
        from io import StringIO

        out = StringIO()
        with override_settings(**self.ENV):
            with patch("core.bale.call_api", return_value=(False, {"error": "bad token"})):
                with self.assertRaises(CommandError):
                    call_command("bale_webhook", "register", "--url", "https://example.com", stdout=out)
        self.assertNotIn(SECRET, out.getvalue())

    def test_status_reads_real_webhook_info(self):
        printed, api = self.run_command(
            "status",
            api_result=(True, {"ok": True, "result": {
                "url": f"https://example.com/api/bale/webhook/{SECRET}/",
                "pending_update_count": 7, "last_error_date": 1700000000,
                "last_error_message": "connection refused",
            }}),
        )
        self.assertEqual(api.call_args[0][0], "getWebhookInfo")
        self.assertIn('"pending_update_count": 7', printed)
        self.assertIn('"last_error_date": 1700000000', printed)
        self.assertIn('"last_error_message": "connection refused"', printed)
        self.assertIn("https://example.com/api/bale/webhook/***/", printed)
        self.assertNotIn(SECRET, printed)

    def test_status_tolerates_boolean_result(self):
        printed, _ = self.run_command("status", api_result=(True, {"ok": True, "result": True}))
        self.assertIn('"action": "status"', printed)
        self.assertIn('"url": ""', printed)

    def test_status_never_prints_a_full_url_when_secret_is_unset(self):
        from django.core.management import call_command
        from io import StringIO

        out = StringIO()
        with override_settings(BALE_WEBHOOK_SECRET="", BALE_BOT_TOKEN="bot-token-value"):
            with patch("core.bale.call_api", return_value=(True, {"ok": True, "result": {
                    "url": "https://example.com/api/bale/webhook/legacy-secret-value/"}})):
                call_command("bale_webhook", "status", stdout=out)
        printed = out.getvalue()
        self.assertNotIn("legacy-secret-value", printed)
        self.assertIn("https://example.com/api/bale/webhook/***/", printed)

    def test_status_api_error_raises(self):
        from django.core.management import call_command
        from django.core.management.base import CommandError

        with override_settings(**self.ENV):
            with patch("core.bale.call_api", return_value=(False, {"error": "unreachable"})):
                with self.assertRaises(CommandError):
                    call_command("bale_webhook", "status")

    def test_verify_matches_registered_url(self):
        printed, _ = self.run_command(
            "verify", "--url", "https://example.com",
            api_result=(True, {"ok": True, "result": {
                "url": f"https://example.com/api/bale/webhook/{SECRET}/"}}),
        )
        self.assertIn('"ok": true', printed)
        self.assertNotIn(SECRET, printed)

    def test_verify_rejects_a_different_registered_url(self):
        from django.core.management import call_command
        from django.core.management.base import CommandError
        from io import StringIO

        out = StringIO()
        with override_settings(**self.ENV):
            with patch("core.bale.call_api", return_value=(True, {"ok": True, "result": {
                    "url": "https://other.example.com/api/bale/webhook/other-secret-value/"}})):
                with self.assertRaises(CommandError):
                    call_command("bale_webhook", "verify", "--url", "https://example.com", stdout=out)
        printed = out.getvalue()
        self.assertNotIn("other-secret-value", printed)
        self.assertIn("https://other.example.com/api/bale/webhook/***/", printed)

    def test_remove_accepts_boolean_result(self):
        printed, api = self.run_command("remove", api_result=(True, {"ok": True, "result": True}))
        self.assertEqual(api.call_args[0][0], "deleteWebhook")
        self.assertIn('"action": "remove"', printed)

    def test_missing_token_fails_cleanly(self):
        from django.core.management import call_command
        from django.core.management.base import CommandError

        with override_settings(BALE_BOT_TOKEN=""):
            with self.assertRaises(CommandError):
                call_command("bale_webhook", "status")
