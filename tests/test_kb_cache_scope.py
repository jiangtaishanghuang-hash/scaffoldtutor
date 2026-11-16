"""T10 范围摘要：同身份稳定、跨班/跨角色互异（附录 A ⑤）。"""

from __future__ import annotations

from api.auth.models import Principal, Role
from api.kb.scope import scope_digest


def _student(user_id: str, class_id: str) -> Principal:
    return Principal(
        user_id=user_id,
        username=user_id,
        display_name=user_id,
        role=Role.STUDENT,
        class_id=class_id,
        class_name="班级",
    )


def _teacher(user_id: str, class_id: str = "cls-c1") -> Principal:
    return Principal(
        user_id=user_id,
        username=user_id,
        display_name=user_id,
        role=Role.TEACHER,
        class_id=class_id,
        class_name="班级",
    )


def test_same_identity_digest_is_stable():
    principal = _student("usr-s11", "cls-c1")
    assert scope_digest(principal) == scope_digest(principal)


def test_different_classes_differ():
    assert scope_digest(_student("usr-s11", "cls-c1")) != scope_digest(
        _student("usr-s21", "cls-c2")
    )


def test_student_and_teacher_differ():
    assert scope_digest(_student("usr-s11", "cls-c1")) != scope_digest(
        _teacher("usr-t1", "cls-c1")
    )


def test_teachers_differ():
    assert scope_digest(_teacher("usr-t1")) != scope_digest(_teacher("usr-t2"))


def test_digest_shape():
    digest = scope_digest(_student("usr-s11", "cls-c1"))
    assert len(digest) == 16
    assert all(char in "0123456789abcdef" for char in digest)
