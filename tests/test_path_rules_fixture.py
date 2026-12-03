"""P0 夹具守卫：口径文件结构合法、两个案例可复现且有差异。

这三件事一旦被无声改坏，后续 P1–P4 的验收就会退化成"看起来对"：
  - 规则文件结构错（先修环、题目指向未知节点）→ 后续规则引擎读到脏数据
  - 夹具不确定（两次输出不同）→ 无法回归
  - 两个案例起点相同 → "路径因人而异"无法演示
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture()
def seed():
    spec = importlib.util.spec_from_file_location(
        "seed_path_demo", ROOT / "scripts" / "seed_path_demo.py"
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_rules_file_is_valid(seed) -> None:
    rules = seed.load_rules(seed.RULES_PATH)
    seed.validate(rules)  # 结构不合法会直接 SystemExit


def test_rules_reject_cyclic_prerequisites(seed) -> None:
    rules = seed.load_rules(seed.RULES_PATH)
    rules["nodes"][0]["prerequisites"] = ["kp-2.3"]
    with pytest.raises(SystemExit):
        seed.validate(rules)


def test_rules_reject_question_on_unknown_node(seed) -> None:
    rules = seed.load_rules(seed.RULES_PATH)
    rules["assessment"]["questions"][0]["node_ref"] = "kp-9.9"
    with pytest.raises(SystemExit):
        seed.validate(rules)


def test_cases_are_deterministic(seed) -> None:
    rules = seed.load_rules(seed.RULES_PATH)
    first = seed.serialize(seed.build_cases(rules))
    second = seed.serialize(seed.build_cases(rules))
    assert first == second


def test_two_cases_start_from_different_nodes(seed) -> None:
    rules = seed.load_rules(seed.RULES_PATH)
    document = seed.build_cases(rules)
    case_a, case_b = document["cases"]

    assert document["checks"]["start_differs"] is True
    assert document["checks"]["order_differs"] is True
    assert case_a["start_node"] == "kp-2.1"
    assert case_b["start_node"] == "kp-2.2"


def test_every_level_has_source_evidence(seed) -> None:
    rules = seed.load_rules(seed.RULES_PATH)
    document = seed.build_cases(rules)
    levels = {"mastered", "needs_review", "unknown"}

    for case in document["cases"]:
        for node in case["nodes"]:
            assert node["level"] in levels
            assert node["evidence"], f"{case['case_id']} {node['ref']} 缺证据"
            for item in node["evidence"]:
                assert item["verdict"] in {"correct", "wrong", "unknown"}


def test_blank_answers_become_unknown(seed) -> None:
    rules = seed.load_rules(seed.RULES_PATH)
    case_a = seed.build_cases(rules)["cases"][0]
    by_ref = {node["ref"]: node for node in case_a["nodes"]}

    # Q3=None、Q4=""、Q5="不确定" 都应落在 unknown，不猜成 needs_review
    assert by_ref["kp-2.2"]["level"] == "unknown"
    assert by_ref["kp-2.3"]["level"] == "unknown"


def test_mastered_node_becomes_skip_suggestion(seed) -> None:
    rules = seed.load_rules(seed.RULES_PATH)
    case_b = seed.build_cases(rules)["cases"][1]

    assert "kp-2.1" in case_b["skip_suggestions"]
    assert "kp-2.1" not in case_b["plan_order"]
