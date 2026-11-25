from __future__ import annotations

import json
import logging
import sqlite3
import time
from typing import Callable

import pytest
from fastapi import Response
from pydantic import ValidationError
from starlette.requests import Request

from api import db as api_db
from api.auth import store
from api.auth import tokens
from api.auth.dependencies import get_principal, require_student, require_teacher
from api.auth.errors import ApiError, storage_unavailable
from api.auth.models import Principal
from api.auth.password import hash_password
from api.auth.schemas import LoginRequest
from api.routes.auth import login, logout, me
from api.routes.classes import get_class, list_class_students, list_classes
from api.routes.health import health
from api.routes.turns import (
    _fetch_turn_row,
    create_turn,
    get_turn,
    list_turn_events,
)
from api.schemas import TurnCreateRequest

CREATED_AT = "2026-01-01T00:00:00+00:00"
SEED_PASSWORD = "demo-pass-123"


def _request(token: str | None = None) -> Request:
    headers: list[tuple[bytes, bytes]] = []
    if token is not None:
        headers.append((b"cookie", f"st_session={token}".encode("latin-1")))
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": "/",
        "raw_path": b"/",
        "query_string": b"",
        "headers": headers,
        "client": ("test", 1),
        "server": ("test", 80),
    }
    return Request(scope)


def _principal(token: str) -> Principal:
    return get_principal(_request(token))


def _token_from(response: Response) -> str:
    header = response.headers["set-cookie"]
    return header.split(";", 1)[0].split("=", 1)[1]


def _login(
    username: str, password: str = SEED_PASSWORD
) -> tuple[Response, str]:
    response = Response()
    login(LoginRequest(username=username, password=password), response)
    return response, _token_from(response)


def _error(call: Callable[..., object], *args: object) -> ApiError:
    with pytest.raises(ApiError) as exc_info:
        call(*args)
    return exc_info.value


def _same_error(first: ApiError, second: ApiError) -> None:
    assert first.status_code == second.status_code
    assert first.code == second.code
    assert first.message == second.message


def _insert_account(
    user_id: str,
    username: str,
    display_name: str,
    role: str,
    class_id: str,
    password: str,
) -> None:
    conn = api_db.get_connection()
    try:
        with conn:
            conn.execute(
                "INSERT INTO accounts "
                "(user_id, username, display_name, role, class_id, "
                "password_digest, session_epoch, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, 0, ?)",
                (
                    user_id,
                    username,
                    display_name,
                    role,
                    class_id,
                    hash_password(password),
                    CREATED_AT,
                ),
            )
    finally:
        conn.close()


def _insert_class(class_id: str, name: str, teacher_id: str) -> None:
    conn = api_db.get_connection()
    try:
        with conn:
            conn.execute(
                "INSERT INTO classes (class_id, name, teacher_id, created_at) "
                "VALUES (?, ?, ?, ?)",
                (class_id, name, teacher_id, CREATED_AT),
            )
    finally:
        conn.close()


def _insert_turn(turn_id: str, student_id: str) -> None:
    conn = api_db.get_connection()
    try:
        with conn:
            conn.execute(
                "INSERT INTO turns "
                "(turn_id, student_id, topic, status, seq, created_at, updated_at) "
                "VALUES (?, ?, ?, 'DRAFT', 0, ?, ?)",
                (turn_id, student_id, "历史回合", CREATED_AT, CREATED_AT),
            )
    finally:
        conn.close()


def _turn_count() -> int:
    conn = api_db.get_connection()
    try:
        return int(conn.execute("SELECT COUNT(*) FROM turns").fetchone()[0])
    finally:
        conn.close()


def _create_turn(principal: Principal | None) -> str:
    response = create_turn(
        TurnCreateRequest(student_id="usr-s11", topic="二次函数"), principal, Response()
    )
    return response.turn_id


def test_health_stays_anonymous(auth_db) -> None:
    assert health().status == "ok"


def _login_body(username: str) -> dict[str, object]:
    response = Response()
    result = login(
        LoginRequest(username=username, password=SEED_PASSWORD), response
    )
    return result.user.model_dump()


def test_login_success_sets_hardened_cookie(auth_db) -> None:
    response, _ = _login("student1")
    user = _login_body("student1")

    assert set(user) == {
        "user_id",
        "username",
        "display_name",
        "role",
        "class_id",
        "class_name",
    }
    assert user["role"] == "student"
    cookie = response.headers["set-cookie"].lower()
    assert "st_session=" in cookie
    assert "httponly" in cookie
    assert "samesite=lax" in cookie
    assert "path=/" in cookie
    assert "max-age=28800" in cookie



def test_login_failures_are_indistinguishable(auth_db) -> None:
    wrong = _error(
        login,
        LoginRequest(username="student1", password="wrong-password"),
        Response(),
    )
    unknown = _error(
        login,
        LoginRequest(username="nobody", password="wrong-password"),
        Response(),
    )

    assert wrong.status_code == unknown.status_code == 401
    assert wrong.code == unknown.code == "AUTH_INVALID_CREDENTIALS"
    assert wrong.message == unknown.message


def test_login_rejects_invalid_payload(auth_db) -> None:
    with pytest.raises(ValidationError):
        LoginRequest(username="a", password="")


def test_login_marks_cookie_secure_when_configured(
    auth_db, monkeypatch
) -> None:
    monkeypatch.setenv("AUTH_COOKIE_SECURE", "1")

    response, _ = _login("student1")

    assert "secure" in response.headers["set-cookie"].lower()


def test_me_returns_current_user(auth_db) -> None:
    _, token = _login("student1")

    result = me(_principal(token))

    assert result.user.user_id == "usr-s11"
    assert result.user.class_name == "一班"


def test_me_requires_authentication(auth_db) -> None:
    error = _error(get_principal, _request())

    assert error.status_code == 401
    assert error.code == "AUTH_REQUIRED"


def test_tampered_cookie_is_rejected(auth_db) -> None:
    _, token = _login("student1")
    version, payload, signature = token.split(".")
    # 只改签名的最后一个 base64 字符不可靠：43 字符编码 32 字节时，末字符
    # 的低位属于填充位，会被 b64decode 忽略，约 1/16 的概率"改了但没变"。
    # 这里改 payload 首字符，解码字节必然变化，签名必然不匹配。
    flipped = ("A" if payload[0] != "A" else "B") + payload[1:]

    error = _error(
        get_principal, _request(f"{version}.{flipped}.{signature}")
    )

    assert error.status_code == 401


def test_expired_cookie_is_rejected(auth_db) -> None:
    now = int(time.time())
    token = tokens.issue_session_token(
        "usr-s11", 0, now=now - 1000, ttl=300
    )

    error = _error(get_principal, _request(token))

    assert error.status_code == 401


def test_logout_invalidates_old_cookie(auth_db) -> None:
    _, token = _login("student1")
    assert me(_principal(token)).user.user_id == "usr-s11"

    response = Response()
    result = logout(_request(token), response)

    assert result.ok is True
    assert "max-age=0" in response.headers["set-cookie"].lower()
    assert _error(get_principal, _request(token)).status_code == 401


def test_logout_without_session_is_noop(auth_db) -> None:
    response = Response()

    result = logout(_request(), response)

    assert result.ok is True
    assert "max-age=0" in response.headers["set-cookie"].lower()


def test_teacher_lists_only_own_class(auth_db) -> None:
    _, token = _login("teacher1")

    result = list_classes(_principal(token))

    assert [item.model_dump() for item in result.classes] == [
        {"class_id": "cls-c1", "name": "一班"}
    ]


def test_teacher_reads_own_class_detail(auth_db) -> None:
    _, token = _login("teacher1")

    result = get_class("cls-c1", _principal(token))

    body = result.model_dump(by_alias=True)["class"]
    assert body["class_id"] == "cls-c1"
    assert body["teacher_id"] == "usr-t1"


def test_teacher_other_class_and_missing_are_indistinguishable(auth_db) -> None:
    _, token = _login("teacher1")
    principal = _principal(token)

    other = _error(get_class, "cls-c2", principal)
    missing = _error(get_class, "cls-missing", principal)

    _same_error(other, missing)
    assert other.status_code == 404
    assert other.code == "CLASS_NOT_FOUND"


def test_teacher_reads_own_class_students(auth_db) -> None:
    _, token = _login("teacher1")

    result = list_class_students("cls-c1", _principal(token))

    students = [item.model_dump() for item in result.students]
    assert len(students) == 2
    assert set(students[0]) == {"user_id", "username", "display_name"}


def test_teacher_other_class_students_is_not_found(auth_db) -> None:
    _, token = _login("teacher1")

    error = _error(list_class_students, "cls-c2", _principal(token))

    assert error.status_code == 404
    assert error.code == "CLASS_NOT_FOUND"


def test_student_cannot_use_class_endpoints(auth_db) -> None:
    _, token = _login("student1")
    principal = _principal(token)

    error = _error(require_teacher, principal)

    assert error.status_code == 403
    assert error.code == "ROLE_FORBIDDEN"


def test_class_endpoints_require_authentication(auth_db) -> None:
    assert _error(get_principal, _request()).status_code == 401


def test_teacher_without_owned_class_gets_empty_list(auth_db) -> None:
    _insert_account(
        "usr-t9", "teacher9", "教师九", "teacher", "cls-c1", "teacher-pass"
    )
    _, token = _login("teacher9", "teacher-pass")
    principal = _principal(token)

    listed = list_classes(principal)

    assert listed.classes == []
    assert _error(get_class, "cls-c1", principal).status_code == 404


def test_class_without_students_returns_empty_list(auth_db) -> None:
    _insert_class("cls-empty", "空班", "usr-t8")
    _insert_account(
        "usr-t8", "teacher8", "教师八", "teacher", "cls-empty", "teacher-pass"
    )
    _, token = _login("teacher8", "teacher-pass")
    principal = _principal(token)

    listed = list_class_students("cls-empty", principal)
    detail = get_class("cls-empty", principal)

    assert listed.students == []
    assert detail.model_dump(by_alias=True)["class"]["class_id"] == "cls-empty"


def test_student_creates_own_turn(auth_db) -> None:
    _, token = _login("student1")

    turn_id = _create_turn(_principal(token))

    assert turn_id


def test_teacher_cannot_create_turn(auth_db) -> None:
    _, token = _login("teacher1")

    error = _error(require_student, _principal(token))

    assert error.status_code == 403
    assert error.code == "ROLE_FORBIDDEN"


def test_anonymous_cannot_create_or_read_turn(auth_db) -> None:
    assert _error(get_principal, _request()).status_code == 401



def test_student_identity_mismatch_is_422_and_writes_nothing(auth_db) -> None:
    _, token = _login("student1")
    before = _turn_count()

    error = _error(
        create_turn,
        TurnCreateRequest(student_id="usr-s12", topic="二次函数"),
        _principal(token),
        Response(),
    )

    assert error.status_code == 422
    assert error.code == "VALIDATION_ERROR"
    assert _turn_count() == before


def test_student_reads_own_turn(auth_db) -> None:
    _, token = _login("student1")
    principal = _principal(token)
    turn_id = _create_turn(principal)

    result = get_turn(turn_id, principal)

    assert result.turn.id == turn_id


def test_student_peer_and_missing_turn_are_indistinguishable(auth_db) -> None:
    _, owner_token = _login("student1")
    owner = _principal(owner_token)
    turn_id = _create_turn(owner)

    _, peer_token = _login("student2")
    peer = _principal(peer_token)

    denied = _error(get_turn, turn_id, peer)
    missing = _error(get_turn, "missing", peer)

    _same_error(denied, missing)
    assert denied.code == "TURN_NOT_FOUND"


def test_teacher_reads_class_turn_and_other_class_is_hidden(auth_db) -> None:
    _, student_token = _login("student1")
    turn_id = _create_turn(_principal(student_token))

    _, teacher1_token = _login("teacher1")
    teacher1 = _principal(teacher1_token)
    _, teacher2_token = _login("teacher2")
    teacher2 = _principal(teacher2_token)

    own = get_turn(turn_id, teacher1)
    other = _error(get_turn, turn_id, teacher2)
    missing = _error(get_turn, "missing", teacher2)

    assert own.turn.id == turn_id
    _same_error(other, missing)


def test_events_respect_scope(auth_db) -> None:
    _, owner_token = _login("student1")
    owner = _principal(owner_token)
    turn_id = _create_turn(owner)

    _, peer_token = _login("student2")
    peer = _principal(peer_token)

    own = list_turn_events(turn_id, owner, 0)
    denied = _error(list_turn_events, turn_id, peer, 0)

    own_events = json.loads(own.body)["items"]
    assert [item["type"] for item in own_events] == ["TURN_CREATED"]
    assert own_events[0]["seq"] == 1
    assert own.headers["cache-control"] == "no-store"
    assert denied.status_code == 404


def test_stream_scope_is_decided_before_streaming(auth_db) -> None:
    _, owner_token = _login("student1")
    owner = _principal(owner_token)
    turn_id = _create_turn(owner)

    _, peer_token = _login("student2")
    peer = _principal(peer_token)

    assert _fetch_turn_row(turn_id, owner) is not None
    assert _fetch_turn_row(turn_id, peer) is None


def test_historical_turn_without_account_is_404_for_teacher(auth_db) -> None:
    _insert_turn("turn-legacy", "stu-001")
    _, token = _login("teacher1")

    error = _error(get_turn, "turn-legacy", _principal(token))

    assert error.status_code == 404


def test_scope_denied_is_logged(auth_db, caplog) -> None:
    _, owner_token = _login("student1")
    turn_id = _create_turn(_principal(owner_token))
    _, peer_token = _login("student2")
    caplog.set_level(logging.INFO, logger="api.auth.audit")

    _error(get_turn, turn_id, _principal(peer_token))

    assert "scope_denied" in caplog.text


def test_login_failure_log_hides_password(auth_db, caplog) -> None:
    caplog.set_level(logging.INFO, logger="api.auth.audit")

    _error(
        login,
        LoginRequest(username="student1", password="secret-value-xyz"),
        Response(),
    )

    assert "secret-value-xyz" not in caplog.text


def test_login_storage_failure_returns_503_without_cookie(
    auth_db, monkeypatch
) -> None:
    def boom(username: str):
        raise storage_unavailable()

    monkeypatch.setattr(store, "get_account_by_username", boom)
    response = Response()

    error = _error(
        login,
        LoginRequest(username="student1", password=SEED_PASSWORD),
        response,
    )

    assert error.status_code == 503
    assert response.headers.get("set-cookie") is None


def test_me_storage_failure_returns_503(auth_db, monkeypatch) -> None:
    _, token = _login("student1")

    def boom(user_id: str):
        raise storage_unavailable()

    monkeypatch.setattr(store, "get_principal_row", boom)

    assert _error(get_principal, _request(token)).status_code == 503


def test_logout_storage_failure_clears_cookie(auth_db, monkeypatch) -> None:
    _, token = _login("student1")

    def boom(user_id: str) -> int:
        raise storage_unavailable()

    monkeypatch.setattr(store, "bump_session_epoch", boom)

    result = logout(_request(token), Response())

    assert result.status_code == 503
    assert "max-age=0" in result.headers["set-cookie"].lower()


def test_turn_read_storage_failure_returns_503(auth_db, monkeypatch) -> None:
    _, token = _login("student1")
    principal = _principal(token)
    turn_id = _create_turn(principal)

    def boom():
        raise sqlite3.Error("boom")

    monkeypatch.setattr("api.routes.turns.get_connection", boom)

    assert _error(get_turn, turn_id, principal).status_code == 503


def test_error_bodies_do_not_leak_scope_hints(auth_db) -> None:
    _, owner_token = _login("student1")
    turn_id = _create_turn(_principal(owner_token))
    _, peer_token = _login("student2")
    _, teacher_token = _login("teacher1")

    errors = [
        _error(get_principal, _request()),
        _error(get_turn, turn_id, _principal(peer_token)),
        _error(require_teacher, _principal(owner_token)),
        _error(get_class, "cls-c2", _principal(teacher_token)),
    ]
    forbidden = ["denied", "forbidden", "no permission", "无权访问", "不属于该班级"]
    for error in errors:
        lowered = error.message.lower()
        for word in forbidden:
            assert word not in lowered


def test_session_epoch_bump_invalidates_cookie(auth_db) -> None:
    _, token = _login("student1")
    assert me(_principal(token)).user.user_id == "usr-s11"

    store.bump_session_epoch("usr-s11")

    assert _error(get_principal, _request(token)).status_code == 401


def test_expired_token_is_old_by_construction(auth_env) -> None:
    now = int(time.time())
    token = tokens.issue_session_token(
        "usr-s11", 0, now=now - 1000, ttl=300
    )

    assert tokens.verify_session_token(token, now=now) is None