"""T10 检索：跨班空集、未发布不可见、参数校验、字段白名单（附录 A ⑥⑪）。"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from api.main import app

PASSWORD = "demo-pass-123"


@pytest.fixture()
def client(auth_db):
    return TestClient(app)


def _login(client: TestClient, username: str) -> None:
    response = client.post(
        "/api/auth/login",
        json={"username": username, "password": PASSWORD},
    )
    assert response.status_code == 200, response.text


def _create_library(client: TestClient, name: str, class_ids: list[str]) -> str:
    response = client.post(
        "/api/kb/libraries", json={"name": name, "scope": {"class_ids": class_ids}}
    )
    assert response.status_code == 201, response.text
    return response.json()["kb_id"]


def _create_card(
    client: TestClient,
    kb_id: str,
    card_id: str,
    *,
    published: bool,
    title: str = "二次函数顶点",
    content: str = "顶点坐标由配方得到",
) -> None:
    response = client.post(
        f"/api/kb/libraries/{kb_id}/cards",
        json={
            "card_id": card_id,
            "title": title,
            "content": content,
            "published": published,
        },
    )
    assert response.status_code == 201, response.text


@pytest.fixture()
def teacher_content(client):
    _login(client, "teacher1")
    kb_id = _create_library(client, "一班知识库", ["cls-c1"])
    _create_card(client, kb_id, "card-published", published=True)
    _create_card(
        client,
        kb_id,
        "card-draft",
        published=False,
        title="草稿卡片",
        content="尚未发布的配方笔记",
    )
    return kb_id


def test_same_class_student_sees_published_card(client, teacher_content):
    client.cookies.clear()
    _login(client, "student1")
    response = client.get("/api/kb/search", params={"keyword": "二次函数"})
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert [item["card_id"] for item in body["items"]] == ["card-published"]
    assert response.headers["cache-control"] == "no-store"


def test_other_class_student_gets_empty_list(client, teacher_content):
    client.cookies.clear()
    _login(client, "student3")
    response = client.get("/api/kb/search", params={"keyword": "二次函数"})
    assert response.status_code == 200
    assert response.json() == {
        "items": [],
        "page": 1,
        "page_size": 20,
        "total": 0,
    }


def test_unpublished_card_is_not_searchable(client, teacher_content):
    client.cookies.clear()
    _login(client, "student1")
    response = client.get("/api/kb/search", params={"keyword": "配方笔记"})
    assert response.status_code == 200
    assert response.json()["items"] == []


def test_search_item_field_whitelist(client, teacher_content):
    client.cookies.clear()
    _login(client, "student1")
    response = client.get("/api/kb/search", params={"keyword": "二次函数"})
    item = response.json()["items"][0]
    assert set(item) == {"card_id", "kb_id", "title", "snippet", "updated_at"}
    assert "owner_teacher_id" not in item


def test_empty_keyword_is_rejected(client):
    _login(client, "student1")
    response = client.get("/api/kb/search", params={"keyword": "   "})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "KB_KEYWORD_INVALID"


def test_page_size_over_limit_is_rejected(client):
    _login(client, "student1")
    response = client.get(
        "/api/kb/search", params={"keyword": "x", "page_size": 51}
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "KB_PAGE_SIZE_INVALID"


def test_page_below_one_is_rejected(client):
    _login(client, "student1")
    response = client.get("/api/kb/search", params={"keyword": "x", "page": 0})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_anonymous_search_is_401(client):
    client.cookies.clear()
    response = client.get("/api/kb/search", params={"keyword": "x"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "AUTH_REQUIRED"
