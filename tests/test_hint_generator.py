"""S2：提示文本由模型生成，但安全闸与降级不变。"""

from __future__ import annotations

import pytest

from api import db as api_db
from gate import generator as generator_module
from gate.hints import load_hint_material
from gate.service import request_hint
from infra.model_http import ModelResponse

CREATED_AT = "2026-01-01T00:00:00+00:00"


class FakeClient:
    def __init__(self, *, configured: bool = True, text: str = "", boom: bool = False) -> None:
        self.configured = configured
        self._text = text
        self._boom = boom
        self.calls = 0
        self.messages = []

    def complete(self, messages, *, timeout_s):  # noqa: ANN001 - 与真实客户端同签名
        self.calls += 1
        self.messages = messages
        if self._boom:
            raise TimeoutError("model call timed out")
        return ModelResponse(
            text=self._text,
            finish_reason="stop",
            model_id="fake-hint-model",
            elapsed_ms=1,
        )


@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "hint_gen.db"))
    assert api_db.init_db() is True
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
                "created_at, updated_at) "
                "VALUES ('turn-1', 's-1', '二次函数的图像', 'RUNNING', 0, ?, ?)",
                (CREATED_AT, CREATED_AT),
            )
    finally:
        conn.close()
    yield


def _ask(node_ref: str = "kp-2.1"):
    conn = api_db.get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        outcome = request_hint(
            conn, turn_id="turn-1", student_id="s-1", node_ref=node_ref
        )
        conn.commit()
        return outcome
    finally:
        conn.close()


def _rejected_count() -> int:
    conn = api_db.get_connection()
    try:
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM events "
            "WHERE turn_id = 'turn-1' AND type = 'HINT_REJECTED'"
        ).fetchone()
        return int(row["n"])
    finally:
        conn.close()


def test_model_hint_is_used_when_configured(db, monkeypatch) -> None:
    text = "先想想抛物线的对称轴在哪儿，把开口方向和顶点位置画出来。"
    fake = FakeClient(text=text)
    monkeypatch.setattr(generator_module, "_client", lambda: fake)

    outcome = _ask()

    assert fake.calls == 1
    assert outcome.text == text
    assert outcome.fallback_used is False
    assert outcome.rejected_reason is None


def test_unsafe_model_hint_falls_back_to_static_text(db, monkeypatch) -> None:
    # 模型"泄题"时必须被答案闸拦下，改发静态兜底，并计入 HINT_REJECTED。
    fake = FakeClient(text="答案是 x=-1，完整代码在下面。")
    monkeypatch.setattr(generator_module, "_client", lambda: fake)

    outcome = _ask()

    material = load_hint_material()
    assert outcome.text == material.fallback_hint
    assert outcome.fallback_used is True
    assert outcome.rejected_reason is not None
    assert _rejected_count() == 1


def test_model_failure_falls_back_without_raising(db, monkeypatch) -> None:
    fake = FakeClient(boom=True)
    monkeypatch.setattr(generator_module, "_client", lambda: fake)

    outcome = _ask()

    material = load_hint_material()
    assert fake.calls == 1
    assert outcome.text == material.hints[0]
    assert outcome.fallback_used is False


def test_unconfigured_model_uses_static_hint_and_skips_call(db, monkeypatch) -> None:
    fake = FakeClient(configured=False)
    monkeypatch.setattr(generator_module, "_client", lambda: fake)

    outcome = _ask()

    material = load_hint_material()
    assert fake.calls == 0  # 没配模型不发请求，课堂不等网络
    assert outcome.text == material.hints[0]


@pytest.mark.parametrize(
    ("style", "expected"),
    [
        ("examples_first", "极短的熟悉例子"),
        ("step_by_step", "当前最小的一步"),
        ("concise", "尽可能简短"),
    ],
)
def test_saved_explanation_style_guides_model_hint(db, monkeypatch, style, expected):
    from api.preferences_service import update_preferences

    conn = api_db.get_connection()
    try:
        with conn:
            update_preferences(
                conn,
                user_id="s-1",
                explanation_style=style,
                session_minutes=15,
                learning_goal="",
            )
    finally:
        conn.close()

    fake = FakeClient(text="先画出抛物线的大致形状，再标出顶点。")
    monkeypatch.setattr(generator_module, "_client", lambda: fake)

    _ask()

    assert expected in fake.messages[1]["content"]
