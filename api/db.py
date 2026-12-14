"""存储初始化与就绪检查（启动路径）。

连接与路径下沉到 `infra/db.py`；本模块只保留"建表 + 就绪探测"，
并为了既有调用方（`api/` 路由、测试）继续导出 `get_connection`。
"""

from __future__ import annotations

import logging
import re
import sqlite3
from pathlib import Path

from api.kb.constants import (
    KB_DENIAL_EVENT_TYPE,
    KB_DENIAL_REASON_VALUES,
    KB_SCHEMA_KEY,
    KB_SCHEMA_VERSION,
    KB_SUBJECT_ROLES,
    KB_TARGET_KINDS,
)
from infra.db import DEFAULT_DB_PATH, get_connection, get_db_path
from models import TurnStatus
from scheduler.enums import StepStatus, TurnEvent

SCHEMA_PATH = Path(__file__).with_name("schema.sql")
SCHEMA_VERSION = "1.0"

logger = logging.getLogger("api.db")

# 枚举列的取值必须与领域枚举一致；新增枚举值时同时改这里和 schema.sql。
# 每张表可以有多个受检列：events 只查 type，plan_versions 将来可加 status/source。
ENUM_CHECKS: dict[str, tuple[tuple[str, tuple[str, ...]], ...]] = {
    "turns": (("status", tuple(status.value for status in TurnStatus)),),
    "steps": (("status", tuple(status.value for status in StepStatus)),),
    "events": (("type", tuple(event.value for event in TurnEvent)),),
}

_ENUM_CHECKS_KEY = "enum_checks"
_ENUM_CHECKS_VERSION = "v8"

# KB 结构自检结果：只由 init_db 写入，请求路径只读；False 时 /api/kb/* 一律 503。
_KB_SCHEMA_OK: bool = True


def _record_schema_version(conn: sqlite3.Connection) -> None:
    row = conn.execute(
        "SELECT value FROM schema_meta WHERE key = ?", ("schema_version",)
    ).fetchone()
    if row is None:
        conn.execute(
            "INSERT INTO schema_meta(key, value) VALUES(?, ?)",
            ("schema_version", SCHEMA_VERSION),
        )
    elif row["value"] != SCHEMA_VERSION:
        logger.warning(
            "schema_version conflict: existing=%s expected=%s; "
            "no destructive change applied",
            row["value"],
            SCHEMA_VERSION,
        )


def _ensure_turns_plan_version_column(conn: sqlite3.Connection) -> None:
    columns = {
        str(row["name"])
        for row in conn.execute("PRAGMA table_info(turns)").fetchall()
    }
    if "plan_version" in columns:
        return
    try:
        conn.execute("ALTER TABLE turns ADD COLUMN plan_version INTEGER")
    except sqlite3.OperationalError as exc:
        if "duplicate column name" not in str(exc).lower():
            raise


def _ensure_turns_client_request_id_column(conn: sqlite3.Connection) -> None:
    columns = {
        str(row["name"])
        for row in conn.execute("PRAGMA table_info(turns)").fetchall()
    }
    if "client_request_id" not in columns:
        try:
            conn.execute("ALTER TABLE turns ADD COLUMN client_request_id TEXT")
        except sqlite3.OperationalError as exc:
            if "duplicate column name" not in str(exc).lower():
                raise
    # 老库补列后必须单独补索引：schema.sql 的 CREATE INDEX 只在建库时生效。
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_turns_student_request "
        "ON turns(student_id, client_request_id) "
        "WHERE client_request_id IS NOT NULL"
    )


_KB_CARD_COLUMNS: tuple[tuple[str, str], ...] = (
    ("owner_teacher_id", "TEXT NOT NULL DEFAULT ''"),
    ("published", "INTEGER NOT NULL DEFAULT 0"),
    ("deleted_at", "TEXT"),
    ("idempotency_key", "TEXT"),
)

_KB_CARD_INDEXES: tuple[tuple[str, str], ...] = (
    (
        "idx_kb_cards_kb_deleted",
        "CREATE INDEX IF NOT EXISTS idx_kb_cards_kb_deleted "
        "ON kb_cards(kb_id, deleted_at)",
    ),
    (
        "idx_kb_cards_owner",
        "CREATE INDEX IF NOT EXISTS idx_kb_cards_owner "
        "ON kb_cards(owner_teacher_id)",
    ),
    (
        "ux_kb_cards_owner_idem",
        "CREATE UNIQUE INDEX IF NOT EXISTS ux_kb_cards_owner_idem "
        "ON kb_cards(owner_teacher_id, idempotency_key) "
        "WHERE idempotency_key IS NOT NULL",
    ),
)


def _ensure_kb_card_columns(conn: sqlite3.Connection) -> None:
    # 老库补列只能走 ALTER TABLE：schema.sql 的 CREATE TABLE 对已存在的表不生效。
    columns = {
        str(row["name"])
        for row in conn.execute("PRAGMA table_info(kb_cards)").fetchall()
    }
    for name, declaration in _KB_CARD_COLUMNS:
        if name in columns:
            continue
        try:
            conn.execute(f"ALTER TABLE kb_cards ADD COLUMN {name} {declaration}")
        except sqlite3.OperationalError as exc:
            if "duplicate column name" not in str(exc).lower():
                raise


def _ensure_kb_indexes(conn: sqlite3.Connection) -> None:
    # 必须先补列再建索引：idempotency_key 缺失时唯一索引无从谈起。
    existing = {
        str(row["name"])
        for row in conn.execute("PRAGMA index_list(kb_cards)").fetchall()
    }
    for name, statement in _KB_CARD_INDEXES:
        if name in existing:
            continue
        conn.execute(statement)


# 老库在 executescript 之前必须先补的列：schema.sql 里的 CREATE INDEX
# 会直接引用这些列，列缺失时整份脚本在建索引处失败，后面的补列迁移就跑不到。
_LEGACY_COLUMN_REPAIRS: tuple[tuple[str, tuple[tuple[str, str], ...]], ...] = (
    (
        "turns",
        (
            ("plan_version", "INTEGER"),
            ("client_request_id", "TEXT"),
            ("require_plan_approval", "INTEGER NOT NULL DEFAULT 0"),
        ),
    ),
    ("kb_libraries", (("deleted_at", "TEXT"), ("idempotency_key", "TEXT"))),
    ("kb_cards", _KB_CARD_COLUMNS),
    # schema.sql 的 ux_gates_turn_order 引用 order_no：老库没有这一列时，
    # executescript 会在建索引处整体失败，后面的迁移都跑不到。
    (
        "gates",
        (
            ("order_no", "INTEGER NOT NULL DEFAULT 0"),
            ("gate_kind", "TEXT NOT NULL DEFAULT 'STEP'"),
        ),
    ),
    # B2 降级草稿：老库没有这三列时，列表/快照的降级标记会直接读不到。
    (
        "evaluations",
        (
            ("degraded", "INTEGER NOT NULL DEFAULT 0"),
            ("degrade_reason", "TEXT"),
            ("evidence_hit_rate", "REAL"),
            ("evidence_pins", "TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(evidence_pins))"),
            # B4 批改差异率：AI 起草分快照，老库补列后历史行为 NULL。
            ("ai_score", "INTEGER"),
        ),
    ),
    ("submissions", (("supersedes_id", "TEXT REFERENCES submissions(submission_id)"),)),
    ("path_adjustments", (("preference_snapshot", "TEXT NOT NULL DEFAULT '{}'"),)),
    (
        "user_preferences",
        (
            ("habit_text", "TEXT NOT NULL DEFAULT '' CHECK (length(habit_text) <= 1000)"),
            ("habit_factors", "TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(habit_factors))"),
        ),
    ),
)


def _add_missing_columns(
    conn: sqlite3.Connection,
    table: str,
    columns: tuple[tuple[str, str], ...],
) -> None:
    """只对已存在的表做最小 ALTER；表不存在时交给 schema.sql 建全。"""
    if _table_sql(conn, table) is None:
        return
    existing = {
        str(row["name"])
        for row in conn.execute(f"PRAGMA table_info({table})").fetchall()
    }
    for name, declaration in columns:
        if name in existing:
            continue
        try:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {declaration}")
        except sqlite3.OperationalError as exc:
            if "duplicate column name" not in str(exc).lower():
                raise


def _repair_legacy_columns(conn: sqlite3.Connection) -> None:
    for table, columns in _LEGACY_COLUMN_REPAIRS:
        _add_missing_columns(conn, table, columns)


def _checked_values(sql: str, column: str) -> list[str] | None:
    pattern = re.compile(
        rf"CHECK\s*\(\s*{re.escape(column)}\s+IN\s*\(([^)]*)\)", re.IGNORECASE
    )
    match = pattern.search(sql)
    if match is None:
        return None
    return [
        token.strip().strip("'\"")
        for token in match.group(1).split(",")
        if token.strip()
    ]


def _has_kb_event_type_check(sql: str) -> bool:
    pattern = re.compile(
        rf"CHECK\s*\(\s*event_type\s*=\s*'{re.escape(KB_DENIAL_EVENT_TYPE)}'\s*\)",
        re.IGNORECASE,
    )
    return pattern.search(sql) is not None


def _check_kb_enums(conn: sqlite3.Connection) -> bool:
    """校验 kb_denied_events 的枚举约束与常量严格一致。

    失败只降级：不抛异常、不改结构，由调用方关掉 KB 门禁。
    """
    sql = _table_sql(conn, "kb_denied_events")
    if sql is None:
        logger.warning("kb_denied_events table missing; knowledge base disabled")
        return False

    problems: list[str] = []
    if not _has_kb_event_type_check(sql):
        problems.append("event_type")
    for column, expected in (
        ("subject_role", KB_SUBJECT_ROLES),
        ("target_kind", KB_TARGET_KINDS),
        ("reason", KB_DENIAL_REASON_VALUES),
    ):
        actual = _checked_values(sql, column)
        if (
            actual is None
            or len(actual) != len(expected)
            or set(actual) != set(expected)
        ):
            problems.append(column)
    if problems:
        logger.warning(
            "kb enum CHECK mismatch on column(s): %s; knowledge base disabled",
            ", ".join(problems),
        )
        return False
    return True


def _record_kb_schema_version(conn: sqlite3.Connection) -> None:
    conn.execute(
        "INSERT INTO schema_meta(key, value) VALUES(?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (KB_SCHEMA_KEY, KB_SCHEMA_VERSION),
    )


def kb_schema_ok() -> bool:
    """知识库结构自检是否通过；False 时 /api/kb/* 一律返回 KB_DISABLED。"""
    return _KB_SCHEMA_OK


def _record_plan_version_step(conn: sqlite3.Connection) -> None:
    row = conn.execute(
        "SELECT value FROM schema_meta WHERE key = ?", ("plan_version_step",)
    ).fetchone()
    if row is None:
        conn.execute(
            "INSERT INTO schema_meta(key, value) VALUES(?, ?)",
            ("plan_version_step", "v1"),
        )


def _table_sql(conn: sqlite3.Connection, table: str) -> str | None:
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)
    ).fetchone()
    return None if row is None else str(row["sql"])


def _has_enum_check(sql: str, column: str) -> bool:
    pattern = re.compile(
        rf"CHECK\s*\(\s*{re.escape(column)}\s+IN\s*\(", re.IGNORECASE
    )
    return pattern.search(sql) is not None


def _enum_columns_ok(
    sql: str, columns: tuple[tuple[str, tuple[str, ...]], ...]
) -> list[str]:
    """返回该表里 CHECK 约束与领域枚举不一致的列名。"""
    problems: list[str] = []
    for column, allowed in columns:
        actual = _checked_values(sql, column)
        if (
            actual is None
            or len(actual) != len(allowed)
            or set(actual) != set(allowed)
        ):
            problems.append(column)
    return problems


def missing_enum_checks(conn: sqlite3.Connection) -> list[str]:
    """返回枚举 CHECK 缺失或过期的表名（表不存在也算缺失）。

    SQLite 的 `ALTER TABLE` 不能加 CHECK，历史库只能重建表来获得约束。
    唯一会自动重建的是 events（T-03）：它的新事件类型是材料化的前提，
    其余表仍只做检测与告警。
    """
    missing: list[str] = []
    for table, columns in ENUM_CHECKS.items():
        sql = _table_sql(conn, table)
        if sql is None or _enum_columns_ok(sql, columns):
            missing.append(table)
    return missing


def _events_enum_outdated(conn: sqlite3.Connection) -> bool:
    sql = _table_sql(conn, "events")
    if sql is None:
        return False
    return bool(_enum_columns_ok(sql, ENUM_CHECKS["events"]))


def _relocate_legacy_events(conn: sqlite3.Connection) -> bool:
    """把枚举过期的 events 表改名让位，等 schema.sql 建出 10 值新表后回填。

    SQLite 不能给已有表加 CHECK，只能用"改名 → 重建 → 回填 → 删旧表"。
    索引要先删：改名后索引名仍被占用，schema.sql 的 CREATE INDEX 会静默沿用。
    """
    if not _events_enum_outdated(conn):
        return False
    for index in ("idx_events_turn_seq", "idx_events_turn_type_created"):
        conn.execute(f"DROP INDEX IF EXISTS {index}")
    conn.execute("ALTER TABLE events RENAME TO events_legacy")
    logger.info(
        "events table relocated for rebuild (%d enum values)", len(TurnEvent)
    )
    return True


def _restore_legacy_events(conn: sqlite3.Connection) -> None:
    # 旧 CHECK 的取值是新集合的子集，回填不会撞约束；真撞了就说明库里
    # 有历史脏数据，让 IntegrityError 冒出来中断启动，而不是悄悄丢事件。
    conn.execute(
        "INSERT INTO events (event_id, turn_id, type, payload, seq, created_at) "
        "SELECT event_id, turn_id, type, payload, seq, created_at FROM events_legacy"
    )
    conn.execute("DROP TABLE events_legacy")
    logger.info("legacy events copied into the rebuilt table")


def _record_enum_checks(conn: sqlite3.Connection) -> None:
    missing = missing_enum_checks(conn)
    state = _ENUM_CHECKS_VERSION if not missing else "pending"
    row = conn.execute(
        "SELECT value FROM schema_meta WHERE key = ?", (_ENUM_CHECKS_KEY,)
    ).fetchone()
    previous = None if row is None else str(row["value"])

    if missing:
        if previous != state:
            logger.warning(
                "enum CHECK constraints missing on table(s): %s; "
                "existing database keeps working, but reject-the-bad-value "
                "protection only applies to newly created databases "
                "(see tech_debt #11)",
                ", ".join(missing),
            )
        conn.execute(
            "INSERT INTO schema_meta(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (_ENUM_CHECKS_KEY, state),
        )
        return

    conn.execute(
        "INSERT INTO schema_meta(key, value) VALUES(?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (_ENUM_CHECKS_KEY, state),
    )
    if previous not in (None, state):
        logger.info("enum CHECK constraints verified (%s)", state)


def init_db() -> bool:
    global _KB_SCHEMA_OK
    _KB_SCHEMA_OK = False
    try:
        schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
        conn = get_connection()
        try:
            # 老库先补列，再整份执行 schema.sql：否则 CREATE INDEX 会引用
            # 尚未补上的列，报 "no such column" 并中断启动。
            _repair_legacy_columns(conn)
            # 枚举过期的 events 必须先腾位置：executescript 里的
            # CREATE TABLE IF NOT EXISTS 不会改动已存在的旧表。
            relocated_events = _relocate_legacy_events(conn)
            conn.executescript(schema_sql)
            if relocated_events:
                _restore_legacy_events(conn)
            _ensure_turns_plan_version_column(conn)
            _ensure_turns_client_request_id_column(conn)
            _ensure_kb_card_columns(conn)
            _ensure_kb_indexes(conn)
            _KB_SCHEMA_OK = _check_kb_enums(conn)
            _record_schema_version(conn)
            _record_plan_version_step(conn)
            _record_enum_checks(conn)
            _record_kb_schema_version(conn)
            # 先落盘再切模式：写入会开隐式事务，事务内 SQLite 拒绝切 WAL，
            # 重复调用 init_db() 时就会报 "cannot change into wal mode"。
            conn.commit()
            # WAL 只在启动（可写）路径开启：读路径不碰它，只读库也能起服务。
            conn.execute("PRAGMA journal_mode = WAL")
        finally:
            conn.close()
        return True
    except Exception as exc:
        logger.error("init_db failed: %s: %s", type(exc).__name__, exc)
        return False


def check_ready() -> bool:
    try:
        conn = get_connection()
        try:
            conn.execute("SELECT 1 FROM schema_meta LIMIT 1")
            # 只读探针证明不了"可写"：取一次写锁再立刻回滚，能同时验证
            # 库可写且当前没有别的写事务把锁占死。
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("ROLLBACK")
        finally:
            conn.close()
        return True
    except Exception as exc:
        logger.error("check_ready failed: %s: %s", type(exc).__name__, exc)
        return False


__all__ = [
    "DEFAULT_DB_PATH",
    "ENUM_CHECKS",
    "SCHEMA_PATH",
    "SCHEMA_VERSION",
    "check_ready",
    "get_connection",
    "get_db_path",
    "init_db",
    "kb_schema_ok",
    "missing_enum_checks",
]
