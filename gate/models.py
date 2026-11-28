from __future__ import annotations

from dataclasses import dataclass

from gate.enums import SafetyGate


@dataclass(frozen=True, slots=True)
class HintMaterial:
    """`skills/hint.yaml` 的只读投影；不含阶段清单（阶段只在 workflows/ 声明）。"""

    hints: tuple[str, ...]
    gate_after_hints: tuple[str, ...]
    fallback_hint: str


@dataclass(frozen=True, slots=True)
class SafetyVerdict:
    ok: bool
    gate: SafetyGate | None = None
    reason_code: str | None = None


@dataclass(frozen=True, slots=True)
class GuardedHint:
    text: str
    fallback_used: bool
    rejected_reason: str | None = None
    rejected_gate: str | None = None


@dataclass(frozen=True, slots=True)
class GateView:
    gate_id: str
    checklist: tuple[str, ...] = ()
    created_at: str = ""


@dataclass(frozen=True, slots=True)
class HintOutcome:
    level: int
    text: str
    hints_remaining: int
    fallback_used: bool = False
    rejected_reason: str | None = None
    gate: GateView | None = None


@dataclass(frozen=True, slots=True)
class GateSubmission:
    gate_id: str
    state: str
    submitted_at: str
    next_hint_level: int


__all__ = [
    "GateSubmission",
    "GateView",
    "GuardedHint",
    "HintMaterial",
    "HintOutcome",
    "SafetyVerdict",
]
