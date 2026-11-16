"""T10 权限下推：片段装配、末尾参数、空集不被放宽（附录 A ①③④⑩）。"""

from __future__ import annotations

import sqlite3

import pytest

from api import db as api_db
from api.auth.models import Principal, Role
from api.errors import ApiError
from api.kb import repository
from api.kb.scope import kb_scope, scope_digest

STUDENT_C1 = Principal(
    user_id="usr-s11",
    username="student1",
    display_name="学生一",
    role=Role.STUDENT,
    class_id="cls-c1",
    class_name="一班",
)
STUDENT_C2 = Principal(
    user_id="usr-s21",
    username="student3",
    display_name="学生三",
    role=Role.STUDENT,
    class_id="cls-c2",
    class_name="二班",
)
TEACHER = Principal(
    user_id="usr-t1",
    username="teacher1",
    display_name="教师一",
    role=Role.TEACHER,
    class_id="cls-c1",
    class_name="一班",
)


def _insert_card(
    conn: sqlite3.Connection, card_id: str, kb_id: str, *, content: str = "x"
) -> None:
    conn.execute(
        "INSERT INTO kb_cards "
        "(card_id, kb_id, title, content, scope, updated_at, "
        " owner_teacher_id, published) "
        "VALUES (?, ?, ?, ?, '', '2026-01-01T00:00:00+00:00', 'usr-t1', 1)",
        (card_id, kb_id, "标题", content),
    )


@pytest.fixture()
def seeded(auth_db):
    conn = api_db.get_connection()
    try:
        with conn:
            for kb_id, class_id in (("kb-a", "cls-c1"), ("kb-b", "cls-c2")):
                conn.execute(
                    "INSERT INTO kb_libraries "
                    "(kb_id, owner_teacher_id, name, created_at, updated_at) "
                    "VALUES (?, 'usr-t1', ?, 'now', 'now')",
                    (kb_id, kb_id),
                )
                conn.execute(
                    "INSERT INTO kb_library_scopes (kb_id, class_id) VALUES (?, ?)",
                    (kb_id, class_id),
                )
            _insert_card(conn, "card-same", "kb-a")
            _insert_card(conn, "card-other", "kb-b")
    finally:
        conn.close()
    yield


def test_student_fragment_binds_own_class():
    scope = kb_scope(STUDENT_C1)
    assert "kb_library_scopes" in scope.sql_fragment
    assert scope.params == ("cls-c1",)


def test_teacher_fragment_binds_teacher_id():
    scope = kb_scope(TEACHER)
    assert "classes" in scope.sql_fragment
    assert scope.params == ("usr-t1",)


def test_search_sql_ends_with_scope_and_params_tail():
    scope = kb_scope(STUDENT_C1)
    query = repository.SearchQuery(keyword="标题", page=1, page_size=20)
    built = repository.build_search_sql(query, scope)
    assert "published = 1" in built.sql
    before_order = built.sql.split(" ORDER BY ")[0]
    assert before_order.rstrip().endswith(scope.sql_fragment)
    like = repository.like_pattern("标题")
    assert built.params[:2] == (like, like)
    start = 2
    assert built.params[start : start + len(scope.params)] == scope.params
    assert built.params[-2:] == (20, 0)


def test_count_sql_reuses_same_where(seeded):
    scope = kb_scope(STUDENT_C1)
    query = repository.SearchQuery(keyword="标题", page=1, page_size=20)
    search = repository.build_search_sql(query, scope)
    count = repository.build_count_sql(query, scope)
    search_where = search.sql[search.sql.index(" WHERE ") :]
    count_where = count.sql[count.sql.index(" WHERE ") :]
    assert search_where.startswith(count_where)


def test_scope_filters_other_class_cards(seeded):
    scope = kb_scope(STUDENT_C1)
    query = repository.SearchQuery(keyword="标题", page=1, page_size=20)
    conn = api_db.get_connection()
    try:
        rows = repository.fetch_rows(
            conn, repository.build_search_sql(query, scope)
        )
    finally:
        conn.close()
    assert [row["card_id"] for row in rows] == ["card-same"]


def test_removing_scope_widens_result_set(seeded):
    scope = kb_scope(STUDENT_C1)
    query = repository.SearchQuery(keyword="标题", page=1, page_size=20)
    built = repository.build_search_sql(query, scope)
    baseline_sql = (
        "SELECT c.card_id FROM kb_cards c "
        "WHERE 1 = 1 AND c.deleted_at IS NULL AND c.published = 1 "
        "AND (c.title LIKE ? ESCAPE '\\' OR c.content LIKE ? ESCAPE '\\')"
    )
    conn = api_db.get_connection()
    try:
        actual = repository.fetch_rows(conn, built)
        pattern = repository.like_pattern("标题")
        baseline = conn.execute(baseline_sql, (pattern, pattern)).fetchall()
    finally:
        conn.close()
    assert len(baseline) > len(actual)
    assert "card-other" in {row["card_id"] for row in baseline}


def test_empty_scope_returns_no_rows(seeded):
    from api.kb.scope import empty_scope

    query = repository.SearchQuery(keyword="标题", page=1, page_size=20)
    conn = api_db.get_connection()
    try:
        rows = repository.fetch_rows(
            conn, repository.build_search_sql(query, empty_scope())
        )
    finally:
        conn.close()
    assert rows == []


def test_student_without_class_is_rejected():
    orphan = Principal(
        user_id="usr-x",
        username="x",
        display_name="x",
        role=Role.STUDENT,
        class_id="",
        class_name="",
    )
    with pytest.raises(ApiError) as excinfo:
        kb_scope(orphan)
    assert excinfo.value.status_code == 422


def test_scope_digest_is_stable_and_short():
    first = scope_digest(STUDENT_C1)
    assert first == scope_digest(STUDENT_C1)
    assert len(first) == 16
    assert first != scope_digest(STUDENT_C2)
    assert first != scope_digest(TEACHER)
