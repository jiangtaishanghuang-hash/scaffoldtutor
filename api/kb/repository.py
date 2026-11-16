"""知识库仓储层：全仓唯一的 KB SQL 出口。

约定（由测试守住）：
- 权限片段永远是 WHERE 的最后一段，绑定参数永远追加在末尾；
- 查询只做行映射，不在应用层二次过滤可见性；
- 写入在同一事务内完成，``IntegrityError`` 按约束名分流，不向上抛原始异常。
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Final

from api.auth.models import ScopeClause

ESCAPE_CHAR: Final[str] = "\\"

CARD_COLUMNS = (
    "c.card_id",
    "c.kb_id",
    "c.title",
    "c.content",
    "c.published",
    "c.updated_at",
    "c.owner_teacher_id",
    "c.idempotency_key",
)

LIBRARY_COLUMNS = (
    "k.kb_id",
    "k.owner_teacher_id",
    "k.name",
    "k.created_at",
    "k.updated_at",
    "k.deleted_at",
    "k.idempotency_key",
)


@dataclass(frozen=True, slots=True)
class BuiltQuery:
    sql: str
    params: tuple[object, ...]


@dataclass(frozen=True, slots=True)
class SearchQuery:
    keyword: str
    page: int
    page_size: int
    kb_id: str | None = None


def _escape_like(value: str) -> str:
    return (
        value.replace(ESCAPE_CHAR, ESCAPE_CHAR + ESCAPE_CHAR)
        .replace("%", ESCAPE_CHAR + "%")
        .replace("_", ESCAPE_CHAR + "_")
    )


def like_pattern(keyword: str) -> str:
    return f"%{_escape_like(keyword)}%"


def _build_where(
    keyword: str,
    scope: ScopeClause,
    kb_id: str | None = None,
    include_unpublished: bool = False,
) -> tuple[str, list[object]]:
    """固定顺序装配 WHERE：权限片段永远最后。"""
    clauses = ["1 = 1", "c.deleted_at IS NULL"]
    params: list[object] = []
    if not include_unpublished:
        clauses.append("c.published = 1")
    if keyword:
        pattern = like_pattern(keyword)
        clauses.append(
            "(c.title LIKE ? ESCAPE '\\' OR c.content LIKE ? ESCAPE '\\')"
        )
        params.extend((pattern, pattern))
    if kb_id:
        clauses.append("c.kb_id = ?")
        params.append(kb_id)
    clauses.append(scope.sql_fragment)
    params.extend(scope.params)
    return " WHERE " + " AND ".join(clauses), params


def build_search_sql(query: SearchQuery, scope: ScopeClause) -> BuiltQuery:
    where, params = _build_where(
        query.keyword, scope, kb_id=query.kb_id, include_unpublished=False
    )
    offset = (query.page - 1) * query.page_size
    sql = (
        "SELECT c.card_id, c.kb_id, c.title, "
        "substr(c.content, 1, 200) AS snippet, c.updated_at "
        "FROM kb_cards c"
        f"{where}"
        " ORDER BY c.updated_at DESC, c.card_id ASC"
        " LIMIT ? OFFSET ?"
    )
    return BuiltQuery(sql, (*params, query.page_size, offset))


def build_count_sql(query: SearchQuery, scope: ScopeClause) -> BuiltQuery:
    where, params = _build_where(
        query.keyword, scope, kb_id=query.kb_id, include_unpublished=False
    )
    return BuiltQuery(f"SELECT COUNT(*) AS total FROM kb_cards c{where}", tuple(params))


def build_card_probe(card_id: str, scope: ScopeClause) -> BuiltQuery:
    """按卡片标识探测可见性：参数顺序为 (card_id, *scope.params)。"""
    sql = (
        "SELECT c.card_id FROM kb_cards c"
        " WHERE 1 = 1 AND c.deleted_at IS NULL AND c.published = 1"
        f" AND c.card_id = ? AND {scope.sql_fragment}"
    )
    return BuiltQuery(sql, (card_id, *scope.params))


def fetch_scopes(conn: sqlite3.Connection, kb_id: str) -> list[str]:
    rows = conn.execute(
        "SELECT class_id FROM kb_library_scopes WHERE kb_id = ? ORDER BY class_id",
        (kb_id,),
    ).fetchall()
    return [str(row[0]) for row in rows]


def _scope_snapshot(conn: sqlite3.Connection, kb_id: str) -> str:
    return ",".join(fetch_scopes(conn, kb_id))


def get_library(
    conn: sqlite3.Connection, kb_id: str, owner_teacher_id: str
) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT k.kb_id, k.owner_teacher_id, k.name, k.created_at, "
        "k.updated_at, k.deleted_at, k.idempotency_key "
        "FROM kb_libraries k "
        "WHERE k.kb_id = ? AND k.owner_teacher_id = ? AND k.deleted_at IS NULL",
        (kb_id, owner_teacher_id),
    ).fetchone()


def get_library_by_id(conn: sqlite3.Connection, kb_id: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT k.kb_id, k.owner_teacher_id, k.name, k.created_at, "
        "k.updated_at, k.deleted_at, k.idempotency_key "
        "FROM kb_libraries k WHERE k.kb_id = ? AND k.deleted_at IS NULL",
        (kb_id,),
    ).fetchone()


def list_libraries(
    conn: sqlite3.Connection, owner_teacher_id: str, page: int, page_size: int
) -> tuple[int, list[sqlite3.Row]]:
    total = conn.execute(
        "SELECT COUNT(*) FROM kb_libraries k "
        "WHERE k.owner_teacher_id = ? AND k.deleted_at IS NULL",
        (owner_teacher_id,),
    ).fetchone()[0]
    rows = conn.execute(
        "SELECT k.kb_id, k.owner_teacher_id, k.name, k.created_at, "
        "k.updated_at, k.deleted_at, k.idempotency_key "
        "FROM kb_libraries k "
        "WHERE k.owner_teacher_id = ? AND k.deleted_at IS NULL "
        "ORDER BY k.created_at DESC, k.kb_id ASC LIMIT ? OFFSET ?",
        (owner_teacher_id, page_size, (page - 1) * page_size),
    ).fetchall()
    return int(total), list(rows)


def find_library_by_name(
    conn: sqlite3.Connection, owner_teacher_id: str, name: str
) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT k.kb_id FROM kb_libraries k "
        "WHERE k.owner_teacher_id = ? AND k.name = ? AND k.deleted_at IS NULL",
        (owner_teacher_id, name),
    ).fetchone()


def find_library_by_idempotency(
    conn: sqlite3.Connection, owner_teacher_id: str, idempotency_key: str
) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT k.kb_id, k.name FROM kb_libraries k "
        "WHERE k.owner_teacher_id = ? AND k.idempotency_key = ? "
        "AND k.deleted_at IS NULL",
        (owner_teacher_id, idempotency_key),
    ).fetchone()


def insert_library(
    conn: sqlite3.Connection,
    *,
    kb_id: str,
    owner_teacher_id: str,
    name: str,
    now: str,
    idempotency_key: str | None,
) -> None:
    conn.execute(
        "INSERT INTO kb_libraries "
        "(kb_id, owner_teacher_id, name, created_at, updated_at, idempotency_key) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (kb_id, owner_teacher_id, name, now, now, idempotency_key),
    )


def replace_scopes(
    conn: sqlite3.Connection, kb_id: str, class_ids: list[str]
) -> None:
    """先删后插：保证替换后不出现中间态空范围。"""
    conn.execute("DELETE FROM kb_library_scopes WHERE kb_id = ?", (kb_id,))
    conn.executemany(
        "INSERT INTO kb_library_scopes (kb_id, class_id) VALUES (?, ?)",
        [(kb_id, class_id) for class_id in class_ids],
    )
    conn.execute(
        "UPDATE kb_cards SET scope = ? WHERE kb_id = ? AND deleted_at IS NULL",
        (_scope_snapshot(conn, kb_id), kb_id),
    )


def update_library_name(
    conn: sqlite3.Connection, kb_id: str, name: str, now: str
) -> None:
    conn.execute(
        "UPDATE kb_libraries SET name = ?, updated_at = ? WHERE kb_id = ?",
        (name, now, kb_id),
    )


def touch_library(conn: sqlite3.Connection, kb_id: str, now: str) -> None:
    conn.execute(
        "UPDATE kb_libraries SET updated_at = ? WHERE kb_id = ?", (now, kb_id)
    )


def delete_library(conn: sqlite3.Connection, kb_id: str, now: str) -> None:
    """先逻辑删卡再逻辑删库，同一事务内完成。"""
    conn.execute(
        "UPDATE kb_cards SET deleted_at = ? WHERE kb_id = ? AND deleted_at IS NULL",
        (now, kb_id),
    )
    conn.execute(
        "UPDATE kb_libraries SET deleted_at = ?, updated_at = ? WHERE kb_id = ?",
        (now, now, kb_id),
    )


def get_card(conn: sqlite3.Connection, card_id: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT c.card_id, c.kb_id, c.title, c.content, c.published, "
        "c.updated_at, c.owner_teacher_id, c.idempotency_key "
        "FROM kb_cards c WHERE c.card_id = ? AND c.deleted_at IS NULL",
        (card_id,),
    ).fetchone()


def find_card_by_idempotency(
    conn: sqlite3.Connection, owner_teacher_id: str, idempotency_key: str
) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT c.card_id, c.kb_id FROM kb_cards c "
        "WHERE c.owner_teacher_id = ? AND c.idempotency_key = ? "
        "AND c.deleted_at IS NULL",
        (owner_teacher_id, idempotency_key),
    ).fetchone()


def list_cards(
    conn: sqlite3.Connection, kb_id: str, page: int, page_size: int
) -> tuple[int, list[sqlite3.Row]]:
    total = conn.execute(
        "SELECT COUNT(*) FROM kb_cards c "
        "WHERE c.kb_id = ? AND c.deleted_at IS NULL",
        (kb_id,),
    ).fetchone()[0]
    rows = conn.execute(
        "SELECT c.card_id, c.kb_id, c.title, c.content, c.published, "
        "c.updated_at, c.owner_teacher_id, c.idempotency_key "
        "FROM kb_cards c WHERE c.kb_id = ? AND c.deleted_at IS NULL "
        "ORDER BY c.updated_at DESC, c.card_id ASC LIMIT ? OFFSET ?",
        (kb_id, page_size, (page - 1) * page_size),
    ).fetchall()
    return int(total), list(rows)


def insert_card(
    conn: sqlite3.Connection,
    *,
    card_id: str,
    kb_id: str,
    title: str,
    content: str,
    published: int,
    now: str,
    owner_teacher_id: str,
    idempotency_key: str | None,
) -> None:
    conn.execute(
        "INSERT INTO kb_cards "
        "(card_id, kb_id, title, content, scope, updated_at, "
        " owner_teacher_id, published, idempotency_key) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            card_id,
            kb_id,
            title,
            content,
            _scope_snapshot(conn, kb_id),
            now,
            owner_teacher_id,
            published,
            idempotency_key,
        ),
    )


def update_card(
    conn: sqlite3.Connection,
    card_id: str,
    *,
    title: str,
    content: str,
    published: int,
    now: str,
) -> None:
    conn.execute(
        "UPDATE kb_cards SET title = ?, content = ?, published = ?, updated_at = ? "
        "WHERE card_id = ?",
        (title, content, published, now, card_id),
    )


def delete_card(conn: sqlite3.Connection, card_id: str, now: str) -> None:
    conn.execute(
        "UPDATE kb_cards SET deleted_at = ?, updated_at = ? WHERE card_id = ?",
        (now, now, card_id),
    )


def count_rows(conn: sqlite3.Connection, built: BuiltQuery) -> int:
    row = conn.execute(built.sql, built.params).fetchone()
    return int(row[0]) if row is not None else 0


def fetch_rows(
    conn: sqlite3.Connection, built: BuiltQuery
) -> list[sqlite3.Row]:
    return list(conn.execute(built.sql, built.params).fetchall())


__all__ = [
    "BuiltQuery",
    "SearchQuery",
    "like_pattern",
    "build_search_sql",
    "build_count_sql",
    "build_card_probe",
    "fetch_scopes",
    "get_library",
    "get_library_by_id",
    "list_libraries",
    "find_library_by_name",
    "find_library_by_idempotency",
    "insert_library",
    "replace_scopes",
    "update_library_name",
    "touch_library",
    "delete_library",
    "get_card",
    "find_card_by_idempotency",
    "list_cards",
    "insert_card",
    "update_card",
    "delete_card",
    "count_rows",
    "fetch_rows",
]
