"""T10 越权留痕：先留痕后响应、不去重、失败降级（附录 A ②⑭⑮）。"""

from __future__ import annotations

import sqlite3

import pytest
from fastapi.testclient import TestClient

from api import db as api_db
from api.auth.models import Principal, Role
from api.kb import denials
from api.kb.constants import (
    KB_DENIAL_EVENT_TYPE,
    KB_DENIAL_REASON_VALUES,
    KB_ENTRY_SEARCH,
)
from api.main import app

PASSWORD = "demo-pass-123"


@pytest.fixture()
def client(auth_db):
    return TestClient(app)


def _login(client: TestClient, username: str) -> None:
    response = client.post(
        "/api/auth/login", json={"username": username, "password": PASSWORD}
    )
    assert response.status_code == 200, response.text


def _denial_rows() -> list[sqlite3.Row]:
    conn = api_db.get_connection()
    try:
        return list(
            conn.execute(
                "SELECT * FROM kb_denied_events ORDER BY created_at"
            ).fetchall()
        )
    finally:
        conn.close()


@pytest.fixture()
def other_class_kb(client) -> str:
    _login(client, "teacher1")
    response = client.post(
        "/api/kb/libraries",
        json={"name": "一班知识库", "scope": {"class_ids": ["cls-c1"]}},
    )
    assert response.status_code == 201, response.text
    kb_id = response.json()["kb_id"]
    card = client.post(
        f"/api/kb/libraries/{kb_id}/cards",
        json={
            "card_id": "card-c1",
            "title": "专属一班",
            "content": "只有一班能看",
            "published": True,
        },
    )
    assert card.status_code == 201, card.text
    client.cookies.clear()
    return kb_id


def test_cross_class_search_records_one_denial(client, other_class_kb):
    _login(client, "student3")
    response = client.get(
        "/api/kb/search", params={"keyword": "专属", "kb_id": other_class_kb}
    )
    assert response.status_code == 200
    assert response.json()["items"] == []
    rows = _denial_rows()
    assert len(rows) == 1
    row = rows[0]
    assert row["event_type"] == KB_DENIAL_EVENT_TYPE
    assert row["entry"] == KB_ENTRY_SEARCH
    assert row["reason"] in KB_DENIAL_REASON_VALUES
    assert row["subject_id"] == "usr-s21"
    assert row["subject_role"] == "student"
    assert row["target_kind"] == "kb"
    assert row["target_id"] == other_class_kb


def test_three_denials_write_three_rows(client, other_class_kb):
    _login(client, "student3")
    for _ in range(3):
        response = client.get(
            "/api/kb/search", params={"keyword": "专属", "kb_id": other_class_kb}
        )
        assert response.status_code == 200
    assert len(_denial_rows()) == 3


def test_denial_failure_keeps_business_response(client, other_class_kb):
    _login(client, "student3")

    class _Broken:
        def execute(self, *_args, **_kwargs):
            raise sqlite3.OperationalError("disk I/O error")

        def commit(self) -> None:
            raise AssertionError("must not commit")

        def close(self) -> None:
            raise AssertionError("borrowed connection must not be closed")

    principal = Principal(
        user_id="usr-s21",
        username="student3",
        display_name="学生三",
        role=Role.STUDENT,
        class_id="cls-c2",
        class_name="二班",
    )
    assert (
        denials.record_denied(
            principal,
            target_kind="kb",
            target_id=other_class_kb,
            reason="out_of_scope",
            entry=KB_ENTRY_SEARCH,
            conn=_Broken(),
        )
        is None
    )
    assert _denial_rows() == []

    response = client.get(
        "/api/kb/search", params={"keyword": "专属", "kb_id": other_class_kb}
    )
    assert response.status_code == 200
    assert response.json()["items"] == []


def test_denial_happens_before_response(client, other_class_kb, monkeypatch):
    _login(client, "student3")
    calls: list[str] = []

    original = denials.record_denied

    def _spy(*args, **kwargs):
        calls.append("record")
        return original(*args, **kwargs)

    import api.kb.service as service_module

    monkeypatch.setattr(service_module.denials, "record_denied", _spy)
    response = client.get(
        "/api/kb/search", params={"keyword": "专属", "kb_id": other_class_kb}
    )
    assert response.status_code == 200
    assert calls == ["record"]
