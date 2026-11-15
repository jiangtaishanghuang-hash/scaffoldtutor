from __future__ import annotations

import hashlib
import hmac
import json
import logging
import sqlite3
import time

import pytest

from api import db as api_db
from api.auth import config as auth_config
from api.auth import store
from api.auth import tokens
from api.auth.errors import ApiError
from api.auth.models import Principal, Role
from api.auth.password import burn_equivalent, hash_password, verify_password
from api.auth.scope import class_scope, turn_scope
from api.auth.seed import seed_demo_data
from tests.conftest import SECRET, SEED_PASSWORD


def _make_token(payload: object, secret: str = SECRET) -> str:
    payload_b64 = tokens._encode(
        json.dumps(
            payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True
        ).encode("utf-8")
    )
    signing_input = f"v1.{payload_b64}"
    key = hashlib.sha256(b"st_session_v1:" + secret.encode("utf-8")).digest()
    signature = hmac.new(
        key, signing_input.encode("ascii"), hashlib.sha256
    ).digest()
    return f"{signing_input}.{tokens._encode(signature)}"


def _valid_payload() -> dict[str, object]:
    now = int(time.time())
    return {"uid": "usr-s11", "iat": now, "exp": now + 300, "ep": 0}


def test_password_hash_format_and_verification() -> None:
    digest = hash_password("pw-123")

    assert digest.startswith("scrypt$16384$8$1$")
    assert verify_password("pw-123", digest) is True
    assert verify_password("wrong", digest) is False
    assert "pw-123" not in digest


def test_password_random_salt_produces_distinct_digests() -> None:
    first = hash_password("pw-123")
    second = hash_password("pw-123")

    assert first != second
    assert verify_password("pw-123", first)
    assert verify_password("pw-123", second)


@pytest.mark.parametrize(
    "digest",
    [
        "",
        "garbage",
        "scrypt$16384$8$1$only-five",
        "bcrypt$16384$8$1$c2FsdA$a2V5",
        "scrypt$notint$8$1$c2FsdA$a2V5",
        "scrypt$16384$8$1$@@@$a2V5",
        "scrypt$16384$8$1$c2FsdA$@@@",
        "scrypt$999999$8$1$c2FsdA$a2V5",
        "scrypt$16384$0$1$c2FsdA$a2V5",
    ],
)
def test_password_rejects_malformed_digest(digest: str) -> None:
    assert verify_password("pw-123", digest) is False


def test_burn_equivalent_is_safe_for_unknown_user() -> None:
    burn_equivalent("any-password")


def test_tokens_issue_and_verify_roundtrip(auth_env) -> None:
    token = tokens.issue_session_token("usr-s11", 3, now=1000, ttl=300)
    claims = tokens.verify_session_token(token, now=1100)

    assert claims is not None
    assert claims.uid == "usr-s11"
    assert claims.ep == 3
    assert claims.iat == 1000
    assert claims.exp == 1300


def test_tokens_reject_tampered_signature(auth_env) -> None:
    token = tokens.issue_session_token("usr-s11", 0, now=1000, ttl=300)
    replacement = "A" if token[-1] != "A" else "B"

    assert (
        tokens.verify_session_token(token[:-1] + replacement, now=1000) is None
    )


@pytest.mark.parametrize(
    "token",
    ["", "v2.aaa.bbb", "v1.aaa", "v1.aaa.bbb.ccc", "v1.@@@.@@@"],
)
def test_tokens_reject_malformed_shapes(auth_env, token: str) -> None:
    assert tokens.verify_session_token(token) is None


def test_tokens_reject_non_object_payload(auth_env) -> None:
    assert tokens.verify_session_token(_make_token(["not", "object"])) is None


@pytest.mark.parametrize(
    "mutate",
    [
        lambda p: {**p, "role": "teacher"},
        lambda p: {k: v for k, v in p.items() if k != "ep"},
    ],
)
def test_tokens_reject_wrong_field_set(auth_env, mutate) -> None:
    payload = mutate(_valid_payload())
    assert tokens.verify_session_token(_make_token(payload)) is None


@pytest.mark.parametrize(
    "payload",
    [
        {"uid": "", "iat": 1000, "exp": 1300, "ep": 0},
        {"uid": "u", "iat": 1000, "exp": 1300, "ep": True},
        {"uid": "u", "iat": True, "exp": 1300, "ep": 0},
        {"uid": "u", "iat": 1000, "exp": 1300, "ep": -1},
        {"uid": 7, "iat": 1000, "exp": 1300, "ep": 0},
    ],
)
def test_tokens_reject_invalid_types(auth_env, payload) -> None:
    assert tokens.verify_session_token(_make_token(payload)) is None


def test_tokens_reject_overlong_token(auth_env) -> None:
    assert tokens.verify_session_token("v1." + "a" * 2000 + ".b") is None


def test_tokens_reject_expired_and_future_tokens(auth_env) -> None:
    expired = tokens.issue_session_token("usr-s11", 0, now=1000, ttl=300)
    future = tokens.issue_session_token("usr-s11", 0, now=5000, ttl=300)

    assert tokens.verify_session_token(expired, now=1361) is None
    assert tokens.verify_session_token(future, now=1000) is None


def test_config_requires_strong_secret(monkeypatch) -> None:
    monkeypatch.delenv("AUTH_COOKIE_SECRET", raising=False)
    with pytest.raises(auth_config.AuthConfigError) as exc_info:
        auth_config.load_auth_config()
    assert "AUTH_COOKIE_SECRET" in str(exc_info.value)

    monkeypatch.setenv("AUTH_COOKIE_SECRET", "x" * 31)
    with pytest.raises(auth_config.AuthConfigError) as exc_info:
        auth_config.load_auth_config()
    assert "x" * 31 not in str(exc_info.value)


@pytest.mark.parametrize("raw", ["299", "604801", "abc", ""])
def test_config_rejects_invalid_ttl(monkeypatch, raw: str) -> None:
    monkeypatch.setenv("AUTH_COOKIE_SECRET", SECRET)
    monkeypatch.setenv("AUTH_SESSION_TTL_SECONDS", raw)
    with pytest.raises(auth_config.AuthConfigError):
        auth_config.load_auth_config()


def test_config_defaults(monkeypatch) -> None:
    monkeypatch.setenv("AUTH_COOKIE_SECRET", SECRET)
    monkeypatch.delenv("AUTH_SESSION_TTL_SECONDS", raising=False)
    monkeypatch.delenv("AUTH_COOKIE_SECURE", raising=False)
    monkeypatch.delenv("AUTH_SEED_ENABLED", raising=False)
    monkeypatch.delenv("AUTH_SEED_PASSWORD", raising=False)

    config = auth_config.load_auth_config()

    assert config.session_ttl_seconds == 28800
    assert config.cookie_secure is False
    assert config.seed_enabled is True
    assert config.seed_password is None


@pytest.mark.parametrize(
    "raw,expected", [("1", True), ("true", True), ("YES", True), ("on", True)]
)
def test_config_truthy_parsing(monkeypatch, raw: str, expected: bool) -> None:
    monkeypatch.setenv("AUTH_COOKIE_SECRET", SECRET)
    monkeypatch.setenv("AUTH_COOKIE_SECURE", raw)
    assert auth_config.load_auth_config().cookie_secure is expected


@pytest.mark.parametrize("raw", ["0", "false", "off", "anything"])
def test_config_falsy_parsing(monkeypatch, raw: str) -> None:
    monkeypatch.setenv("AUTH_COOKIE_SECRET", SECRET)
    monkeypatch.setenv("AUTH_SEED_ENABLED", raw)
    assert auth_config.load_auth_config().seed_enabled is False


def test_scope_student_and_teacher_fragments() -> None:
    student = Principal(
        "usr-s11", "student1", "学生一", Role.STUDENT, "cls-c1", "一班"
    )
    teacher = Principal(
        "usr-t1", "teacher1", "教师一", Role.TEACHER, "cls-c1", "一班"
    )

    student_clause = turn_scope(student)
    teacher_clause = turn_scope(teacher)

    assert student_clause.sql_fragment == "t.student_id = ?"
    assert student_clause.params == ("usr-s11",)
    assert "EXISTS" in teacher_clause.sql_fragment
    assert teacher_clause.params == ("usr-t1",)
    assert class_scope(teacher, "cls-c1").params == ("cls-c1", "usr-t1")


def test_scope_invalid_role_requires_auth() -> None:
    ghost = Principal("u", "u", "u", "ghost", "cls-c1", "一班")  # type: ignore[arg-type]

    with pytest.raises(ApiError) as exc_info:
        turn_scope(ghost)

    assert exc_info.value.status_code == 401
    assert exc_info.value.code == "AUTH_REQUIRED"


def test_scope_class_rejects_student() -> None:
    student = Principal(
        "usr-s11", "student1", "学生一", Role.STUDENT, "cls-c1", "一班"
    )

    with pytest.raises(ApiError) as exc_info:
        class_scope(student, "cls-c1")

    assert exc_info.value.status_code == 403


def test_seed_is_idempotent(auth_env) -> None:
    assert api_db.init_db() is True

    first = seed_demo_data()
    second = seed_demo_data()

    assert first == {"classes": 2, "accounts": 6}
    assert second == {"classes": 0, "accounts": 0}


def test_seed_disabled_returns_zero(auth_env, monkeypatch) -> None:
    assert api_db.init_db() is True
    monkeypatch.setenv("AUTH_SEED_ENABLED", "0")

    assert seed_demo_data() == {"classes": 0, "accounts": 0}


def test_seed_without_password_skips(auth_env, monkeypatch, caplog) -> None:
    assert api_db.init_db() is True
    monkeypatch.delenv("AUTH_SEED_PASSWORD", raising=False)
    caplog.set_level(logging.ERROR, logger="api.auth.seed")

    assert seed_demo_data() == {"classes": 0, "accounts": 0}
    assert "AUTH_SEED_PASSWORD" in caplog.text


def test_seed_digests_are_salted_and_hidden(auth_db) -> None:
    conn = api_db.get_connection()
    try:
        rows = conn.execute(
            "SELECT password_digest FROM accounts ORDER BY user_id"
        ).fetchall()
    finally:
        conn.close()

    digests = [row["password_digest"] for row in rows]
    assert len(digests) == 6
    assert len(set(digests)) == 6
    assert all(item.startswith("scrypt$") for item in digests)
    assert all(SEED_PASSWORD not in item for item in digests)


def test_store_returns_account_and_principal(auth_db) -> None:
    account = store.get_account_by_username("student1")
    principal_row = store.get_principal_row("usr-s11")

    assert account is not None
    assert account.user_id == "usr-s11"
    assert account.role == Role.STUDENT
    assert principal_row is not None
    assert principal_row[1] == "一班"


def test_store_unknown_lookups_are_empty(auth_db) -> None:
    assert store.get_account_by_username("nobody") is None
    assert store.get_principal_row("usr-missing") is None
    assert store.list_students("cls-missing") == []
    assert store.get_class_for_teacher("cls-missing", "usr-t1") is None


def test_store_maps_sqlite_error_to_503(auth_db, monkeypatch) -> None:
    def boom() -> None:
        raise sqlite3.Error("boom")

    monkeypatch.setattr(store, "get_connection", boom)

    with pytest.raises(ApiError) as exc_info:
        store.get_account_by_username("student1")

    assert exc_info.value.status_code == 503
    assert exc_info.value.code == "STORAGE_UNAVAILABLE"


def test_store_bump_session_epoch(auth_db) -> None:
    assert store.bump_session_epoch("usr-s11") == 1
    assert store.bump_session_epoch("usr-s11") == 2
    assert store.bump_session_epoch("usr-missing") == 0


def test_store_table_exists(auth_db) -> None:
    assert store.table_exists("accounts") is True
    assert store.table_exists("missing_table") is False