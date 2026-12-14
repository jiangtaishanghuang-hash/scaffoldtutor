from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from api import db as api_db
from api.main import app

CREATED_AT = "2026-01-01T00:00:00+00:00"
TURN_ID = "t-mastery"
STEP_ID = "st-mastery-1"


@pytest.fixture()
def client(auth_db):
    conn = api_db.get_connection()
    try:
        with conn:
            conn.execute(
                "INSERT INTO turns (turn_id, student_id, topic, status, seq, plan_version, created_at, updated_at) "
                "VALUES (?, 'usr-s11', 'KP 过关演示', 'RUNNING', 1, 1, ?, ?)",
                (TURN_ID, CREATED_AT, CREATED_AT),
            )
            conn.execute(
                "INSERT INTO steps (step_id, turn_id, node_ref, status, order_no, created_at) "
                "VALUES (?, ?, 'kp-2.1', 'RUNNING', 1, ?)",
                (STEP_ID, TURN_ID, CREATED_AT),
            )
    finally:
        conn.close()
    with TestClient(app) as test_client:
        login = test_client.post(
            "/api/auth/login",
            json={"username": "student1", "password": "demo-pass-123"},
        )
        assert login.status_code == 200
        yield test_client


def _check(client: TestClient, answers: dict[str, str]):
    return client.post(
        f"/api/turns/{TURN_ID}/steps/1/mastery/check",
        json={"answers": answers},
    )


def test_mastery_state_and_failed_attempt_blocks_complete(client: TestClient):
    state = client.get(f"/api/turns/{TURN_ID}/steps/1/mastery")
    assert state.status_code == 200
    payload = state.json()
    assert payload["configured"] is True
    assert payload["can_complete"] is False
    assert [item["id"] for item in payload["criteria"]] == ["c1", "c2", "c3"]

    failed = _check(
        client,
        {"c1": "A", "c2": "(0,0)", "c3": "不知道"},
    )
    assert failed.status_code == 200
    assert failed.json()["status"] == "FAILED"
    assert failed.json()["can_complete"] is False
    assert failed.json()["latest"]["missing"] == ["c1", "c2", "c3"]

    blocked = client.post(f"/api/turns/{TURN_ID}/steps/1/complete")
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "MASTERY_NOT_PASSED"


def test_mastery_passed_allows_complete(client: TestClient):
    passed = _check(
        client,
        {
            "c1": "B",
            "c2": "(1,2)",
            "c3": "配方后可以看成完全平方，直接读出顶点和对称轴。",
        },
    )
    assert passed.status_code == 200
    body = passed.json()
    assert body["status"] == "PASSED"
    assert body["can_complete"] is True
    assert body["latest"]["missing"] == []

    done = client.post(f"/api/turns/{TURN_ID}/steps/1/complete")
    assert done.status_code == 200
    assert done.json()["turn_status"] == "DONE"


def test_mastery_unknown_criterion_is_422(client: TestClient):
    response = _check(client, {"c1": "B", "nope": "x"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "UNKNOWN_CRITERION"
