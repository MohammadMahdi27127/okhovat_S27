"""Account-to-Bale-chat linking via single-use deep-link tokens.

Flow: the site issues a raw token (only its SHA-256 is stored), the member
opens ``https://ble.ir/<bot>?start=<token>`` and sends it in a private chat;
Bale POSTs the Update to the secret webhook path; the token is consumed
atomically and the numeric private ``chat.id`` becomes ``User.bale_id``.

Nothing here sends messages, and the raw token or webhook secret are never
written to the log.
"""

import hashlib
import logging
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from . import models as m
from .bale_reminders import valid_chat_id

log = logging.getLogger("okhovat.bale")

MAX_START_TOKEN_LENGTH = 128


def configured():
    """Linking needs a deep-link username; the webhook also needs its secret."""
    return bool(settings.BALE_BOT_USERNAME)


def webhook_configured():
    return bool(settings.BALE_WEBHOOK_SECRET)


def hash_token(raw):
    return hashlib.sha256(raw.encode()).hexdigest()


def create_link_token(user):
    """Replace any outstanding token for *user* and return the raw token."""
    raw = secrets.token_urlsafe(32)
    expires = timezone.now() + timedelta(seconds=settings.BALE_LINK_TTL_SECONDS)
    with transaction.atomic():
        m.BaleLinkToken.objects.filter(user=user, used_at__isnull=True).delete()
        m.BaleLinkToken.objects.create(user=user, token_hash=hash_token(raw), expires_at=expires)
    return raw


def deep_link(raw):
    return "https://ble.ir/{}?start={}".format(settings.BALE_BOT_USERNAME, raw)


def status_for(user):
    """Safe status payload: never includes the token, its hash, or bale_id."""
    if user.bale_id:
        return {"state": "linked"}
    token = (m.BaleLinkToken.objects
             .filter(user=user, used_at__isnull=True, expires_at__gt=timezone.now())
             .order_by("-created").first())
    if token:
        remaining = int((token.expires_at - timezone.now()).total_seconds())
        return {"state": "pending", "expires_in": max(remaining, 0)}
    return {"state": "unlinked"}


def consume_token(raw, chat_id):
    """Atomically pair a private chat with the token owner; single use.

    Returns the linked ``User`` or ``None`` for unknown, expired, reused or
    malformed tokens. A chat that belonged to another account is detached
    first so the unique constraint on ``bale_id`` always holds.
    """
    if not raw or len(raw) > MAX_START_TOKEN_LENGTH or not valid_chat_id(chat_id):
        return None
    chat_id = str(chat_id).strip()
    with transaction.atomic():
        now = timezone.now()
        token = (m.BaleLinkToken.objects.select_for_update()
                 .filter(token_hash=hash_token(raw), used_at__isnull=True, expires_at__gt=now)
                 .first())
        if token is None:
            return None
        token.used_at = now
        token.save(update_fields=["used_at"])
        m.User.objects.filter(bale_id=chat_id).exclude(pk=token.user_id).update(bale_id="")
        user = token.user
        user.bale_id = chat_id
        user.save(update_fields=["bale_id"])
        return user


def unlink(user):
    """Detach the Bale chat and drop any outstanding proof tokens."""
    with transaction.atomic():
        m.BaleLinkToken.objects.filter(user=user, used_at__isnull=True).delete()
        if user.bale_id:
            user.bale_id = ""
            user.save(update_fields=["bale_id"])


def extract_start_token(text):
    """Return the ``/start`` payload from a message text, or None."""
    parts = (text or "").strip().split()
    if len(parts) < 2:
        return None
    command = parts[0].split("@", 1)[0]
    if command != "/start":
        return None
    return parts[1][:MAX_START_TOKEN_LENGTH]


def handle_update(update):
    """Process one Bale Update; returns the linked User when a link happened.

    Group/superseded/irrelevant updates return None. The webhook always
    answers 200 to Bale regardless of the outcome.
    """
    if not isinstance(update, dict):
        return None
    message = update.get("message")
    if not isinstance(message, dict):
        return None
    chat = message.get("chat")
    if not isinstance(chat, dict) or chat.get("type") != "private":
        return None
    chat_id = chat.get("id")
    if not valid_chat_id(chat_id):
        return None
    token = extract_start_token(message.get("text") or "")
    if not token:
        return None
    user = consume_token(token, chat_id)
    if user is not None:
        log.info("bale_linked code=%s", user.code)
        m.AuditEvent.objects.create(actor=user, action="bale_linked")
    return user
