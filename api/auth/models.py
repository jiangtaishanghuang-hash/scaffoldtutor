from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class Role(StrEnum):
    STUDENT = "student"
    TEACHER = "teacher"


@dataclass(frozen=True, slots=True)
class Principal:
    user_id: str
    username: str
    display_name: str
    role: Role
    class_id: str
    class_name: str


@dataclass(frozen=True, slots=True)
class SessionClaims:
    uid: str
    iat: int
    exp: int
    ep: int


@dataclass(frozen=True, slots=True)
class AccountRecord:
    user_id: str
    username: str
    display_name: str
    role: Role
    class_id: str
    password_digest: str
    session_epoch: int
    created_at: str


@dataclass(frozen=True, slots=True)
class ClassRecord:
    class_id: str
    name: str
    teacher_id: str


@dataclass(frozen=True, slots=True)
class StudentBrief:
    user_id: str
    username: str
    display_name: str


@dataclass(frozen=True, slots=True)
class ScopeClause:
    sql_fragment: str
    params: tuple[str, ...]