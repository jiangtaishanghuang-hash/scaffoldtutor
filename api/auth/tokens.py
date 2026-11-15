from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time

from api.auth.config import AuthConfigError, load_auth_config
from api.auth.models import SessionClaims

SESSION_COOKIE_NAME = "st_session"
TOKEN_VERSION = "v1"
MAX_TOKEN_LENGTH = 1024
CLOCK_SKEW_SECONDS = 60
MAX_UID_LENGTH = 64
PAYLOAD_FIELDS = {"uid", "iat", "exp", "ep"}


def _encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _decode(text: str) -> bytes | None:
    if not text:
        return None
    padding = "=" * (-len(text) % 4)
    try:
        return base64.b64decode(text + padding, altchars=b"-_", validate=True)
    except (ValueError, TypeError):
        return None


def _signing_key(secret: str) -> bytes:
    return hashlib.sha256(b"st_session_v1:" + secret.encode("utf-8")).digest()


def issue_session_token(
    user_id: str,
    session_epoch: int,
    *,
    now: int | None = None,
    ttl: int | None = None,
) -> str:
    config = load_auth_config()
    issued_at = int(time.time()) if now is None else int(now)
    lifetime = config.session_ttl_seconds if ttl is None else int(ttl)
    payload = {
        "uid": user_id,
        "iat": issued_at,
        "exp": issued_at + lifetime,
        "ep": int(session_epoch),
    }
    payload_b64 = _encode(
        json.dumps(
            payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True
        ).encode("utf-8")
    )
    signing_input = f"{TOKEN_VERSION}.{payload_b64}"
    signature = hmac.new(
        _signing_key(config.cookie_secret),
        signing_input.encode("ascii"),
        hashlib.sha256,
    ).digest()
    return f"{signing_input}.{_encode(signature)}"


def verify_session_token(
    token: str, *, now: int | None = None
) -> SessionClaims | None:
    if not isinstance(token, str) or not token or len(token) > MAX_TOKEN_LENGTH:
        return None

    parts = token.split(".")
    if len(parts) != 3 or parts[0] != TOKEN_VERSION:
        return None

    payload_bytes = _decode(parts[1])
    signature = _decode(parts[2])
    if payload_bytes is None or signature is None:
        return None

    try:
        config = load_auth_config()
    except AuthConfigError:
        return None

    expected = hmac.new(
        _signing_key(config.cookie_secret),
        f"{TOKEN_VERSION}.{parts[1]}".encode("ascii"),
        hashlib.sha256,
    ).digest()
    if not hmac.compare_digest(signature, expected):
        return None

    try:
        payload = json.loads(payload_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None

    if not isinstance(payload, dict) or set(payload) != PAYLOAD_FIELDS:
        return None

    uid = payload["uid"]
    iat = payload["iat"]
    exp = payload["exp"]
    ep = payload["ep"]

    if not isinstance(uid, str) or not uid or len(uid) > MAX_UID_LENGTH:
        return None
    for value in (iat, exp, ep):
        if isinstance(value, bool) or not isinstance(value, int):
            return None
    if ep < 0 or iat < 0 or exp < 0:
        return None

    current = int(time.time()) if now is None else int(now)
    if iat > current + CLOCK_SKEW_SECONDS:
        return None
    if current > exp + CLOCK_SKEW_SECONDS:
        return None

    return SessionClaims(uid=uid, iat=iat, exp=exp, ep=ep)