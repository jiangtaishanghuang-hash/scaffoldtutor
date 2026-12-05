"""卡 2（T-03/T-04/T-15）：存量库升级。

旧库的 events 只有 6 个类型、gates 没有 order_no。SQLite 不能给已有表加 CHECK，
所以 events 必须"改名 → 按新 schema 重建 → 回填 → 删旧表"，并且原有事件一条不能丢。
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from api import db as api_db
from api.db import missing_enum_checks
from models import TurnStatus
from scheduler.enums import TurnEvent


def _sql_values(values: object) -> str:
    return ", ".join(f"'{member.value}'" for member in values)  # type: ignore[attr-defined]


def _legacy_sql() -> str:
    # events 只认最早的 6 个类型；gates 没有 order_no（T-04 的缺口）。
    old_events = list(TurnEvent)[:6]
    return f"""
    CREATE TABLE schema_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
    CREATE TABLE turns (
        turn_id TEXT PRIMARY KEY,
        student_id TEXT NOT NULL,
        topic TEXT NOT NULL,
        status TEXT NOT NULL
            CHECK (status IN ({_sql_values(TurnStatus)})),
        seq INTEGER NOT NULL DEFAULT 0,
        plan_version INTEGER,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );
    CREATE TABLE events (
        event_id TEXT PRIMARY KEY,
        turn_id TEXT NOT NULL,
        type TEXT NOT NULL CHECK (type IN ({_sql_values(old_events)})),
        payload TEXT NOT NULL,
        seq INTEGER NOT NULL,
        created_at TEXT NOT NULL,
        UNIQUE (turn_id, seq)
    );
    CREATE INDEX idx_events_turn_seq ON events(turn_id, seq);
    CREATE INDEX idx_events_turn_type_created ON events(turn_id, type, created_at);
    CREATE TABLE gates (
        gate_id TEXT PRIMARY KEY,
        turn_id TEXT NOT NULL,
        state TEXT NOT NULL DEFAULT 'PENDING_GATE',
        submitted_at TEXT,
        payload_ref TEXT
    );
    CREATE TABLE steps (
        step_id TEXT PRIMARY KEY,
        turn_id TEXT NOT NULL,
        node_ref TEXT,
        status TEXT NOT NULL CHECK (status IN ('PENDING', 'RUNNING', 'DONE')),
        order_no INTEGER NOT NULL,
        created_at TEXT NOT NULL
    );
    """


def _build_legacy(path: Path) -> None:
    conn = sqlite3.connect(str(path))
    try:
        conn.executescript(_legacy_sql())
        conn.execute(
            "INSERT INTO turns (turn_id, student_id, topic, status, seq, "
            "created_at, updated_at) VALUES ('t1', 's1', 'topic', ?, 1, "
            "'2026-01-01', '2026-01-01')",
            (TurnStatus.RUNNING.value,),
        )
        conn.execute(
            "INSERT INTO events (event_id, turn_id, type, payload, seq, created_at) "
            "VALUES ('ev-old', 't1', 'TURN_CREATED', '{}', 1, '2026-01-01')"
        )
        conn.commit()
    finally:
        conn.close()


def test_legacy_events_table_is_rebuilt_and_rows_survive(
    tmp_path: Path, monkeypatch
) -> None:
    db_path = tmp_path / "legacy.db"
    _build_legacy(db_path)
    monkeypatch.setenv("DB_PATH", str(db_path))

    assert api_db.init_db() is True

    conn = api_db.get_connection()
    try:
        assert missing_enum_checks(conn) == []

        events_sql = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'events'"
        ).fetchone()["sql"]
        assert "HINT_SHOWN" in events_sql
        assert "STEP_CREATED" in events_sql
        assert "STEP_FAILED" in events_sql

        # 旧事件一条不少，且没有遗留的 events_legacy 影子表。
        assert conn.execute("SELECT COUNT(*) AS n FROM events").fetchone()["n"] == 1
        assert conn.execute(
            "SELECT COUNT(*) AS n FROM sqlite_master "
            "WHERE type = 'table' AND name = 'events_legacy'"
        ).fetchone()["n"] == 0
        # 索引由 schema.sql 重建，名字不能丢。
        assert conn.execute(
            "SELECT COUNT(*) AS n FROM sqlite_master "
            "WHERE type = 'index' AND name = 'idx_events_turn_seq'"
        ).fetchone()["n"] == 1

        # T-04：存量 gates 补上 order_no，否则 ux_gates_turn_order 建不出来。
        columns = {
            str(row["name"])
            for row in conn.execute("PRAGMA table_info(gates)").fetchall()
        }
        assert "order_no" in columns
        assert conn.execute(
            "SELECT COUNT(*) AS n FROM sqlite_master "
            "WHERE type = 'index' AND name = 'ux_gates_turn_order'"
        ).fetchone()["n"] == 1
    finally:
        conn.close()


def test_migration_is_idempotent(tmp_path: Path, monkeypatch) -> None:
    db_path = tmp_path / "legacy.db"
    _build_legacy(db_path)
    monkeypatch.setenv("DB_PATH", str(db_path))

    assert api_db.init_db() is True
    assert api_db.init_db() is True  # 第二次启动不应再次搬表

    conn = api_db.get_connection()
    try:
        assert conn.execute("SELECT COUNT(*) AS n FROM events").fetchone()["n"] == 1
    finally:
        conn.close()


def test_existing_path_adjustments_get_empty_preference_snapshot(
    tmp_path: Path, monkeypatch
) -> None:
    db_path = tmp_path / "path_adjustments_legacy.db"
    monkeypatch.setenv("DB_PATH", str(db_path))
    assert api_db.init_db() is True
    conn = sqlite3.connect(str(db_path))
    try:
        conn.executescript(
            "DROP TABLE path_adjustments;"
            "CREATE TABLE path_adjustments ("
            "adjustment_id TEXT PRIMARY KEY CHECK (length(trim(adjustment_id)) > 0), "
            "turn_id TEXT NOT NULL REFERENCES turns(turn_id), version INTEGER NOT NULL, "
            "state TEXT NOT NULL, actions TEXT NOT NULL, summary_snapshot TEXT NOT NULL, "
            "created_by TEXT NOT NULL, created_at TEXT NOT NULL, decided_by TEXT, "
            "decided_at TEXT, note TEXT, "
            "CHECK (state = 'proposed' OR (decided_by IS NOT NULL AND decided_at IS NOT NULL)));"
        )
        conn.commit()
    finally:
        conn.close()

    assert api_db.init_db() is True
    assert api_db.init_db() is True

    conn = api_db.get_connection()
    try:
        columns = {
            str(row["name"])
            for row in conn.execute("PRAGMA table_info(path_adjustments)").fetchall()
        }
        assert "preference_snapshot" in columns
        default = conn.execute(
            "SELECT dflt_value FROM pragma_table_info('path_adjustments') "
            "WHERE name = 'preference_snapshot'"
        ).fetchone()
        assert default["dflt_value"] == "'{}'"
    finally:
        conn.close()


def test_existing_evaluations_get_empty_evidence_pins_idempotently(
    tmp_path: Path, monkeypatch
) -> None:
    db_path = tmp_path / "evaluations_legacy.db"
    monkeypatch.setenv("DB_PATH", str(db_path))
    assert api_db.init_db() is True

    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("DROP TABLE evaluations")
        conn.execute(
            "CREATE TABLE evaluations ("
            "evaluation_id TEXT PRIMARY KEY, turn_id TEXT NOT NULL, "
            "state TEXT NOT NULL, source TEXT NOT NULL, score INTEGER, "
            "comment TEXT, feedback TEXT, "
            "evidence_refs TEXT NOT NULL DEFAULT '[]', "
            "invalidated_reason TEXT, ai_score INTEGER, "
            "degraded INTEGER NOT NULL DEFAULT 0, degrade_reason TEXT, "
            "evidence_hit_rate REAL, created_by TEXT NOT NULL, "
            "created_at TEXT NOT NULL, updated_at TEXT NOT NULL, "
            "confirmed_by TEXT, confirmed_at TEXT)"
        )
        conn.execute(
            "INSERT INTO evaluations (evaluation_id, turn_id, state, source, "
            "evidence_refs, created_by, created_at, updated_at) "
            "VALUES ('eval-old', 'turn-old', 'draft', 'ai', '[\"E1\"]', "
            "'teacher', '2026-01-01', '2026-01-01')"
        )
        conn.commit()
    finally:
        conn.close()

    assert api_db.init_db() is True
    assert api_db.init_db() is True

    conn = api_db.get_connection()
    try:
        columns = {
            str(row["name"])
            for row in conn.execute("PRAGMA table_info(evaluations)").fetchall()
        }
        assert "evidence_pins" in columns
        row = conn.execute(
            "SELECT evidence_refs, evidence_pins FROM evaluations "
            "WHERE evaluation_id = 'eval-old'"
        ).fetchone()
        assert row["evidence_refs"] == '["E1"]'
        assert row["evidence_pins"] == "[]"
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "UPDATE evaluations SET evidence_pins = 'not-json' "
                "WHERE evaluation_id = 'eval-old'"
            )
    finally:
        conn.close()


def test_existing_submissions_get_nullable_supersedes_id_idempotently(
    tmp_path: Path, monkeypatch
) -> None:
    db_path = tmp_path / "submissions_legacy.db"
    monkeypatch.setenv("DB_PATH", str(db_path))
    assert api_db.init_db() is True

    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("DROP TABLE submissions")
        conn.execute(
            "CREATE TABLE submissions ("
            "submission_id TEXT PRIMARY KEY, turn_id TEXT NOT NULL, "
            "student_id TEXT NOT NULL, node_ref TEXT, content TEXT NOT NULL, "
            "content_sha256 TEXT NOT NULL, char_count INTEGER NOT NULL, "
            "created_at TEXT NOT NULL)"
        )
        conn.execute(
            "INSERT INTO submissions (submission_id, turn_id, student_id, "
            "content, content_sha256, char_count, created_at) "
            "VALUES ('sub-old', 'turn-old', 'student-old', '原提交', "
            "'hash', 3, '2026-01-01')"
        )
        conn.commit()
    finally:
        conn.close()

    assert api_db.init_db() is True
    assert api_db.init_db() is True

    conn = api_db.get_connection()
    try:
        row = conn.execute(
            "SELECT supersedes_id FROM submissions WHERE submission_id = 'sub-old'"
        ).fetchone()
        assert row["supersedes_id"] is None
    finally:
        conn.close()
