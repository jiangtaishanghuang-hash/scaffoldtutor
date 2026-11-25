from __future__ import annotations

import json
import uuid

import pytest
from starlette.responses import Response

from api import db as api_db
from api.errors import ApiError
from api.auth.models import Principal, Role
from api.routes.turns import create_turn, get_turn, list_turn_events
from api.schemas import TurnCreateRequest

CREATED_AT = "2026-01-01T00:00:00+00:00"

# 这些用例只验证路由的读模型与 SQL，不需要真登录态：学生 scope 只用到 user_id。
STUDENT = Principal(
    user_id="stu-001",
    username="stu-001",
    display_name="stu-001",
    role=Role.STUDENT,
    class_id="cls-001",
    class_name="一班",
)



@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "turns.db"))
    assert api_db.init_db() is True
    yield


def _create_turn(
    topic: str = "二次函数", idempotency_key: str | None = None
) -> str:
    response = create_turn(
        TurnCreateRequest(student_id="stu-001", topic=topic),
        STUDENT,
        Response(),
        idempotency_key=idempotency_key,
    )
    return response.turn_id


def _insert_event(
    turn_id: str,
    seq: int,
    event_type: str = "STEP_STARTED",
    payload: dict[str, object] | None = None,
) -> str:
    event_id = str(uuid.uuid4())
    conn = api_db.get_connection()
    try:
        with conn:
            conn.execute(
                "INSERT INTO events "
                "(event_id, turn_id, type, payload, seq, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    event_id,
                    turn_id,
                    event_type,
                    json.dumps(payload or {}),
                    seq,
                    CREATED_AT,
                ),
            )
    finally:
        conn.close()
    return event_id


def _insert_gate(turn_id: str, state: str = "PENDING_GATE") -> str:
    gate_id = str(uuid.uuid4())
    conn = api_db.get_connection()
    try:
        with conn:
            conn.execute(
                "INSERT INTO gates (gate_id, turn_id, state) VALUES (?, ?, ?)",
                (gate_id, turn_id, state),
            )
    finally:
        conn.close()
    return gate_id


def _body(response) -> object:
    return json.loads(response.body)


def test_routes_are_registered() -> None:
    from api.main import app

    paths = set(app.openapi()["paths"])
    assert "/api/turns/{turn_id}" in paths
    assert "/api/turns/{turn_id}/events" in paths


def test_get_turn_not_found(db) -> None:
    with pytest.raises(ApiError) as exc_info:
        get_turn("does-not-exist", STUDENT)

    assert exc_info.value.status_code == 404
    assert exc_info.value.code == "TURN_NOT_FOUND"


def test_get_turn_returns_nested_shape(db) -> None:
    turn_id = _create_turn()

    detail = get_turn(turn_id, STUDENT)

    assert detail.turn.id == turn_id
    assert detail.turn.student_id == "stu-001"
    assert detail.turn.plan_version is None
    assert detail.turn.status == "DRAFT"
    assert detail.turn.created_at
    assert detail.steps == []
    assert detail.events.count == 1
    assert detail.events.last_seq == 1
    assert detail.gate is None


def test_create_turn_writes_turn_created_event(db) -> None:
    turn_id = _create_turn()

    body = _body(list_turn_events(turn_id, STUDENT))

    assert [item["type"] for item in body["items"]] == ["TURN_CREATED"]
    assert body["items"][0]["seq"] == 1
    conn = api_db.get_connection()
    try:
        row = conn.execute(
            "SELECT status, seq FROM turns WHERE turn_id = ?", (turn_id,)
        ).fetchone()
    finally:
        conn.close()
    assert (row["status"], row["seq"]) == ("DRAFT", 1)


def test_get_turn_last_seq_matches_max_seq(db) -> None:
    turn_id = _create_turn()
    _insert_event(turn_id, 3)
    _insert_event(turn_id, 2)
    _insert_event(turn_id, 4)

    detail = get_turn(turn_id, STUDENT)

    assert detail.events.count == 4
    assert detail.events.last_seq == 4


def test_get_turn_plan_version_from_latest_event(db) -> None:
    turn_id = _create_turn()
    _insert_event(
        turn_id,
        2,
        "PLAN_VALIDATED",
        {"plan_id": "pl-old", "plan_version": 1},
    )
    _insert_event(
        turn_id,
        3,
        "PLAN_VALIDATED",
        {"plan_id": "pl-new", "plan_version": 2},
    )

    detail = get_turn(turn_id, STUDENT)

    assert detail.turn.plan_version == 2


def test_get_turn_plan_version_absent_without_plan_event(db) -> None:
    turn_id = _create_turn()
    _insert_event(turn_id, 2, "STEP_STARTED", {"order_no": 1})

    detail = get_turn(turn_id, STUDENT)

    assert detail.turn.plan_version is None


def test_get_turn_exposes_gate_status(db) -> None:
    turn_id = _create_turn()
    _insert_gate(turn_id)

    detail = get_turn(turn_id, STUDENT)

    assert detail.gate is not None
    assert detail.gate.status == "PENDING_GATE"


def test_list_events_after_zero_returns_all_in_order(db) -> None:
    turn_id = _create_turn()
    _insert_event(turn_id, 3)
    _insert_event(turn_id, 2)
    _insert_event(turn_id, 4)

    response = list_turn_events(turn_id, STUDENT, after_seq=0)

    assert response.status_code == 200
    assert [item["seq"] for item in _body(response)["items"]] == [1, 2, 3, 4]


def test_list_events_after_max_returns_empty(db) -> None:
    turn_id = _create_turn()
    _insert_event(turn_id, 2)
    _insert_event(turn_id, 4)

    response = list_turn_events(turn_id, STUDENT, after_seq=4)

    assert response.status_code == 200
    assert _body(response)["items"] == []
    assert _body(response)["has_more"] is False


def test_list_events_limit_reports_has_more(db) -> None:
    turn_id = _create_turn()
    for seq in (2, 3, 4):
        _insert_event(turn_id, seq)

    first = _body(list_turn_events(turn_id, STUDENT, after_seq=0, limit=2))

    assert [item["seq"] for item in first["items"]] == [1, 2]
    assert first["has_more"] is True

    second = _body(list_turn_events(turn_id, STUDENT, after_seq=2, limit=2))

    assert [item["seq"] for item in second["items"]] == [3, 4]
    assert second["has_more"] is False


def test_list_events_sets_no_store(db) -> None:
    turn_id = _create_turn()

    response = list_turn_events(turn_id, STUDENT)

    assert response.headers["cache-control"] == "no-store"


def test_list_events_unknown_turn_is_not_found(db) -> None:
    with pytest.raises(ApiError) as exc_info:
        list_turn_events("missing", STUDENT)

    assert exc_info.value.status_code == 404
    assert exc_info.value.code == "TURN_NOT_FOUND"


def test_list_events_payload_is_decoded_object(db) -> None:
    turn_id = _create_turn()
    _insert_event(
        turn_id,
        2,
        "PLAN_VALIDATED",
        {"plan_id": "pl-1", "plan_version": 1},
    )

    body = _body(list_turn_events(turn_id, STUDENT))

    assert body["items"][-1]["type"] == "PLAN_VALIDATED"
    assert body["items"][-1]["payload"] == {"plan_id": "pl-1", "plan_version": 1}

def _count_turns() -> int:
    conn = api_db.get_connection()
    try:
        row = conn.execute("SELECT COUNT(*) AS c FROM turns").fetchone()
    finally:
        conn.close()
    return int(row["c"])


def _count_turn_created(turn_id: str) -> int:
    conn = api_db.get_connection()
    try:
        row = conn.execute(
            "SELECT COUNT(*) AS c FROM events "
            "WHERE turn_id = ? AND type = 'TURN_CREATED'",
            (turn_id,),
        ).fetchone()
    finally:
        conn.close()
    return int(row["c"])


def test_create_turn_route_declares_201() -> None:
    from api.main import app

    post = app.openapi()["paths"]["/api/turns"]["post"]
    assert "201" in post["responses"]


def test_repeated_idempotency_key_reuses_turn_and_writes_event_once(db) -> None:
    first = _create_turn(idempotency_key="key-001")
    second = _create_turn(idempotency_key="key-001")

    assert second == first
    assert _count_turns() == 1
    assert _count_turn_created(first) == 1
    assert get_turn(first, STUDENT).events.count == 1


def test_replayed_turn_returns_stored_topic(db) -> None:
    first_response = Response()
    first = create_turn(
        TurnCreateRequest(student_id="stu-001", topic="二次函数"),
        STUDENT,
        first_response,
        idempotency_key="key-topic",
    )
    replay_response = Response()
    second = create_turn(
        TurnCreateRequest(student_id="stu-001", topic="完全不同的主题"),
        STUDENT,
        replay_response,
        idempotency_key="key-topic",
    )

    assert second.turn_id == first.turn_id
    assert second.topic == "二次函数"
    assert _count_turn_created(first.turn_id) == 1
    # 首建不得带重放标记，重放必须带（契约 api-contract.yaml 的 Idempotent-Replay）。
    assert "idempotent-replay" not in first_response.headers
    assert replay_response.headers["idempotent-replay"] == "true"


def test_keyed_and_unkeyed_creates_are_independent(db) -> None:
    keyed = _create_turn(idempotency_key="key-independent")
    unkeyed = _create_turn()

    assert keyed != unkeyed
    assert _count_turns() == 2


def test_blank_key_falls_back_to_plain_create(db) -> None:
    first = _create_turn(idempotency_key="")
    second = _create_turn(idempotency_key="   ")

    assert first != second
    assert _count_turns() == 2
    assert _count_turn_created(first) == 1
    assert _count_turn_created(second) == 1


def test_oversized_key_falls_back_to_plain_create(db) -> None:
    oversized = "k" * 129

    first = _create_turn(idempotency_key=oversized)
    second = _create_turn(idempotency_key=oversized)

    assert first != second
    assert _count_turns() == 2