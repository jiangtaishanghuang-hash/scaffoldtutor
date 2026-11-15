"""D1：装配期校验——受控阶段集合为空即拒绝。"""

from __future__ import annotations

from pathlib import Path

import pytest

from lightweight.errors import LightweightError, LightweightErrorCode
from lightweight.stages import (
    StageCatalog,
    StageSpec,
    ensure_catalog_usable,
    load_stages,
)


def test_empty_list_catalog_rejected() -> None:
    with pytest.raises(LightweightError) as excinfo:
        ensure_catalog_usable(StageCatalog([]))

    assert excinfo.value.code is LightweightErrorCode.ROUTE_STAGE_INVALID
    assert "empty" in str(excinfo.value.detail)
    assert "阶段集合为空" in str(excinfo.value.detail)


def test_empty_mapping_catalog_rejected() -> None:
    with pytest.raises(LightweightError) as excinfo:
        ensure_catalog_usable(StageCatalog({}))

    assert excinfo.value.code is LightweightErrorCode.ROUTE_STAGE_INVALID
    assert "阶段集合为空" in str(excinfo.value.detail)


def test_empty_catalog_reports_sources() -> None:
    catalog = StageCatalog([], refs=("workflows/a.yaml", "skills/b.yaml"))

    with pytest.raises(LightweightError) as excinfo:
        ensure_catalog_usable(catalog)

    assert "workflows/a.yaml,skills/b.yaml" in str(excinfo.value.detail)


def test_empty_catalog_without_sources_reports_none() -> None:
    with pytest.raises(LightweightError) as excinfo:
        ensure_catalog_usable(StageCatalog([]))

    assert "<none>" in str(excinfo.value.detail)


def test_empty_sources_loaded_then_rejected(tmp_path: Path) -> None:
    catalog = load_stages(tmp_path)

    assert len(catalog) == 0
    with pytest.raises(LightweightError) as excinfo:
        ensure_catalog_usable(catalog)

    assert excinfo.value.code is LightweightErrorCode.ROUTE_STAGE_INVALID
    assert "阶段集合为空" in str(excinfo.value.detail)


def test_single_stage_catalog_passes() -> None:
    catalog = StageCatalog([StageSpec(id="plan", title="计划生成", order=1)])

    assert ensure_catalog_usable(catalog) is None


def test_loaded_catalog_passes(tmp_path: Path) -> None:
    (tmp_path / "workflows").mkdir()
    (tmp_path / "workflows" / "plan.yaml").write_text(
        "stages:\n  - id: plan\n    order: 1\n", encoding="utf-8"
    )

    catalog = load_stages(tmp_path)

    assert ensure_catalog_usable(catalog) is None


def test_duplicate_stage_id_rejected_before_ensure(tmp_path: Path) -> None:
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