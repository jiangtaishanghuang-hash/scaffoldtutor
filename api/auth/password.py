from __future__ import annotations

import base64
import hashlib
import hmac
import secrets

ALGORITHM = "scrypt"
SCRYPT_N = 16384
SCRYPT_R = 8
SCRYPT_P = 1
DERIVED_KEY_BYTES = 32
SALT_BYTES = 16
MAX_N = 2**17

_BURN_SALT: bytes | None = None


def _encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _decode(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.b64decode(text + padding, altchars=b"-_", validate=True)


def _derive(password: str, salt: bytes, n: int, r: int, p: int, dklen: int) -> bytes:
    return hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=n,
        r=r,
        p=p,
        dklen=dklen,
    )


def hash_password(password: str, *, salt: bytes | None = None) -> str:
    actual_salt = secrets.token_bytes(SALT_BYTES) if salt is None else salt
    derived = _derive(
        password, actual_salt, SCRYPT_N, SCRYPT_R, SCRYPT_P, DERIVED_KEY_BYTES
    )
    return (
        f"{ALGORITHM}${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}"
        f"${_encode(actual_salt)}${_encode(derived)}"
    )


def verify_password(password: str, digest: str) -> bool:
    try:
        parts = digest.split("$")
        if len(parts) != 6:
            return False
        algorithm, raw_n, raw_r, raw_p, raw_salt, raw_key = parts
        if algorithm != ALGORITHM:
            return False
        n = int(raw_n)
        r = int(raw_r)
        p = int(raw_p)
        if n < 2 or n > MAX_N or n & (n - 1):
            return False
        if not 1 <= r <= 16 or not 1 <= p <= 16:
            return False
        salt = _decode(raw_salt)
        expected = _decode(raw_key)
        if len(salt) != SALT_BYTES or len(expected) != DERIVED_KEY_BYTES:
            return False
        actual = _derive(password, salt, n, r, p, len(expected))
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError, UnicodeError, MemoryError):
        return False


def burn_equivalent(password: str) -> None:
    global _BURN_SALT
    if _BURN_SALT is None:
        _BURN_SALT = secrets.token_bytes(SALT_BYTES)
    _derive(
        password, _BURN_SALT, SCRYPT_N, SCRYPT_R, SCRYPT_P, DERIVED_KEY_BYTES
    )