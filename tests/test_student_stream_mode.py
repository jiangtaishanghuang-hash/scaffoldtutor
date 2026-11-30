"""课堂事件流的产出方标注（meta 帧）与模型降级。

四条断言对应四种现场：
1. 未配置模型 → 桩文本，meta 明确写 model_unavailable；
2. 演示强制桩 → reason 写 stub_requested；
3. 配了模型且成功 → 首帧 meta 报 model，chunk 里是真模型文本；
4. 模型调用失败 → 不允许白屏，降级为桩文本并标注原因。
"""

from __future__ import annotations

import asyncio
import json

import pytest

from api import db as api_db
from api.auth.models import Principal, Role
from api.routes import turns as turns_routes
from api.routes.turns import stream_turn
from infra.model_http import ModelResponse

CREATED_AT = "2026-01-01T00:00:00+00:00"
TURN_ID = "turn-stream"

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
    monkeypatch.setenv("DB_PATH", str(tmp_path / "stream.db"))
    # 让"未配置模型"成为确定事实，避免开发者本机 .env 影响断言。
    monkeypatch.delenv("PLAN_MODEL_BASE_URL", raising=False)
    monkeypatch.delenv("PLAN_MODEL_API_KEY", raising=False)
    monkeypatch.delenv("PLAN_MODEL_ID", raising=False)
    assert api_db.init_db() is True
    yield


def _seed_turn() -> None:
    conn = api_db.get_connection()
    try:
        with conn:
            conn.execute(
                "INSERT INTO turns "
                "(turn_id, student_id, topic, status, seq, created_at, updated_at) "
                "VALUES (?, ?, ?, 'READY', 1, ?, ?)",
                (TURN_ID, "stu-001", "二次函数", CREATED_AT, CREATED_AT),
            )
    finally:
        conn.close()


def _collect(response) -> list[dict]:
    async def run() -> list[dict]:
        frames: list[dict] = []
        async for raw in response.body_iterator:
            text = raw.decode("utf-8") if isinstance(raw, bytes) else str(raw)
            for block in text.split("\n\n"):
                block = block.strip()
                if not block.startswith("data:"):
                    continue
                frames.append(json.loads(block[len("data:") :].strip()))
        return frames

    return asyncio.run(run())


class _FakeModelClient:
    """最小可用的模型客户端替身：只实现流式路由用到的两个入口。"""

    def __init__(self, *, text: str = "", error: Exception | None = None) -> None:
        self._text = text
        self._error = error

    @property
    def configured(self) -> bool:
        return True

    def complete(self, messages, *, timeout_s: float, **kwargs) -> ModelResponse:
        _ = (messages, timeout_s, kwargs)
        if self._error is not None:
            raise self._error
        return ModelResponse(
            text=self._text,
            finish_reason="stop",
            model_id="fake-model",
            elapsed_ms=1,
        )


def _patch_client(monkeypatch, client: _FakeModelClient) -> None:
    monkeypatch.setattr(turns_routes, "OpenAICompatHttpClient", lambda: client)


def test_unconfigured_model_falls_back_to_stub_with_reason(db) -> None:
    _seed_turn()
    frames = _collect(asyncio.run(stream_turn(TURN_ID, STUDENT)))

    meta = frames[0]
    assert meta["type"] == "meta"
    assert meta["model_mode"] == "stub"
    assert meta["reason"] == "model_unavailable"
    assert frames[-1]["type"] == "done"
    assert sum(1 for frame in frames if frame["type"] == "chunk") == 8


def test_explicit_stub_mode_is_labelled(db) -> None:
    _seed_turn()
    frames = _collect(asyncio.run(stream_turn(TURN_ID, STUDENT, mode="stub")))

    assert frames[0]["model_mode"] == "stub"
    assert frames[0]["reason"] == "stub_requested"


def test_model_mode_streams_real_model_text(db, monkeypatch) -> None:
    _seed_turn()
    _patch_client(
        monkeypatch, _FakeModelClient(text="先弄清判别式。\n再用顶点式验证。")
    )
    frames = _collect(asyncio.run(stream_turn(TURN_ID, STUDENT)))

    assert frames[0]["type"] == "meta"
    assert frames[0]["model_mode"] == "model"
    assert frames[0]["model_id"] == "fake-model"
    texts = [frame["text"] for frame in frames if frame["type"] == "chunk"]
    assert texts == ["先弄清判别式。", "再用顶点式验证。"]
    assert frames[-1]["type"] == "done"


def test_model_failure_degrades_instead_of_blank_screen(db, monkeypatch) -> None:
    _seed_turn()
    _patch_client(monkeypatch, _FakeModelClient(error=TimeoutError("slow model")))
    frames = _collect(asyncio.run(stream_turn(TURN_ID, STUDENT)))

    assert frames[0]["model_mode"] == "stub"
    assert frames[0]["reason"] == "model_unavailable"
    assert frames[-1]["type"] == "done"
    assert sum(1 for frame in frames if frame["type"] == "chunk") > 0
