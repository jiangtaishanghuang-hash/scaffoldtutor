from __future__ import annotations

import json

import pytest

from api import db as api_db
from api.advice import AdviceError, generate_advice
from api.auth.models import Principal, Role
from api.routes import turns as turns_module
from api.routes.turns import turn_advice
from infra.model_http import ModelResponse

CREATED_AT = "2026-01-01T00:00:00+00:00"

STUDENT = Principal(
    user_id="s-1",
    username="s-1",
    display_name="小明",
    role=Role.STUDENT,
    class_id="c-1",
    class_name="一班",
)

PLAN = {
    "plan_id": "p-1",
    "nodes": [
        {"node_id": "n1", "node_ref": "kp-2.1", "title": "二次函数图像与顶点"},
        {"node_id": "n2", "node_ref": "kp-2.2", "title": "二次函数最值"},
    ],
    "dependencies": [{"from_node": "n1", "to_node": "n2"}],
}


class FakeAdviceClient:
    configured = True

    def __init__(self, text: str = "先补二次函数图像，再做一道顶点题。") -> None:
        self.text = text
        self.messages = None

    def complete(self, messages, **kwargs):
        self.messages = messages
        return ModelResponse(
            text=self.text,
            finish_reason="stop",
            model_id="deepseek-chat",
            elapsed_ms=12,
        )


@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "advice.db"))
    assert api_db.init_db() is True
    _seed()
    yield


def _seed() -> None:
    conn = api_db.get_connection()
    try:
        with conn:
            conn.execute(
                "INSERT INTO classes (class_id, name, teacher_id, created_at) "
                "VALUES ('c-1', '一班', 't-1', ?)",
                (CREATED_AT,),
            )
            conn.execute(
                "INSERT INTO accounts (user_id, username, display_name, role, "
                "class_id, password_digest, created_at) "
                "VALUES ('s-1', 's-1', '小明', 'student', 'c-1', 'x', ?)",
                (CREATED_AT,),
            )
            conn.execute(
                "INSERT INTO turns (turn_id, student_id, topic, status, seq, "
                "plan_version, created_at, updated_at) "
                "VALUES ('t-1', 's-1', '二次函数', 'RUNNING', 3, 1, ?, ?)",
                (CREATED_AT, CREATED_AT),
            )
            conn.execute(
                "INSERT INTO plan_versions (version_id, turn_id, version, status, "
                "source, plan_content, content_state, reason, created_by, "
                "created_at, applied_at) VALUES ('v-1', 't-1', 1, 'applied', "
                "'initial', ?, 'complete', NULL, 'system', ?, ?)",
                (json.dumps(PLAN), CREATED_AT, CREATED_AT),
            )
            conn.execute(
                "INSERT INTO steps (step_id, turn_id, node_ref, status, order_no, "
                "created_at) VALUES ('st-1', 't-1', 'kp-2.1', 'RUNNING', 1, ?)",
                (CREATED_AT,),
            )
            conn.execute(
                "INSERT INTO steps (step_id, turn_id, node_ref, status, order_no, "
                "created_at) VALUES ('st-2', 't-1', 'kp-2.2', 'PENDING', 2, ?)",
                (CREATED_AT,),
            )
    finally:
        conn.close()


def test_generate_advice_uses_plan_and_preferences(db):
    client = FakeAdviceClient()
    advice = generate_advice(turn_id="t-1", student_id="s-1", client=client)
    assert advice.source == "model"
    assert advice.model_id == "deepseek-chat"
    assert advice.weak_nodes[0]["node_ref"] == "kp-2.1"
    rendered = "\n".join(message.content for message in client.messages)
    assert "二次函数图像与顶点" in rendered
    assert "单次时长：15 分钟" in rendered
    assert "不要直接给作业答案" in rendered


def test_generate_advice_falls_back_when_model_unconfigured(db):
    client = FakeAdviceClient()
    client.configured = False
    advice = generate_advice(turn_id="t-1", student_id="s-1", client=client)
    assert advice.source == "rule"
    assert "二次函数图像与顶点" in advice.text
    assert "15 分钟" in advice.text


def test_generate_advice_rejects_turn_without_plan(db):
    conn = api_db.get_connection()
    try:
        with conn:
            conn.execute(
                "INSERT INTO turns (turn_id, student_id, topic, status, seq, "
                "plan_version, created_at, updated_at) "
                "VALUES ('t-2', 's-1', '无计划', 'DRAFT', 0, NULL, ?, ?)",
                (CREATED_AT, CREATED_AT),
            )
    finally:
        conn.close()
    with pytest.raises(AdviceError) as exc:
        generate_advice(turn_id="t-2", student_id="s-1", client=FakeAdviceClient())
    assert exc.value.status == 409
    assert exc.value.code == "PLAN_NOT_READY"


def test_turn_advice_route_returns_model_text(db, monkeypatch):
    client = FakeAdviceClient("模型建议：先复述图像开口方向，再做一道顶点题。")
    monkeypatch.setattr(turns_module, "_get_advice_client", lambda: client)
    response = turn_advice("t-1", STUDENT)
    assert response.source == "model"
    assert response.text.startswith("模型建议")
    assert response.model_id == "deepseek-chat"
