"""B4/B6 指标报表：三小节各自从真实产物复算，且有可复算的最小样本。"""

from __future__ import annotations

import importlib.util
import json
import os
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture()
def report():
    spec = importlib.util.spec_from_file_location(
        "metrics_report", ROOT / "scripts" / "metrics_report.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["metrics_report"] = module
    spec.loader.exec_module(module)
    return module


def _seed(db_path: Path) -> None:
    from api import db as api_db

    os.environ["DB_PATH"] = str(db_path)
    api_db.init_db()
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON")
    now = "2026-01-01T00:00:00+00:00"
    with conn:
        conn.execute(
            "INSERT INTO classes (class_id, name, teacher_id, created_at) "
            "VALUES ('c-1', '一班', 't-1', ?)",
            (now,),
        )
        conn.execute(
            "INSERT INTO accounts (user_id, username, display_name, role, class_id, "
            "password_digest, created_at) VALUES ('s-1', 'stu01', '学生一', "
            "'student', 'c-1', 'x', ?)",
            (now,),
        )
        conn.execute(
            "INSERT INTO turns (turn_id, student_id, topic, status, seq, created_at, "
            "updated_at) VALUES ('t-1', 's-1', '题目', 'RUNNING', 0, ?, ?)",
            (now, now),
        )
        for order_no, node_ref in ((1, "n-1"), (2, "n-2")):
            conn.execute(
                "INSERT INTO steps (step_id, turn_id, node_ref, status, order_no, "
                "created_at) VALUES (?, 't-1', ?, 'DONE', ?, ?)",
                (f"s-{order_no}", node_ref, order_no, now),
            )
        # 两份终审完成的评价：起草 33 → 终审 40（差 7，命中）、起草 33 → 终审 90（差 57）。
        for evaluation_id, ai_score, score, refs in (
            ("e-1", 33, 40, ["E1"]),
            ("e-2", 33, 90, ["E1", "E2"]),
        ):
            conn.execute(
                "INSERT INTO evaluations (evaluation_id, turn_id, state, source, "
                "score, ai_score, evidence_refs, created_by, created_at, updated_at, "
                "confirmed_by, confirmed_at) VALUES (?, 't-1', 'confirmed', 'ai', ?, "
                "?, ?, 't-1', ?, ?, 't-1', ?)",
                (evaluation_id, score, ai_score, json.dumps(refs), now, now, now),
            )
    conn.close()


def _write_stats(path: Path, records: list[dict]) -> None:
    path.write_text(
        "\n".join(json.dumps(item, ensure_ascii=False) for item in records) + "\n",
        encoding="utf-8",
    )


def test_eval_metrics_recompute_diff_and_group_by_node(report, tmp_path):
    db_path = tmp_path / "metrics.db"
    _seed(db_path)

    metrics = report.eval_metrics(str(db_path))

    assert metrics.sample == 2
    assert metrics.mean_abs_diff == 32.0  # (|7| + |57|) / 2
    assert metrics.max_abs_diff == 57
    assert metrics.hit_rate == 0.5  # 只有一份 |差| ≤ 10
    # E1 命中两份、E2 只命中一份
    assert sorted(metrics.by_node) == ["n-1", "n-2"]
    assert len(metrics.by_node["n-1"]) == 2
    assert len(metrics.by_node["n-2"]) == 1


def test_cost_metrics_aggregate_stage_tiers_and_cache(report, tmp_path):
    stats = tmp_path / "stats.jsonl"
    _write_stats(
        stats,
        [
            {"stage": "plan", "tier": "large", "cache": "miss", "model_calls": 1,
             "input_tokens": 100, "output_tokens": 20},
            {"stage": "plan", "tier": "large", "cache": "hit", "model_calls": 0,
             "input_tokens": None, "output_tokens": None},
            {"stage": "hint", "tier": "small", "cache": "negative_hit",
             "model_calls": 0, "input_tokens": None, "output_tokens": None},
        ],
    )

    metrics, problems = report._read_stats(stats)

    assert problems == []
    assert metrics.requests == 3
    assert metrics.model_calls == 1
    assert metrics.tokens_in == 100
    assert metrics.tokens_out == 20
    assert metrics.tier_usage["large"] == 2
    # 命中率只看 hit / miss，负命中不进分母
    assert dict(metrics.stage_cache["plan"]) == {"miss": 1, "hit": 1}


def test_cost_metrics_missing_log_reports_no_data(report, tmp_path):
    metrics, problems = report._read_stats(tmp_path / "absent.jsonl")

    assert metrics.requests == 0
    assert problems == []


def test_trim_metrics_is_deterministic_and_monotonic(report):
    first = report.trim_metrics()
    second = report.trim_metrics()

    assert first == second
    assert [row[0] for row in first] == list(report.TRIM_BUDGETS)
    dropped = [row[1] for row in first]
    kept = [row[2] for row in first]
    assert dropped == sorted(dropped, reverse=True)
    assert kept == sorted(kept)
    assert all(row[1] + row[2] == 20 for row in first)
