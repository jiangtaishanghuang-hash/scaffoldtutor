"""轻量化流式端点（C5：只新增端点，不动既有 mock 流）。"""

from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace

import pytest
from starlette.responses import Response

from api import db as api_db
from api.auth.models import Principal, Role
from api.errors import ApiError
from api.routes.turns import create_turn, stream_turn_lightweight
from api.schemas import TurnCreateRequest

STUDENT = Principal(
    user_id="stu-001",
    username="stu-001",
    display_name="stu-001",
    role=Role.STUDENT,
    class_id="cls-001",
    class_name="一班",
)
NO_CLASS = Principal(
    user_id="stu-002",
    username="stu-002",
    display_name="stu-002",
    role=Role.STUDENT,
    class_id=None,
    class_name=None,
)


@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "lw-stream.db"))
    assert api_db.init_db() is True
    yield


class StubService:
    def __init__(self, result: object, *, delay: float = 0.0) -> None:
        self._result = result
        self._delay = delay
        self.calls = 0

    def run(self, **kwargs):  # noqa: ANN003
        self.calls += 1
        if self._delay:
            time.sleep(self._delay)
        return self._result


def _turn() -> str:
    return create_turn(
        TurnCreateRequest(student_id="stu-001", topic="二次函数"), STUDENT, Response()
    ).turn_id


def _call(turn_id: str, service: object, **overrides: object):
    kwargs = {
        "turn_id": turn_id,
        "principal": STUDENT,
        "service": service,
        "stage": "hint",
        "query": "给我一个提示",
        "schema_name": "ExampleOutput",
        "agent_id": "hint_agent",
    }
    kwargs.update(overrides)
    return asyncio.run(stream_turn_lightweight(**kwargs))  # type: ignore[arg-type]


def _body(response) -> bytes:  # noqa: ANN001
    async def collect() -> bytes:
        return b"".join([chunk async for chunk in response.body_iterator])

    return asyncio.run(collect())


def test_unknown_turn_is_404(db) -> None:
    with pytest.raises(ApiError) as excinfo:
        _call("missing-turn", StubService(SimpleNamespace(result="passed")))

    assert (excinfo.value.status_code, excinfo.value.code) == (404, "TURN_NOT_FOUND")


def test_missing_class_scope_is_422(db) -> None:
    turn_id = create_turn(
        TurnCreateRequest(student_id="stu-002", topic="二次函数"), NO_CLASS, Response()
    ).turn_id

    with pytest.raises(ApiError) as excinfo:
        _call(turn_id, StubService(SimpleNamespace(result="passed")), principal=NO_CLASS)

    assert excinfo.value.status_code == 422


def test_unknown_schema_is_422(db) -> None:
    turn_id = _turn()

    with pytest.raises(ApiError) as excinfo:
        _call(turn_id, StubService(SimpleNamespace(result="passed")), schema_name="Nope")

    assert (excinfo.value.status_code, excinfo.value.code) == (422, "OUTPUT_SCHEMA_UNKNOWN")


def test_success_streams_chunks_then_single_done(db) -> None:
    turn_id = _turn()
    service = StubService(
        SimpleNamespace(result="passed", error_code=None, output={"summary": "第一条\n第二条"})
    )

    body = _body(_call(turn_id, service))
    frames = [line for line in body.decode("utf-8").split("\n\n") if line.strip()]

    assert len(frames) == 3
    assert '"type":"chunk","seq":1' in frames[0]
    assert '"seq":2' in frames[1]
    assert frames[2] == 'data: {"type":"done"}'
    assert service.calls == 1


def test_failure_streams_only_error_frame(db) -> None:
    turn_id = _turn()
    service = StubService(
        SimpleNamespace(result="failed", error_code="MODEL_TIMEOUT", output=None)
    )

    body = _body(_call(turn_id, service)).decode("utf-8")

    assert body.count('"type":"error"') == 1
    assert '"code":"MODEL_TIMEOUT"' in body
    assert '"type":"done"' not in body


def test_slow_run_ends_with_stream_timeout_error(db, monkeypatch) -> None:
    import api.routes.turns as turns_module

    monkeypatch.setattr(turns_module, "STREAM_TIMEOUT_SECONDS", 0.01)
    turn_id = _turn()
    service = StubService(
        SimpleNamespace(result="passed", error_code=None, output={"summary": "x"}),
        delay=0.2,
    )

    body = _body(_call(turn_id, service)).decode("utf-8")

    assert '"code":"STREAM_TIMEOUT"' in body
    assert '"type":"done"' not in body
