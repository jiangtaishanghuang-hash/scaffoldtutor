from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_.-]+$")


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=1, max_length=256)

    @field_validator("username")
    @classmethod
    def _normalize_username(cls, value: str) -> str:
        stripped = value.strip()
        if not 3 <= len(stripped) <= 64:
            raise ValueError("must be between 3 and 64 characters")
        if USERNAME_PATTERN.fullmatch(stripped) is None:
            raise ValueError("contains unsupported characters")
        return stripped


class UserInfo(BaseModel):
    user_id: str
    username: str
    display_name: str
    role: Literal["student", "teacher"]
    class_id: str
    class_name: str


class LoginResponse(BaseModel):
    user: UserInfo


class MeResponse(BaseModel):
    user: UserInfo


class LogoutResponse(BaseModel):
    ok: bool


class ClassInfo(BaseModel):
    class_id: str
    name: str


class ClassDetail(BaseModel):
    class_id: str
    name: str
    teacher_id: str


class ClassListResponse(BaseModel):
    classes: list[ClassInfo]


class ClassDetailResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    class_: ClassDetail = Field(alias="class")


class StudentInfo(BaseModel):
    user_id: str
    username: str
    display_name: str


class StudentListResponse(BaseModel):
    students: list[StudentInfo]