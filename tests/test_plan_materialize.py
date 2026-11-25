"""卡 2（T-08/T-09）：计划版本 → 执行图（steps）材料化。

覆盖三件事：
- 拓扑序材料化出稳定的 order_no；
- 重复材料化不推翻已有进度（ALREADY_MATERIALIZED）；
- 空计划 / 坏内容 / 有环的依赖图各自给出可解释的 reason。
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator

import pytest

from api import db as api_db
from plan_version import store
from plan_version.bootstrap import bootstrap_initial_version
from plan_version.enums import ApplyReason, MaterializeReason
from plan_version.materialize import materialize_plan

TURN_INSERT = (
    "INSERT INTO turns (turn_id, student_id, topic, status, seq, "
    "created_at, updated_at) VALUES (?, 's1', 'topic', ?, 0, "
    "'2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00')"
)
NOW = "2026-01-01T00:00:00+00:00"


@pytest.fixture()
def conn(tmp_path, monkeypatch) -> Iterator[sqlite3.Connection]:
    monkeypatch.setenv("DB_PATH", str(tmp_path / "materialize.db"))
    assert api_db.init_db() is True
    connection = api_db.get_connection()
    connection.execute(TURN_INSERT, ("t1", "READY"))
    yield connection
    connection.close()


def _plan(
    nodes: list[tuple[str, str]],
    dependencies: list[tuple[str, str]] | None = None,
) -> str:
    return json.dumps(
        {
            "plan_id": "plan-1",
            "nodes": [
                {"node_id": node_id, "node_ref": node_ref, "title": node_id}
                for node_id, node_ref in nodes
            ],
            "dependencies": [
                {"from_node": source, "to_node": target}
                for source, target in (dependencies or [])
            ],
        },
        ensure_ascii=False,
    )


def _event_types(conn: sqlite3.Connection) -> list[str]:
    rows = conn.execute(
        "SELECT type FROM events WHERE turn_id = 't1' ORDER BY seq"
    ).fetchall()
    return [str(row["type"]) for row in rows]


def test_materializes_in_topological_order(conn: sqlite3.Connection) -> None:
    # 计划里的书写顺序是 b, a, c；依赖要求 a 先于 b。
    content = _plan(
        [("b", "E-1"), ("a", "E-2"), ("c", "E-3")],
        [("a", "b")],
    )

    outcome = materialize_plan(conn, turn_id="t1", version=1, plan_content=content)

    assert outcome.reason is MaterializeReason.MATERIALIZED
    assert outcome.materialized is True
    assert outcome.steps_created == 3
    steps = store.list_steps(conn, "t1")
    assert [(step.node_ref, step.order_no) for step in steps] == [
        ("E-2", 1),
        ("E-1", 2),
        ("E-3", 3),
    ]
    # 一步一条事件，序号连续，且 turns.seq 与事件数同步。
    assert _event_types(conn) == ["STEP_CREATED"] * 3
    seqs = [
        int(row["seq"])
        for row in conn.execute(
            "SELECT seq FROM events WHERE turn_id = 't1' ORDER BY seq"
        ).fetchall()
    ]
    assert seqs == [1, 2, 3]
    row = conn.execute("SELECT seq FROM turns WHERE turn_id = 't1'").fetchone()
    assert int(row["seq"]) == 3


def test_second_materialization_keeps_progress(conn: sqlite3.Connection) -> None:
    content = _plan([("a", "E-1"), ("b", "E-2")])
    materialize_plan(conn, turn_id="t1", version=1, plan_content=content)
    conn.execute("UPDATE steps SET status = 'DONE' WHERE node_ref = 'E-1'")

    outcome = materialize_plan(conn, turn_id="t1", version=2, plan_content=content)

    assert outcome.reason is MaterializeReason.ALREADY_MATERIALIZED
    assert outcome.steps_created == 0
    steps = store.list_steps(conn, "t1")
    assert len(steps) == 2
    assert steps[0].status == "DONE"
    assert len(_event_types(conn)) == 2


def test_empty_plan_is_reported(conn: sqlite3.Connection) -> None:
    outcome = materialize_plan(
        conn, turn_id="t1", version=1, plan_content=_plan([])
    )

    assert outcome.reason is MaterializeReason.EMPTY_PLAN
    assert outcome.materialized is False
    assert store.count_steps(conn, "t1") == 0


@pytest.mark.parametrize(
    "content",
    [
        "not-json",
        "[]",
        json.dumps({"plan_id": "plan-1"}),
        json.dumps({"plan_id": "plan-1", "nodes": [{"node_id": "a"}]}),
    ],
)
def test_malformed_content_is_rejected(
    conn: sqlite3.Connection, content: str
) -> None:
    outcome = materialize_plan(conn, turn_id="t1", version=1, plan_content=content)

    assert outcome.reason is MaterializeReason.INVALID_PLAN
    assert store.count_steps(conn, "t1") == 0


def test_dependency_cycle_is_rejected(conn: sqlite3.Connection) -> None:
    content = _plan([("a", "E-1"), ("b", "E-2")], [("a", "b"), ("b", "a")])

    outcome = materialize_plan(conn, turn_id="t1", version=1, plan_content=content)

    assert outcome.reason is MaterializeReason.INVALID_PLAN
    assert store.count_steps(conn, "t1") == 0


def test_bootstrap_materializes_initial_version(conn: sqlite3.Connection) -> None:
    payload = {
        "plan_id": "plan-1",
        "plan_version": 1,
        "nodes": [
            {"node_id": "a", "node_ref": "E-1", "title": None},
            {"node_id": "b", "node_ref": "E-2", "title": None},
        ],
        "dependencies": [{"from_node": "a", "to_node": "b"}],
    }

    outcome = bootstrap_initial_version(conn, "t1", payload)

    assert outcome.applied is True
    assert outcome.reason is ApplyReason.APPLIED
    assert [step.node_ref for step in store.list_steps(conn, "t1")] == ["E-1", "E-2"]
    assert _event_types(conn) == ["STEP_CREATED", "STEP_CREATED"]
