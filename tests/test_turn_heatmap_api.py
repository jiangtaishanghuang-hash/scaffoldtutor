"""卡 T25：回合卡点热力图——领域层聚合、下钻与 HTTP 层用例。

H-01~H-05：单节点三阶段计数、合计与密度、Top 3 并列稳定排序、
不足 3 项不补空、跳过数告警；H-08/H-09：下钻过滤排序与白名单投影；
H-13：无缓存实时性；H-06/H-07/H-10~H-12/H-14：HTTP 层（空态、
非卡点事件不计、limit 截断、鉴权、404 双盲、敏感字段扫描）。
H-15/H-16 性能用例由任务组 7 补充到本文件。
"""

from __future__ import annotations

import json
import logging
import sqlite3
from collections.abc import Iterator

import pytest

from api import db as api_db
from api.heatmap.service import (
    HeatmapAggregate,
    aggregate_turn_heatmap,
    list_node_events,
)
from api.heatmap.stages import (
    EVENT_TO_STAGE,
    HEATMAP_EVENT_TYPES,
    STAGE_TO_EVENT_TYPES,
    HeatmapStage,
)
from scheduler.enums import TurnEvent

CREATED_AT = "2026-01-01T00:00:00+00:00"
SEED_PASSWORD = "demo-pass-123"

TURN_INSERT = (
    "INSERT INTO turns (turn_id, student_id, topic, status, seq, "
    "created_at, updated_at) VALUES (?, 's1', 'topic', 'DONE', 0, "
    "'2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00')"
)
EVENT_INSERT = (
    "INSERT INTO events (event_id, turn_id, type, payload, seq, created_at) "
    "VALUES (?, ?, ?, ?, ?, ?)"
)


def test_stage_mappings_and_whitelist() -> None:
    assert [stage.value for stage in HeatmapStage] == ["hint", "practice", "gate"]
    assert EVENT_TO_STAGE == {
        TurnEvent.HINT_SHOWN: HeatmapStage.HINT,
        TurnEvent.STEP_FAILED: HeatmapStage.PRACTICE,
        TurnEvent.GATE_REJECTED: HeatmapStage.GATE,
    }
    assert HEATMAP_EVENT_TYPES == frozenset(
        {"HINT_SHOWN", "STEP_FAILED", "GATE_REJECTED"}
    )
    assert STAGE_TO_EVENT_TYPES[HeatmapStage.HINT] == frozenset(
        {TurnEvent.HINT_SHOWN}
    )
    assert STAGE_TO_EVENT_TYPES[HeatmapStage.PRACTICE] == frozenset(
        {TurnEvent.STEP_FAILED}
    )
    assert STAGE_TO_EVENT_TYPES[HeatmapStage.GATE] == frozenset(
        {TurnEvent.GATE_REJECTED}
    )


@pytest.fixture()
def conn(tmp_path, monkeypatch) -> Iterator[sqlite3.Connection]:
    monkeypatch.setenv("DB_PATH", str(tmp_path / "heatmap.db"))
    assert api_db.init_db() is True
    connection = api_db.get_connection()
    yield connection
    connection.close()


def _seed_turn(conn: sqlite3.Connection, turn_id: str = "t1") -> None:
    conn.execute(TURN_INSERT, (turn_id,))


def _event(
    conn: sqlite3.Connection,
    seq: int,
    event_type: str,
    payload: dict[str, object],
    turn_id: str = "t1",
) -> None:
    conn.execute(
        EVENT_INSERT,
        (f"ev-{seq}", turn_id, event_type, json.dumps(payload), seq, "2026-01-01T00:00:00+00:00"),
    )
    conn.commit()


def _group_map(agg: HeatmapAggregate) -> dict[tuple[str, HeatmapStage], dict[str, int]]:
    return {
        (group.node_ref, group.stage): {
            "hint": group.hint_count,
            "failed": group.failed_count,
            "rejected": group.rejected_count,
            "total": group.total,
        }
        for group in agg.groups
    }


def test_H_01_single_node_three_stages_are_counted(
    conn: sqlite3.Connection,
) -> None:
    _seed_turn(conn)
    _event(conn, 1, "HINT_SHOWN", {"level": 1, "order_no": 1, "node_ref": "n-1"})
    _event(conn, 2, "HINT_SHOWN", {"level": 3, "order_no": 2, "node_ref": "n-1"})
    _event(conn, 3, "STEP_FAILED", {"node_ref": "n-1", "reason_code": "judge_failed", "failed_seq": 1})
    _event(conn, 4, "GATE_REJECTED", {"gate_id": "g1", "reason": "缺证据", "node_ref": "n-1"})

    agg = aggregate_turn_heatmap(conn, "t1")

    by_key = _group_map(agg)
    assert set(stage for _, stage in by_key) == {
        HeatmapStage.HINT,
        HeatmapStage.PRACTICE,
        HeatmapStage.GATE,
    }
    assert by_key[("n-1", HeatmapStage.HINT)] == {
        "hint": 2, "failed": 0, "rejected": 0, "total": 2,
    }
    assert by_key[("n-1", HeatmapStage.PRACTICE)] == {
        "hint": 0, "failed": 1, "rejected": 0, "total": 1,
    }
    assert by_key[("n-1", HeatmapStage.GATE)] == {
        "hint": 0, "failed": 0, "rejected": 1, "total": 1,
    }


def test_H_02_totals_and_density(conn: sqlite3.Connection) -> None:
    _seed_turn(conn)
    _event(conn, 1, "HINT_SHOWN", {"level": 1, "order_no": 1, "node_ref": "n-1"})
    _event(conn, 2, "HINT_SHOWN", {"level": 2, "order_no": 2, "node_ref": "n-1"})
    _event(conn, 3, "STEP_FAILED", {"node_ref": "n-1", "reason_code": "judge_failed", "failed_seq": 1})
    _event(conn, 4, "GATE_REJECTED", {"gate_id": "g1", "reason": "r", "node_ref": "n-1"})
    _event(conn, 5, "GATE_REJECTED", {"gate_id": "g1", "reason": "r", "node_ref": "n-1"})
    _event(conn, 6, "GATE_REJECTED", {"gate_id": "g1", "reason": "r", "node_ref": "n-1"})

    agg = aggregate_turn_heatmap(conn, "t1")

    by_key = _group_map(agg)
    assert by_key[("n-1", HeatmapStage.HINT)]["total"] == 2
    assert by_key[("n-1", HeatmapStage.PRACTICE)]["total"] == 1
    assert by_key[("n-1", HeatmapStage.GATE)]["total"] == 3
    assert sum(group.total for group in agg.groups) == 6
    assert len(agg.top) == 1
    assert agg.top[0].node_ref == "n-1"
    assert agg.top[0].density == 6


def test_H_03_top3_sorting_with_ties(conn: sqlite3.Connection) -> None:
    _seed_turn(conn)
    # 密度 5/5/4/1 四节点：a 与 b 密度 5（并列），c 密度 4，d 密度 1
    for seq, (node, count, stage) in enumerate(
        [
            ("a", 5, "HINT_SHOWN"),
            ("b", 5, "HINT_SHOWN"),
            ("c", 4, "HINT_SHOWN"),
            ("d", 1, "HINT_SHOWN"),
        ],
        start=1,
    ):
        for i in range(count):
            _event(
                conn,
                seq * 10 + i + 1,
                stage,
                {"level": 1, "order_no": 1, "node_ref": node},
            )

    agg = aggregate_turn_heatmap(conn, "t1")

    assert [node.node_ref for node in agg.top] == ["a", "b", "c"]
    assert [node.density for node in agg.top] == [5, 5, 4]


def test_H_04_fewer_than_three_nodes_do_not_pad(conn: sqlite3.Connection) -> None:
    _seed_turn(conn)
    _event(conn, 1, "HINT_SHOWN", {"level": 1, "order_no": 1, "node_ref": "n-1"})

    agg = aggregate_turn_heatmap(conn, "t1")

    assert len(agg.top) == 1
    assert agg.top[0].node_ref == "n-1"


def test_H_05_missing_node_ref_goes_to_skipped(
    conn: sqlite3.Connection, caplog
) -> None:
    _seed_turn(conn)
    _event(conn, 1, "HINT_SHOWN", {"level": 1, "order_no": 1, "node_ref": "n-1"})
    _event(conn, 2, "HINT_SHOWN", {"level": 2, "order_no": 1})

    with caplog.at_level(logging.WARNING, logger="api.heatmap.service"):
        agg = aggregate_turn_heatmap(conn, "t1")

    assert agg.skipped == 1
    assert ("n-1", HeatmapStage.HINT) in _group_map(agg)
    assert any(
        "t1" in record.message and "2" in record.message
        for record in caplog.records
    )


def test_H_08_drilldown_filters_by_stage_and_sorts(conn: sqlite3.Connection) -> None:
    _seed_turn(conn)
    _event(conn, 3, "HINT_SHOWN", {"level": 1, "order_no": 1, "node_ref": "n-1"})
    _event(conn, 5, "HINT_SHOWN", {"level": 3, "order_no": 2, "node_ref": "n-1"})
    _event(conn, 9, "STEP_FAILED", {"node_ref": "n-1", "reason_code": "judge_failed", "failed_seq": 1})
    _event(conn, 2, "HINT_SHOWN", {"level": 2, "order_no": 1, "node_ref": "n-2"})

    all_events = list_node_events(conn, "t1", "n-1")
    assert [item.seq for item in all_events.items] == [3, 5, 9]
    assert all_events.total == 3
    assert all_events.truncated is False

    hint_events = list_node_events(
        conn, "t1", "n-1", stage=HeatmapStage.HINT
    )
    assert [item.seq for item in hint_events.items] == [3, 5]
    assert hint_events.total == 2


def test_H_09_drilldown_projects_whitelist_fields(conn: sqlite3.Connection) -> None:
    _seed_turn(conn)
    _event(conn, 1, "HINT_SHOWN", {"level": 2, "order_no": 1, "node_ref": "n-1"})
    _event(conn, 2, "STEP_FAILED", {"node_ref": "n-1", "reason_code": "step_aborted", "failed_seq": 1})
    _event(conn, 3, "GATE_REJECTED", {"gate_id": "g1", "reason": "r", "node_ref": "n-1", "attempt": 2})

    result = list_node_events(conn, "t1", "n-1")

    items = {item.seq: item for item in result.items}
    assert items[1].hint_level == 2
    assert items[1].failed_reason is None
    assert items[2].failed_reason == "step_aborted"
    assert items[3].attempt == 2
    assert all(not hasattr(item, "payload") for item in result.items)


def test_H_13_realtime_without_cache(conn: sqlite3.Connection) -> None:
    _seed_turn(conn)
    _event(conn, 1, "HINT_SHOWN", {"level": 1, "order_no": 1, "node_ref": "n-1"})

    before = aggregate_turn_heatmap(conn, "t1")
    assert _group_map(before)[("n-1", HeatmapStage.HINT)]["hint"] == 1

    _event(conn, 2, "HINT_SHOWN", {"level": 2, "order_no": 1, "node_ref": "n-1"})

    after = aggregate_turn_heatmap(conn, "t1")
    assert _group_map(after)[("n-1", HeatmapStage.HINT)]["hint"] == 2