from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from plan import (
    PlanErrorCode,
    ValidatorConfigError,
    validate_plan,
)

WHITELIST = {"lesson", "exercise"}


def _validate(raw):
    return validate_plan(raw, WHITELIST)


VALID_CASES = [
    {
        "plan_id": "p1",
        "nodes": [{"node_id": "a", "node_ref": "lesson"}],
        "dependencies": [],
    },
    {
        "plan_id": "p2",
        "nodes": [
            {"node_id": "a", "node_ref": "lesson"},
            {"node_id": "b", "node_ref": "exercise"},
            {"node_id": "c", "node_ref": "lesson"},
            {"node_id": "d", "node_ref": "exercise"},
        ],
        "dependencies": [
            {"from_node": "a", "to_node": "c"},
            {"from_node": "b", "to_node": "c"},
            {"from_node": "c", "to_node": "d"},
        ],
    },
    {
        "plan_id": "p3",
        "nodes": [
            {"node_id": "a", "node_ref": "lesson"},
            {"node_id": "b", "node_ref": "exercise"},
            {"node_id": "c", "node_ref": "lesson"},
        ],
        "dependencies": [],
    },
    {
        "plan_id": "p4",
        "nodes": [
            {"node_id": "a", "node_ref": "lesson"},
            {"node_id": "b", "node_ref": "exercise"},
        ],
        "dependencies": [],
    },
]


@pytest.mark.parametrize("raw", VALID_CASES)
def test_valid_plan(raw):
    result = _validate(raw)
    assert result.ok is True
    assert result.plan is not None
    assert result.error is None


INVALID_CASES = [
    ({"plan_id": "p1"}, PlanErrorCode.PLAN_SCHEMA_INVALID),
    (
        {"plan_id": "p1", "nodes": [{"node_id": 123, "node_ref": "lesson"}]},
        PlanErrorCode.NODE_FIELD_INVALID,
    ),
    (
        {
            "plan_id": "p1",
            "nodes": [{"node_id": "a", "node_ref": "lesson"}],
            "dependencies": [{"from_node": "a"}],
        },
        PlanErrorCode.DEPENDENCY_FIELD_INVALID,
    ),
    ({"plan_id": "p1", "nodes": [], "dependencies": []}, PlanErrorCode.PLAN_EMPTY),
    (
        {"plan_id": "p1", "nodes": [{"node_id": "   ", "node_ref": "lesson"}]},
        PlanErrorCode.NODE_ID_BLANK,
    ),
    (
        {
            "plan_id": "p1",
            "nodes": [
                {"node_id": "a", "node_ref": "lesson"},
                {"node_id": "a", "node_ref": "exercise"},
            ],
        },
        PlanErrorCode.NODE_ID_DUPLICATE,
    ),
    (
        {"plan_id": "p1", "nodes": [{"node_id": "a", "node_ref": ""}]},
        PlanErrorCode.NODE_REF_BLANK,
    ),
    (
        {"plan_id": "p1", "nodes": [{"node_id": "a", "node_ref": "quiz"}]},
        PlanErrorCode.NODE_REF_UNKNOWN,
    ),
    (
        {
            "plan_id": "p1",
            "nodes": [{"node_id": "a", "node_ref": "lesson"}],
            "dependencies": [{"from_node": "ghost", "to_node": "a"}],
        },
        PlanErrorCode.DEPENDENCY_DANGLING,
    ),
    (
        {
            "plan_id": "p1",
            "nodes": [{"node_id": "a", "node_ref": "lesson"}],
            "dependencies": [{"from_node": "a", "to_node": "a"}],
        },
        PlanErrorCode.DEPENDENCY_SELF_LOOP,
    ),
    (
        {
            "plan_id": "p1",
            "nodes": [
                {"node_id": "a", "node_ref": "lesson"},
                {"node_id": "b", "node_ref": "exercise"},
            ],
            "dependencies": [
                {"from_node": "a", "to_node": "b"},
                {"from_node": "a", "to_node": "b"},
            ],
        },
        PlanErrorCode.DEPENDENCY_DUPLICATE,
    ),
    (
        {
            "plan_id": "p1",
            "nodes": [
                {"node_id": "a", "node_ref": "lesson"},
                {"node_id": "b", "node_ref": "exercise"},
                {"node_id": "c", "node_ref": "lesson"},
            ],
            "dependencies": [
                {"from_node": "a", "to_node": "b"},
                {"from_node": "b", "to_node": "c"},
                {"from_node": "c", "to_node": "a"},
            ],
        },
        PlanErrorCode.DEPENDENCY_CYCLE,
    ),
]


@pytest.mark.parametrize("raw,expected", INVALID_CASES)
def test_invalid_plan(raw, expected):
    result = _validate(raw)
    assert result.ok is False
    assert result.plan is None
    assert result.error is not None
    assert result.error.code is expected


def test_missing_whitelist_raises():
    raw = {"plan_id": "p1", "nodes": [{"node_id": "a", "node_ref": "lesson"}]}
    with pytest.raises(ValidatorConfigError):
        validate_plan(raw, None)


def test_deterministic_cycle():
    raw = {
        "plan_id": "p1",
        "nodes": [
            {"node_id": "a", "node_ref": "lesson"},
            {"node_id": "b", "node_ref": "exercise"},
            {"node_id": "c", "node_ref": "lesson"},
        ],
        "dependencies": [
            {"from_node": "a", "to_node": "b"},
            {"from_node": "b", "to_node": "c"},
            {"from_node": "c", "to_node": "a"},
        ],
    }
    for _ in range(10):
        result = _validate(raw)
        assert result.ok is False
        assert result.error is not None
        assert result.error.code is PlanErrorCode.DEPENDENCY_CYCLE


def test_no_mutation():
    raw = {
        "plan_id": "p1",
        "nodes": [{"node_id": "a", "node_ref": "lesson"}],
        "dependencies": [{"from_node": "ghost", "to_node": "a"}],
    }
    snapshot = copy.deepcopy(raw)
    _validate(raw)
    assert raw == snapshot

_FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures" / "plan"


def _load_fixture(name: str):
    return json.loads((_FIXTURE_DIR / name).read_text(encoding="utf-8"))


def test_extra_top_level_field_rejected():
    result = validate_plan(_load_fixture("illegal_extra_field.json"), WHITELIST)
    assert result.ok is False
    assert result.error is not None
    assert result.error.code is PlanErrorCode.PLAN_SCHEMA_INVALID
    assert "unexpected" in (result.error.location or "")


def test_extra_node_field_rejected():
    raw = {
        "plan_id": "p1",
        "nodes": [{"node_id": "a", "node_ref": "lesson", "foo": 1}],
        "dependencies": [],
    }
    result = _validate(raw)
    assert result.ok is False
    assert result.error is not None
    assert result.error.code is PlanErrorCode.NODE_FIELD_INVALID
    assert result.error.location == "nodes[0].foo"


def test_extra_dependency_field_rejected():
    raw = {
        "plan_id": "p1",
        "nodes": [
            {"node_id": "a", "node_ref": "lesson"},
            {"node_id": "b", "node_ref": "lesson"},
        ],
        "dependencies": [{"from_node": "a", "to_node": "b", "bar": 1}],
    }
    result = _validate(raw)
    assert result.ok is False
    assert result.error is not None
    assert result.error.code is PlanErrorCode.DEPENDENCY_FIELD_INVALID
    assert "bar" in (result.error.location or "")


def test_empty_whitelist_returns_config_error():
    # legal_min.json 结构合法；与空集组合后应失败，而非期望通过。
    result = validate_plan(_load_fixture("legal_min.json"), set())
    assert result.ok is False
    assert result.error is not None
    assert result.error.code is PlanErrorCode.CONFIG_EMPTY_WHITELIST
    assert result.error.location == "workflow"


def test_blank_whitelist_returns_config_error():
    result = validate_plan(_load_fixture("legal_min.json"), {" "})
    assert result.ok is False
    assert result.error is not None
    assert result.error.code is PlanErrorCode.CONFIG_EMPTY_WHITELIST
    assert result.error.location == "workflow"