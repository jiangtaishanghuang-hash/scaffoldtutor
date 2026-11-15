"""D1 阶段清单同源化：仓库真实数据文件的数据契约测试。

只读断言，不改源码：

- `workflows/plan.yaml` 是阶段清单的唯一声明位置；
- `skills/hint.yaml` 只承载提示素材，不声明阶段；
- `load_stages` 的 refs / digest 形态与幂等性符合 design §1.3。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from lightweight.errors import LightweightError, LightweightErrorCode
from lightweight.stages import load_stages, parse_stages

REPO_ROOT = Path(__file__).resolve().parents[1]
PLAN_FILE = REPO_ROOT / "workflows" / "plan.yaml"
HINT_FILE = REPO_ROOT / "skills" / "hint.yaml"


@pytest.fixture(scope="module")
def catalog():
    return load_stages(REPO_ROOT)


def test_repo_catalog_ids_and_refs(catalog) -> None:
    assert PLAN_FILE.is_file()
    assert HINT_FILE.is_file()
    assert catalog.ids == ("plan", "hint")
    assert catalog.refs == ("workflows/plan.yaml", "skills/hint.yaml")


def test_repo_catalog_digest_shape(catalog) -> None:
    assert len(catalog.digest) == 64
    assert catalog.digest == catalog.digest.lower()
    assert int(catalog.digest, 16) >= 0


def test_skills_hint_declares_no_stages(catalog) -> None:
    text = HINT_FILE.read_text(encoding="utf-8")
    assert "stages:" not in text
    assert parse_stages(text, source="skills/hint.yaml") == []
    assert "skills/hint.yaml" in catalog.refs
    assert catalog.ids == ("plan", "hint")


def test_repo_catalog_reload_is_idempotent(catalog) -> None:
    again = load_stages(REPO_ROOT)
    assert again.ids == catalog.ids
    assert again.refs == catalog.refs
    assert again.digest == catalog.digest


def test_digest_ignores_comments_and_paths(tmp_path: Path) -> None:
    body = "stages:\n  - id: plan\n    order: 1\n    title: 计划生成\n"
    left = tmp_path / "left" / "workflows"
    right = tmp_path / "right" / "workflows"
    left.mkdir(parents=True)
    right.mkdir(parents=True)
    (left / "plan.yaml").write_text("# 注释一\n" + body, encoding="utf-8")
    (right / "other.yaml").write_text(body + "\n# 注释二\n", encoding="utf-8")

    first = load_stages(tmp_path / "left")
    second = load_stages(tmp_path / "right")

    assert first.refs == ("workflows/plan.yaml",)
    assert second.refs == ("workflows/other.yaml",)
    assert first.digest == second.digest


def test_flow_collection_rejected() -> None:
    with pytest.raises(LightweightError) as excinfo:
        parse_stages("stages: [plan]")

    assert excinfo.value.code is LightweightErrorCode.ROUTE_CONFIG_INVALID
    assert "flow collections are not supported" in (excinfo.value.detail or "")