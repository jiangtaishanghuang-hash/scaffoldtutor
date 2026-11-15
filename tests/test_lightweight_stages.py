"""T9 C1：`stage` 同源派生（workflows/*.yaml、skills/*.yaml）。"""

from __future__ import annotations

from pathlib import Path

import pytest

from lightweight.errors import LightweightError, LightweightErrorCode
from lightweight.stages import (
    StageCatalog,
    StageSpec,
    load_stages,
    parse_stages,
)

VALID = """
# 教学流程
name: demo
stages:
  - id: plan
    title: 计划生成
    order: 1
  - id: hint
    title: "提示生成"
    order: 2
"""


def test_parses_block_list_with_comments_and_quotes() -> None:
    stages = parse_stages(VALID)

    assert stages == [
        StageSpec(id="plan", title="计划生成", order=1),
        StageSpec(id="hint", title="提示生成", order=2),
    ]


def test_missing_stages_key_yields_empty() -> None:
    assert parse_stages("name: demo\n") == []


def test_title_defaults_to_id() -> None:
    stages = parse_stages("stages:\n  - id: plan\n    order: 1\n")

    assert stages == [StageSpec(id="plan", title="plan", order=1)]


def test_loads_both_source_dirs_and_builds_catalog(tmp_path: Path) -> None:
    (tmp_path / "workflows").mkdir()
    (tmp_path / "skills").mkdir()
    (tmp_path / "workflows" / "plan.yaml").write_text(
        "stages:\n  - id: plan\n    order: 1\n", encoding="utf-8"
    )
    (tmp_path / "skills" / "hint.yml").write_text(
        "stages:\n  - id: hint\n    order: 2\n", encoding="utf-8"
    )

    catalog = load_stages(tmp_path)

    assert catalog.ids == ("plan", "hint")
    assert catalog.refs == ("workflows/plan.yaml", "skills/hint.yml")
    assert catalog.require("hint").title == "hint"
    assert len(catalog.digest) == 64


def test_empty_sources_reject_every_stage(tmp_path: Path) -> None:
    catalog = load_stages(tmp_path)

    assert len(catalog) == 0
    assert catalog.ids == ()
    with pytest.raises(LightweightError) as excinfo:
        catalog.require("plan")
    assert excinfo.value.code is LightweightErrorCode.ROUTE_STAGE_INVALID


def test_unknown_stage_rejected_with_detail() -> None:
    catalog = StageCatalog([StageSpec(id="plan", title="计划生成", order=1)])

    with pytest.raises(LightweightError) as excinfo:
        catalog.require("nope")

    assert excinfo.value.code is LightweightErrorCode.ROUTE_STAGE_INVALID
    assert excinfo.value.detail == "nope"


def test_digest_is_content_addressed(tmp_path: Path) -> None:
    first = StageCatalog([StageSpec(id="plan", title="计划生成", order=1)])
    second = StageCatalog([StageSpec(id="plan", title="计划生成", order=1)])
    changed = StageCatalog([StageSpec(id="plan", title="计划生成 v2", order=1)])

    assert first.digest == second.digest
    assert first.digest != changed.digest


@pytest.mark.parametrize(
    "text",
    [
        "stages: not-a-list\n",
        "stages:\n  - id: Plan\n    order: 1\n",
        "stages:\n  - id: plan\n    order: 0\n",
        "stages:\n  - id: plan\n",
        "stages:\n  - id: plan\n    order: 1\n    extra: 1\n",
        "stages:\n  - id: plan\n    order: 1\n  bad_indent: 1\n",
        "stages:\n  - [a, b]\n",
    ],
)
def test_invalid_shapes_are_rejected(text: str) -> None:
    with pytest.raises(LightweightError) as excinfo:
        parse_stages(text)

    assert excinfo.value.code is LightweightErrorCode.ROUTE_CONFIG_INVALID


def test_duplicate_ids_across_files_rejected(tmp_path: Path) -> None:
    (tmp_path / "workflows").mkdir()
    (tmp_path / "workflows" / "a.yaml").write_text(
        "stages:\n  - id: plan\n    order: 1\n", encoding="utf-8"
    )
    (tmp_path / "workflows" / "b.yaml").write_text(
        "stages:\n  - id: plan\n    order: 2\n", encoding="utf-8"
    )

    with pytest.raises(LightweightError) as excinfo:
        load_stages(tmp_path)

    assert excinfo.value.code is LightweightErrorCode.ROUTE_CONFIG_INVALID
    assert "duplicate stage id" in str(excinfo.value.detail)


def test_duplicate_orders_across_files_rejected(tmp_path: Path) -> None:
    (tmp_path / "workflows").mkdir()
    (tmp_path / "workflows" / "a.yaml").write_text(
        "stages:\n  - id: plan\n    order: 1\n", encoding="utf-8"
    )
    (tmp_path / "skills").mkdir()
    (tmp_path / "skills" / "b.yaml").write_text(
        "stages:\n  - id: hint\n    order: 1\n", encoding="utf-8"
    )

    with pytest.raises(LightweightError) as excinfo:
        load_stages(tmp_path)

    assert "duplicate stage order" in str(excinfo.value.detail)
