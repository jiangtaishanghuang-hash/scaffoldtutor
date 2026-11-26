"""T-10：只读推演接口（GET /api/turns/{turn_id}/replay）的行为契约。

用例直接调用路由函数（避免起 HTTP 服务），只有 401 用 TestClient 走真实依赖链。
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from typing import Any, Callable

import pytest
from fastapi import Response
from fastapi.testclient import TestClient
from starlette.requests import Request

from api import db as api_db
from api.auth.dependencies import get_principal
from api.auth.models import Principal
from api.auth.schemas import LoginRequest
from api.errors import ApiError
from api.main import app
from api.routes.auth import login
from api.routes.turns import replay_turn
from scheduler import replay as replay_domain

CREATED_AT = "2026-01-01T00:00:00+00:00"
SEED_PASSWORD = "demo-pass-123"

TURN_INSERT = (
    "INSERT INTO turns (turn_id, student_id, topic, status, seq, "
    "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)"
)
EVENT_INSERT = (
    "INSERT INTO events (event_id, turn_id, type, payload, seq, created_at) "
    "VALUES (?, ?, ?, ?, ?, ?)"
)

FULL_CHAIN: list[tuple[str, dict[str, Any]]] = [
    ("TURN_CREATED", {"student_id": "usr-s11", "topic": "回放回合"}),
    (
        "PLAN_VALIDATED",
        {
            "plan_id": "plan-1",
            "plan_version": 1,
            "nodes": [
                {"node_id": "n1", "node_ref": "K1", "title": "认识变量"},
                {"node_id": "n2", "node_ref": "K2", "title": "用变量"},
            ],
            "dependencies": [{"from_node": "n1", "to_node": "n2"}],
        },
    ),
    ("STEP_STARTED", {"order_no": 1}),
    ("STEP_COMPLETED", {"order_no": 1, "has_next": True, "next_order_no": 2}),
    ("STEP_COMPLETED", {"order_no": 2, "has_next": False}),
]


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


def _token_from(response: Response) -> str:
    header = response.headers["set-cookie"]
    return header.split(";", 1)[0].split("=", 1)[1]


def _login(username: str) -> str:
    response = Response()
    login(LoginRequest(username=username, password=SEED_PASSWORD), response)
    return _token_from(response)


def _principal(username: str) -> Principal:
    return get_principal(_request(_login(username)))


def _error(call: Callable[..., Any], *args: Any, **kwargs: Any) -> ApiError:
    with pytest.raises(ApiError) as exc_info:
        call(*args, **kwargs)
    return exc_info.value


def _body(response: Any) -> dict[str, Any]:
    return json.loads(response.body)


def _seed(
    *,
    turn_id: str = "turn-1",
    chain: list[tuple[str, dict[str, Any]]] | None = None,
    student_id: str = "usr-s11",
    status: str = "DONE",
) -> str:
    events = FULL_CHAIN if chain is None else chain
    conn = api_db.get_connection()
    try:
        with conn:
            conn.execute(
                TURN_INSERT,
                (turn_id, student_id, "回放回合", status, len(events), CREATED_AT, CREATED_AT),
            )
            for index, (event_type, payload) in enumerate(events, start=1):
                conn.execute(
                    EVENT_INSERT,
                    (
                        str(uuid.uuid4()),
                        turn_id,
                        event_type,
                        json.dumps(payload),
                        index,
                        CREATED_AT,
                    ),
                )
    finally:
        conn.close()
    return turn_id


def _events_snapshot(turn_id: str) -> list[tuple[str, int, str]]:
    conn = api_db.get_connection()
    try:
        rows = conn.execute(
            "SELECT event_id, seq, payload FROM events "
            "WHERE turn_id = ? ORDER BY seq ASC",
            (turn_id,),
        ).fetchall()
        return [(str(row["event_id"]), int(row["seq"]), str(row["payload"])) for row in rows]
    finally:
        conn.close()


def test_A01_replay_requires_authentication(auth_db) -> None:
    _seed(turn_id="turn-auth")

    client = TestClient(app)
    response = client.get("/api/turns/turn-auth/replay")

    assert response.status_code == 401
    assert "items" not in response.text


def test_A02_peer_and_missing_turn_are_indistinguishable(auth_db) -> None:
    _seed(turn_id="turn-peer")
    peer = _principal("student2")

    denied = _error(replay_turn, "turn-peer", peer)
    missing = _error(replay_turn, "turn-missing", peer)

    assert denied.status_code == 404
    assert (denied.code, denied.message) == (missing.code, missing.message)
    assert denied.code == "TURN_NOT_FOUND"


def test_A03_full_replay_is_consistent(auth_db) -> None:
    _seed(turn_id="turn-full")
    owner = _principal("student1")

    body = _body(replay_turn("turn-full", owner))

    assert body["target_seq"] == 5
    assert body["max_seq"] == 5
    assert body["event_count"] == 5
    assert body["state"] == "DONE"
    assert body["next_seq"] == 6
    assert body["consistent"] is True
    assert body["first_divergence"] is None
    assert body["divergence_reason"] is None
    assert body["matches_current"] is True
    assert [entry["seq"] for entry in body["entries"]] == [1, 2, 3, 4, 5]
    assert body["has_more"] is False


def test_A04_replay_is_not_cacheable(auth_db) -> None:
    _seed(turn_id="turn-cache")
    owner = _principal("student1")

    response = replay_turn("turn-cache", owner)

    assert response.headers["cache-control"] == "no-store"


def test_A05_zero_target_is_rejected_before_reading_events(auth_db) -> None:
    _seed(turn_id="turn-zero")
    owner = _principal("student1")

    error = _error(replay_turn, "turn-zero", owner, 0)

    assert error.status_code == 422
    assert error.code == "REPLAY_TARGET_INVALID"


def test_A06_mid_target_does_not_claim_end_state(auth_db) -> None:
    _seed(turn_id="turn-mid")
    owner = _principal("student1")

    body = _body(replay_turn("turn-mid", owner, 2))

    assert body["target_seq"] == 2
    assert body["state"] == "READY"
    assert body["next_seq"] == 3
    assert body["matches_current"] is None
    # 目标之后的事件仍在时间轴里，但状态不可知。
    assert [entry["seq"] for entry in body["entries"]] == [1, 2, 3, 4, 5]
    assert body["entries"][2]["from_state"] is None
    assert body["entries"][2]["to_state"] is None


def test_A07_target_beyond_max_reports_actual_max(auth_db) -> None:
    _seed(turn_id="turn-over")
    owner = _principal("student1")

    error = _error(replay_turn, "turn-over", owner, 99)

    assert error.status_code == 422
    assert error.code == "REPLAY_TARGET_UNREACHABLE"
    assert "5" in error.message


def test_A08_default_target_equals_max_seq(auth_db) -> None:
    _seed(turn_id="turn-default")
    owner = _principal("student1")

    explicit = _body(replay_turn("turn-default", owner, 5))
    implicit = _body(replay_turn("turn-default", owner))

    assert explicit == implicit
    assert implicit["matches_current"] is True


def test_A09_empty_turn_has_no_state(auth_db) -> None:
    conn = api_db.get_connection()
    try:
        with conn:
            conn.execute(
                TURN_INSERT,
                ("turn-empty", "usr-s11", "空回合", "DRAFT", 0, CREATED_AT, CREATED_AT),
            )
    finally:
        conn.close()
    owner = _principal("student1")

    body = _body(replay_turn("turn-empty", owner))

    assert body["state"] is None
    assert body["next_seq"] == 1
    assert body["event_count"] == 0
    assert body["consistent"] is False
    assert body["first_divergence"] == 1
    assert body["divergence_reason"] is not None
    assert body["entries"] == []
    assert body["has_more"] is False


def test_A10_paging_keeps_conclusions(auth_db) -> None:
    _seed(turn_id="turn-page")
    owner = _principal("student1")

    first = _body(replay_turn("turn-page", owner, None, 0, 2))
    second = _body(replay_turn("turn-page", owner, None, 2, 2))

    assert [entry["seq"] for entry in first["entries"]] == [1, 2]
    assert first["has_more"] is True
    assert [entry["seq"] for entry in second["entries"]] == [3, 4]
    assert second["has_more"] is True
    for field in ("target_seq", "max_seq", "state", "consistent", "matches_current"):
        assert first[field] == second[field]


def test_A11_unknown_event_type_does_not_crash(auth_db, monkeypatch) -> None:
    _seed(turn_id="turn-unknown")
    owner = _principal("student1")

    def _fake_load(turn_id: str, conn_factory: Callable[[], sqlite3.Connection]):
        return [
            {
                "event_id": str(uuid.uuid4()),
                "seq": 1,
                "type": "FUTURE_EVENT",
                "payload": "{}",
                "created_at": CREATED_AT,
            }
        ]

    monkeypatch.setattr(replay_domain, "_load_events", _fake_load)

    body = _body(replay_turn("turn-unknown", owner))

    assert body["consistent"] is False
    assert body["first_divergence"] == 1


def test_A12_replay_never_writes(auth_db) -> None:
    _seed(turn_id="turn-ro")
    owner = _principal("student1")
    before = _events_snapshot("turn-ro")

    for _ in range(10):
        replay_turn("turn-ro", owner)

    assert _events_snapshot("turn-ro") == before


def test_A13_storage_failure_is_503(auth_db, monkeypatch) -> None:
    _seed(turn_id="turn-boom")
    owner = _principal("student1")

    def _boom(turn_id: str, conn_factory: Callable[[], sqlite3.Connection]):
        raise sqlite3.OperationalError("disk gone")

    monkeypatch.setattr(replay_domain, "_load_events", _boom)

    error = _error(replay_turn, "turn-boom", owner)

    assert error.status_code == 503
    assert error.code == "STORAGE_UNAVAILABLE"


def test_A14_draft_turn_can_be_replayed(auth_db) -> None:
    _seed(
        turn_id="turn-draft",
        chain=[("TURN_CREATED", {"student_id": "usr-s11", "topic": "回放回合"})],
        status="DRAFT",
    )
    owner = _principal("student1")

    body = _body(replay_turn("turn-draft", owner))

    assert body["state"] == "DRAFT"
    assert body["consistent"] is True
    assert body["matches_current"] is True
