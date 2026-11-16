"""T10 维护面：409、403、改范围即时生效、删库级联、幂等回放、初始化幂等（附录 A ⑦⑧⑨⑫⑬）。"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from api import db as api_db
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


def _create_library(client: TestClient, name: str, class_ids: list[str]) -> str:
    response = client.post(
        "/api/kb/libraries", json={"name": name, "scope": {"class_ids": class_ids}}
    )
    assert response.status_code == 201, response.text
    return response.json()["kb_id"]


def _count(table: str) -> int:
    conn = api_db.get_connection()
    try:
        return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    finally:
        conn.close()


def test_duplicate_name_conflicts(client):
    _login(client, "teacher1")
    _create_library(client, "一班知识库", ["cls-c1"])
    response = client.post(
        "/api/kb/libraries",
        json={"name": "一班知识库", "scope": {"class_ids": ["cls-c1"]}},
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "KB_NAME_CONFLICT"


def test_student_cannot_create_library(client):
    _login(client, "student1")
    response = client.post(
        "/api/kb/libraries",
        json={"name": "学生库", "scope": {"class_ids": ["cls-c1"]}},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "ROLE_FORBIDDEN"


def test_scope_rejects_foreign_class(client):
    _login(client, "teacher1")
    response = client.post(
        "/api/kb/libraries",
        json={"name": "越界库", "scope": {"class_ids": ["cls-c2"]}},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_unpublish_takes_effect_immediately(client):
    _login(client, "teacher1")
    kb_id = _create_library(client, "共享库", ["cls-c1"])
    card = client.post(
        f"/api/kb/libraries/{kb_id}/cards",
        json={
            "card_id": "card-shared",
            "title": "共享卡片",
            "content": "先发布后撤回",
            "published": True,
        },
    )
    assert card.status_code == 201, card.text

    client.cookies.clear()
    _login(client, "student1")
    before = client.get("/api/kb/search", params={"keyword": "共享"})
    assert before.json()["total"] == 1

    client.cookies.clear()
    _login(client, "teacher1")
    updated = client.patch(
        "/api/kb/cards/card-shared", json={"published": False}
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["published"] is False

    client.cookies.clear()
    _login(client, "student1")
    after = client.get("/api/kb/search", params={"keyword": "共享"})
    assert after.json()["total"] == 0


def test_deleted_library_hides_cards(client):
    _login(client, "teacher1")
    kb_id = _create_library(client, "待删库", ["cls-c1"])
    created = client.post(
        f"/api/kb/libraries/{kb_id}/cards",
        json={
            "card_id": "card-gone",
            "title": "将消失",
            "content": "删库后不可见",
            "published": True,
        },
    )
    assert created.status_code == 201, created.text

    deleted = client.delete(f"/api/kb/libraries/{kb_id}")
    assert deleted.status_code == 200, deleted.text
    assert deleted.json() == {"kb_id": kb_id, "deleted": True}

    missing = client.get("/api/kb/cards/card-gone")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "KB_NOT_FOUND"
    conn = api_db.get_connection()
    try:
        active = conn.execute(
            "SELECT COUNT(*) FROM kb_cards WHERE deleted_at IS NULL"
        ).fetchone()[0]
        library = conn.execute(
            "SELECT deleted_at FROM kb_libraries WHERE kb_id = ?", (kb_id,)
        ).fetchone()
    finally:
        conn.close()
    assert active == 0
    assert library["deleted_at"] is not None


def test_idempotent_card_create_replays(client):
    _login(client, "teacher1")
    kb_id = _create_library(client, "幂等库", ["cls-c1"])
    payload = {
        "card_id": "card-idem",
        "title": "幂等卡片",
        "content": "同一把钥匙只建一次",
        "published": True,
    }
    headers = {"Idempotency-Key": "idem-key-1"}
    first = client.post(
        f"/api/kb/libraries/{kb_id}/cards", json=payload, headers=headers
    )
    assert first.status_code == 201, first.text
    assert "idempotent-replay" not in {
        key.lower(): value for key, value in first.headers.items()
    }

    second = client.post(
        f"/api/kb/libraries/{kb_id}/cards", json=payload, headers=headers
    )
    assert second.status_code == 200, second.text
    assert second.headers["Idempotent-Replay"] == "true"
    assert second.json()["card_id"] == "card-idem"
    assert _count("kb_cards") == 1


def test_init_db_is_repeatable(auth_db):
    api_db.init_db()
    api_db.init_db()
    assert api_db.kb_schema_ok() is True
