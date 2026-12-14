from __future__ import annotations

import json

import pytest

from api import db as api_db
from api.auth.models import Principal, Role
from api.errors import ApiError
from api.routes import turns as turns_module
from api.routes.turns import tutor_chat
from api.schemas import TutorChatMessage, TutorChatRequest
from plan.generator import ModelResponse
from plan.model_client import ModelUnavailable

CREATED_AT = "2026-01-01T00:00:00+00:00"

STUDENT = Principal(
    user_id="s-1",
    username="s-1",
    display_name="小明",
    role=Role.STUDENT,
    class_id="c-1",
    class_name="一班",
)

OTHER_CLASS = Principal(
    user_id="s-2",
    username="s-2",
    display_name="小红",
    role=Role.STUDENT,
    class_id="c-2",
    class_name="二班",
)

PLAN = {
    "plan_id": "p-1",
    "nodes": [
        {"node_id": "n1", "node_ref": "kp-2.1", "title": "二次函数基础与图像"},
        {"node_id": "n2", "node_ref": "kp-2.2", "title": "顶点、对称轴与最值"},
    ],
    "dependencies": [{"from_node": "n1", "to_node": "n2"}],
}


class FakeTutorClient:
    configured = True

    def __init__(self, response=None, error: Exception | None = None) -> None:
        self.response = response
        self.error = error
        self.messages = None

    def complete(self, messages, **kwargs):
        self.messages = messages
        if self.error is not None:
            raise self.error
        return self.response


@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "tutor.db"))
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
                "INSERT INTO classes (class_id, name, teacher_id, created_at) "
                "VALUES ('c-2', '二班', 't-2', ?)",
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
                "VALUES ('t-1', 's-1', '二次函数', 'READY', 2, 1, ?, ?)",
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


def _request(message: str = "为什么要先学图像？", node_ref=None, history=None):
    return TutorChatRequest(
        message=message,
        node_ref=node_ref,
        history=history or [],
    )


def test_tutor_chat_uses_plan_node_and_history(db, monkeypatch) -> None:
    fake = FakeTutorClient(
        ModelResponse(
            text="先从图像看开口方向，再看顶点。",
            finish_reason="stop",
            model_id="fake-tutor",
            elapsed_ms=1,
        )
    )
    monkeypatch.setattr(turns_module, "_get_tutor_client", lambda: fake)

    result = tutor_chat(
        "t-1",
        _request(
            history=[
                TutorChatMessage(role="user", content="我卡在图像"),
                TutorChatMessage(role="assistant", content="先看开口方向"),
            ]
        ),
        STUDENT,
    )

    assert result.reply.startswith("先从图像")
    assert result.model_id == "fake-tutor"
    assert result.node_ref == "kp-2.1"
    assert result.node_title == "二次函数基础与图像"
    assert result.plan_version == 1
    assert len(result.suggestions) == 3
    assert fake.messages is not None
    joined = "\\n".join(item.content for item in fake.messages)
    assert "kp-2.1" in joined
    assert "kp-2.2" in joined
    assert "我卡在图像" in joined


def test_tutor_chat_rejects_unknown_node(db, monkeypatch) -> None:
    fake = FakeTutorClient(
        ModelResponse("x", "stop", "fake", 1)
    )
    monkeypatch.setattr(turns_module, "_get_tutor_client", lambda: fake)

    with pytest.raises(ApiError) as exc:
        tutor_chat("t-1", _request(node_ref="kp-9.9"), STUDENT)
    assert exc.value.status_code == 422


def test_tutor_chat_requires_plan(db, monkeypatch) -> None:
    conn = api_db.get_connection()
    try:
        with conn:
            conn.execute("UPDATE turns SET plan_version = NULL WHERE turn_id = 't-1'")
    finally:
        conn.close()

    with pytest.raises(ApiError) as exc:
        tutor_chat("t-1", _request(), STUDENT)
    assert exc.value.status_code == 409


def test_tutor_chat_hides_other_class_turn(db, monkeypatch) -> None:
    with pytest.raises(ApiError) as exc:
        tutor_chat("t-1", _request(), OTHER_CLASS)
    assert exc.value.status_code == 404


def test_tutor_chat_maps_model_unavailable(db, monkeypatch) -> None:
    fake = FakeTutorClient(error=ModelUnavailable("http_502"))
    monkeypatch.setattr(turns_module, "_get_tutor_client", lambda: fake)

    with pytest.raises(ApiError) as exc:
        tutor_chat("t-1", _request(), STUDENT)
    assert exc.value.status_code == 502
