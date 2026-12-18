"""Manage the Bale webhook registration without ever printing the secret.

Actions:
  status   - getWebhookInfo: what Bale currently has registered
  register - setWebhook to this deployment's secret URL (prints it redacted)
  verify   - status plus a match check against the expected URL
  remove   - deleteWebhook

The bot token and the URL secret segment are never written to stdout/stderr.
"""

import json
import re
from urllib.parse import urlsplit

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from core import bale as bale_client
from core import bale_linking as linking

WEBHOOK_PATH = re.compile(r"(/api/bale/webhook/)[^/\s]+")


def result_dict(data):
    """Bale returns ``result: true`` for setWebhook/deleteWebhook and a dict for
    getWebhookInfo; normalize to a dict so callers can always use .get()."""
    result = (data or {}).get("result")
    return result if isinstance(result, dict) else {}


def redact(value):
    """Never show the webhook secret.

    Masks the configured secret wherever it appears and always masks the path
    segment after /api/bale/webhook/ (covers a secret no longer configured).
    When nothing identifies a secret, only the origin is kept.
    """
    value = str(value or "")
    if not value:
        return ""
    secret = settings.BALE_WEBHOOK_SECRET
    if secret:
        value = value.replace(secret, "***")
    value, masked = WEBHOOK_PATH.subn(r"\1***", value)
    if secret or masked:
        return value
    parts = urlsplit(value)
    return f"{parts.scheme}://{parts.netloc}/***" if parts.netloc else "***"


def expected_url(base=None):
    base = (base or "").rstrip("/")
    if not base:
        raise CommandError("Provide the public base URL, e.g. --url https://example.com")
    return f"{base}/api/bale/webhook/{settings.BALE_WEBHOOK_SECRET}/"


class Command(BaseCommand):
    help = "وضعیت، ثبت، بررسی یا حذف webhook ربات بله (بدون نمایش توکن یا راز مسیر)."

    def add_arguments(self, parser):
        parser.add_argument("action", choices=["status", "register", "verify", "remove"])
        parser.add_argument("--url", default="", help="Public base URL (register/verify), e.g. https://example.com")

    def handle(self, *args, **options):
        if not settings.BALE_BOT_TOKEN:
            raise CommandError("BALE_BOT_TOKEN is not configured.")
        action = options["action"]
        if action in ("register", "verify") and not linking.webhook_configured():
            raise CommandError("BALE_WEBHOOK_SECRET is not configured.")

        if action == "status":
            self._status()
        elif action == "register":
            url = expected_url(options["url"])
            ok, data = bale_client.call_api("setWebhook", {"url": url})
            if not ok:
                raise CommandError(f"setWebhook failed: {data.get('error')}")
            # setWebhook's result is usually ``true``; success is reported from
            # this call alone and never depends on a follow-up getWebhookInfo.
            self.stdout.write(json.dumps({
                "ok": True, "action": "register",
                "url": redact(url),
                "pending_update_count": result_dict(data).get("pending_update_count"),
            }, ensure_ascii=False))
        elif action == "verify":
            url = expected_url(options["url"])
            ok, data = self._status()
            result = result_dict(data)
            current = str(result.get("url") or "")
            matches = ok and current.rstrip("/") == url.rstrip("/")
            self.stdout.write(json.dumps({
                "ok": matches, "action": "verify",
                "expected": redact(url),
                "registered": redact(current),
                "pending_update_count": result.get("pending_update_count"),
                "last_error_date": result.get("last_error_date"),
            }, ensure_ascii=False))
            if not matches:
                raise CommandError("Registered webhook URL does not match the expected URL.")
        elif action == "remove":
            ok, data = bale_client.call_api("deleteWebhook")
            if not ok:
                raise CommandError(f"deleteWebhook failed: {data.get('error')}")
            self.stdout.write(json.dumps({"ok": True, "action": "remove"}, ensure_ascii=False))

    def _status(self):
        ok, data = bale_client.call_api("getWebhookInfo")
        if not ok:
            raise CommandError(f"getWebhookInfo failed: {data.get('error')}")
        result = result_dict(data)
        self.stdout.write(json.dumps({
            "ok": True, "action": "status",
            "url": redact(result.get("url")),
            "has_custom_certificate": result.get("has_custom_certificate"),
            "pending_update_count": result.get("pending_update_count"),
            "last_error_date": result.get("last_error_date"),
            "last_error_message": redact(str(result.get("last_error_message") or ""))[:200],
        }, ensure_ascii=False))
        return ok, data
