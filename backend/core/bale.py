"""Thin client for the Bale bot HTTP API (same shape as the legacy bot's api())."""

import logging
import time
from dataclasses import dataclass

import requests
from django.conf import settings

log = logging.getLogger("okhovat.bale")


@dataclass(frozen=True)
class BaleResult:
    ok: bool
    status_code: int | None = None
    error: str = ""
    retryable: bool = False
    blocked: bool = False
    message_id: str = ""


def configured():
    """True only when a token exists and delivery is explicitly enabled."""
    return bool(settings.BALE_ENABLED and settings.BALE_BOT_TOKEN)


def call_api(method, payload=None):
    """One-shot bot-API call for admin commands (webhook register/status/remove).

    Returns ``(ok, data)``. The token and payload values are never logged.
    """
    if not settings.BALE_BOT_TOKEN:
        return False, {"error": "bale_no_token"}
    try:
        response = requests.post(_endpoint() + "/" + method, json=payload or {},
                                 timeout=settings.BALE_TIMEOUT)
    except requests.RequestException as exc:
        log.warning("bale_api network_error method=%s kind=%s", method, type(exc).__name__)
        return False, {"error": "network:" + type(exc).__name__}
    try:
        data = response.json()
    except ValueError:
        data = {}
    if response.status_code == 200 and data.get("ok"):
        return True, data
    description = str(data.get("description") or "")[:200]
    log.warning("bale_api failed method=%s status=%s code=%s desc=%s",
                method, response.status_code, data.get("error_code"), description)
    return False, {"error": description or f"http_{response.status_code}",
                   "error_code": data.get("error_code")}


def _endpoint():
    return settings.BALE_API_BASE.rstrip("/") + "/bot" + settings.BALE_BOT_TOKEN


def send_message(chat_id, text, attempts=None):
    """Deliver one plain-text message, retrying transient failures only.

    Nothing about the token or the message body is written to the log; only the
    HTTP status, Bale error code and a short description are recorded.
    """
    if not configured():
        return BaleResult(False, error="bale_disabled")
    if not chat_id:
        return BaleResult(False, error="missing_chat_id")
    attempts = max(1, int(attempts or settings.BALE_RETRY_ATTEMPTS))
    payload = {"chat_id": chat_id, "text": text}
    last = BaleResult(False, error="bale_unreachable")
    for attempt in range(1, attempts + 1):
        try:
            response = requests.post(_endpoint() + "/sendMessage", json=payload,
                                     timeout=settings.BALE_TIMEOUT)
        except requests.RequestException as exc:
            last = BaleResult(False, error="network:" + type(exc).__name__, retryable=True)
            log.warning("bale_send network_error attempt=%s/%s kind=%s",
                        attempt, attempts, type(exc).__name__)
        else:
            try:
                data = response.json()
            except ValueError:
                data = {}
            if response.status_code == 200 and data.get("ok"):
                message = data.get("result") or {}
                return BaleResult(True, 200, message_id=str(message.get("message_id") or ""))
            description = str(data.get("description") or "")[:200]
            lowered = description.lower()
            blocked = (response.status_code == 403 or "blocked" in lowered
                       or "forbidden" in lowered or "deactivated" in lowered)
            last = BaleResult(False, response.status_code, description or f"http_{response.status_code}",
                              retryable=response.status_code >= 500 or response.status_code == 429,
                              blocked=blocked)
            log.warning("bale_send failed status=%s code=%s desc=%s",
                        response.status_code, data.get("error_code"), description)
            if not last.retryable:
                return last
            retry_after = (data.get("parameters") or {}).get("retry_after") or 0
            if response.status_code == 429 and retry_after:
                time.sleep(min(float(retry_after), 30))
        if attempt < attempts:
            time.sleep(min(2 ** attempt, 8))
    return last
