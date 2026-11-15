"""缓存隔离维度。

隔离是安全要求而不是优化项：缺角色或班级时必须拒绝使用缓存
（`CACHE_KEY_INVALID`），由调用方降级为直连，不得退化成"无隔离复用"。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

from lightweight.errors import LightweightError, LightweightErrorCode

ROLES = frozenset({"student", "teacher"})


@dataclass(frozen=True, slots=True)
class Scope:
    role: str
    class_id: str
    # 允许访问的 kb_id + scope 集合摘要。T10 落地前保持空集，键结构不变。
    kb_scope: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        if self.role not in ROLES:
            raise LightweightError(
                LightweightErrorCode.CACHE_KEY_INVALID, detail="role"
            )
        if not self.class_id.strip():
            raise LightweightError(
                LightweightErrorCode.CACHE_KEY_INVALID, detail="class_id"
            )

    @property
    def class_ref(self) -> str:
        return self.class_id.strip()


def build_scope(
    *,
    role: object,
    class_id: object,
    kb_scope: object = (),
) -> Scope:
    if not isinstance(role, str) or not role.strip():
        raise LightweightError(LightweightErrorCode.CACHE_KEY_INVALID, detail="role")
    if not isinstance(class_id, str) or not class_id.strip():
        raise LightweightError(
            LightweightErrorCode.CACHE_KEY_INVALID, detail="class_id"
        )
    entries: frozenset[str]
    if isinstance(kb_scope, str) or not isinstance(
        kb_scope, (list, tuple, set, frozenset)
    ):
        # 传错类型时静默收窄成空集 = 静默放宽隔离，必须显式拒绝。
        raise LightweightError(
            LightweightErrorCode.CACHE_KEY_INVALID, detail="kb_scope"
        )
    entries = frozenset(str(item) for item in kb_scope)
    return Scope(role=role.strip(), class_id=class_id, kb_scope=entries)


def scope_digest(scope: Scope) -> str:
    """稳定摘要：同一隔离范围必得同一摘要，不同范围必不相同。"""
    payload = {
        "role": scope.role,
        "class_id": scope.class_ref,
        "kb": sorted(scope.kb_scope),
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    # 全长度：截断到 64 bit 在大量班级/知识库组合下存在碰撞风险，
    # 一旦碰撞就是把别人的结果当自己的命中。
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


__all__ = ["ROLES", "Scope", "build_scope", "scope_digest"]
