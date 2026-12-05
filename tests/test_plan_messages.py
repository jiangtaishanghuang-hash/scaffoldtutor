"""T6 提示词与消息组装的单测（拆分自 plan/generator.py 之后补的锚点）。"""

from __future__ import annotations

from pathlib import Path

import pytest

from plan.generation import FailureSummary, GenerationErrorCode
from plan.messages import (
    SYSTEM_PROMPT,
    DefaultMessageBuilder,
    correction_text,
)

WHITELIST = frozenset({"concept", "practice", "video"})


def _failure(code: GenerationErrorCode, **kwargs: object) -> FailureSummary:
    return FailureSummary(
        code=code,
        secondary_code=kwargs.get("secondary_code", "WHATEVER"),  # type: ignore[arg-type]
        location=kwargs.get("location"),  # type: ignore[arg-type]
        detail="detail",
    )


def _build(
    attempt_no: int,
    failure: FailureSummary | None = None,
    *,
    session_minutes: int = 15,
):
    return DefaultMessageBuilder().build(
        goal="学会列表推导",
        session_minutes=session_minutes,
        whitelist=WHITELIST,
        attempt_no=attempt_no,
        previous_failure=failure,
    )


def test_first_attempt_has_no_correction_even_with_failure() -> None:
    messages = _build(1, _failure(GenerationErrorCode.PLAN_INVALID))
    assert [m.role for m in messages] == ["system", "user"]
    assert messages[0].content == SYSTEM_PROMPT
    assert "学会列表推导" in messages[1].content


def test_whitelist_is_sorted_and_explicit() -> None:
    messages = _build(1)
    assert "concept,practice,video" in messages[1].content


def test_session_preference_changes_plan_granularity_without_removing_content() -> None:
    content = _build(1, session_minutes=45)[1].content
    assert "约 45 分钟" in content
    assert "不得因时长偏好删减课程知识点" in content


def test_second_attempt_unstructured_adds_correction() -> None:
    messages = _build(2, _failure(GenerationErrorCode.PLAN_OUTPUT_UNSTRUCTURED))
    assert [m.role for m in messages] == ["system", "user", "user"]
    assert "不是单个 JSON 对象" in messages[2].content


def test_second_attempt_contract_violation_carries_location() -> None:
    messages = _build(
        2,
        _failure(GenerationErrorCode.PLAN_CONTRACT_VIOLATED, location="dependencies[0]"),
    )
    assert "dependencies[0]" in messages[2].content


def test_second_attempt_plan_invalid_lists_whitelist() -> None:
    messages = _build(2, _failure(GenerationErrorCode.PLAN_INVALID, location="nodes[1]"))
    assert "concept,practice,video" in messages[2].content
    assert "nodes[1]" in messages[2].content


def test_uncorrectable_failure_keeps_two_messages() -> None:
    messages = _build(2, _failure(GenerationErrorCode.MODEL_TIMEOUT))
    assert len(messages) == 2


def test_correction_text_returns_none_for_uncorrectable_codes() -> None:
    for code in (
        GenerationErrorCode.MODEL_TIMEOUT,
        GenerationErrorCode.MODEL_UNAVAILABLE,
        GenerationErrorCode.GENERATION_FAILED,
    ):
        assert correction_text(_failure(code), WHITELIST) is None


@pytest.mark.parametrize("module", ["plan/generation.py", "plan/messages.py"])
def test_split_modules_do_not_import_generator(module: str) -> None:
    source = (Path(__file__).resolve().parent.parent / module).read_text("utf-8")
    import_lines = [
        line.strip()
        for line in source.splitlines()
        if line.strip().startswith(("import ", "from "))
    ]
    assert not any("generator" in line for line in import_lines)
