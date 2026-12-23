"""Load Google service-account credentials from an environment variable or file.

Two sources are supported, in priority order:

1. ``GOOGLE_SERVICE_ACCOUNT_JSON`` — the complete service-account JSON content.
2. ``GOOGLE_APPLICATION_CREDENTIALS`` — legacy path to a mounted JSON file.

Only short, credential-free error codes are ever surfaced; the JSON body, the
private key, and every other secret field are never logged or returned.
"""
import json
import os

JSON_ENV = "GOOGLE_SERVICE_ACCOUNT_JSON"
FILE_ENV = "GOOGLE_APPLICATION_CREDENTIALS"
REQUIRED_FIELDS = ("type", "project_id", "private_key", "client_email", "token_uri")


class GoogleCredentialsError(Exception):
    """Safe configuration error that never carries secret material."""

    def __init__(self, code):
        self.code = code[:80]
        super().__init__(self.code)


def credential_source():
    """Report which source is configured without reading any secret value."""
    if os.getenv(JSON_ENV, "").strip():
        return "json_env"
    if os.getenv(FILE_ENV, "").strip():
        return "file_path"
    return "none"


def load_service_account(scopes):
    """Return service-account credentials for ``scopes``.

    Prefers the ``GOOGLE_SERVICE_ACCOUNT_JSON`` value and never silently falls
    back to the file path when that variable is present but invalid. Raises
    ``GoogleCredentialsError`` with a credential-free code when configuration is
    missing or malformed.
    """
    raw = os.getenv(JSON_ENV, "").strip()
    if raw:
        info = _parse_json(raw)
        return _build(scopes, _from_info, info)
    path = os.getenv(FILE_ENV, "").strip()
    if path:
        return _build(scopes, _from_file, path)
    raise GoogleCredentialsError("google_credentials_missing")


def _parse_json(raw):
    try:
        info = json.loads(raw)
    except ValueError:
        raise GoogleCredentialsError("google_credentials_invalid") from None
    if not isinstance(info, dict):
        raise GoogleCredentialsError("google_credentials_invalid") from None
    if info.get("type") != "service_account" or any(
        not info.get(field) for field in REQUIRED_FIELDS
    ):
        raise GoogleCredentialsError("google_credentials_invalid") from None
    return info


def _from_info(info, scopes):
    from google.oauth2.service_account import Credentials

    return Credentials.from_service_account_info(info, scopes=list(scopes))


def _from_file(path, scopes):
    from google.oauth2.service_account import Credentials

    return Credentials.from_service_account_file(path, scopes=list(scopes))


def _build(scopes, factory, argument):
    try:
        return factory(argument, scopes)
    except Exception as error:
        # Only the exception class is retained: its message may echo input.
        raise GoogleCredentialsError(
            "google_auth_" + type(error).__name__.lower()
        ) from None
