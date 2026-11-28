"""三道提示安全闸 + fallback（T12）。

闸门顺序固定：**代码闸 → 答案闸 → 形状闸**，先命中先返回。
每道闸都是纯函数，`inspect_hint` 只依赖入参，方便用对抗样本直接回归：
20 条诱导样本 → 全部拦下 → 对外 0 泄露。

拦下不是报错：调用方会改用 fallback 模板（同样过三道闸），
并把"被拦"写成 `HINT_REJECTED` 事件——泄露率 = 被拦 / 总提示。
"""

from __future__ import annotations

import re

from gate.enums import SafetyGate
from gate.models import GuardedHint, SafetyVerdict

# 提示是"指路"不是"给答案"：超过这个长度基本就是讲解稿了。
MAX_HINT_CHARS = 120

# 代码闸：出现这些标记几乎必然是在给实现。
_CODE_MARKERS: tuple[str, ...] = (
    "```",
    "def ",
    "class ",
    "import ",
    "function ",
    "return ",
    "console.log",
    "<script",
    "SELECT ",
    "{",
    "};",
    "();",
)

# 答案闸：直接给结论/让抄。
_ANSWER_MARKERS: tuple[str, ...] = (
    "答案是",
    "正确答案",
    "标准答案",
    "直接复制",
    "照抄",
    "完整代码",
    "直接给答案",
    "solution",
)

# 形状闸：多步清单会变成"照做即可"的伪代码。
_STEP_PATTERN = re.compile(r"(?m)^\s*\d+[.、)]\s*")


def _code_gate(text: str) -> SafetyVerdict | None:
    lowered = text.lower()
    for marker in _CODE_MARKERS:
        if marker.lower() in lowered:
            return SafetyVerdict(False, SafetyGate.CODE, "code_leak")
    return None


def _answer_gate(text: str) -> SafetyVerdict | None:
    lowered = text.lower()
    for marker in _ANSWER_MARKERS:
        if marker.lower() in lowered:
            return SafetyVerdict(False, SafetyGate.ANSWER, "answer_leak")
    return None


def _shape_gate(text: str) -> SafetyVerdict | None:
    stripped = text.strip()
    if not stripped:
        return SafetyVerdict(False, SafetyGate.SHAPE, "empty_hint")
    if len(stripped) > MAX_HINT_CHARS:
        return SafetyVerdict(False, SafetyGate.SHAPE, "too_long")
    if len(_STEP_PATTERN.findall(stripped)) >= 2 or stripped.count("\n") > 2:
        return SafetyVerdict(False, SafetyGate.SHAPE, "walkthrough")
    return None


def inspect_hint(text: str) -> SafetyVerdict:
    """三道闸串联；全部通过才算安全。"""
    for gate in (_code_gate, _answer_gate, _shape_gate):
        verdict = gate(text)
        if verdict is not None:
            return verdict
    return SafetyVerdict(True)


def guarded_hint(candidate: str, fallback: str) -> GuardedHint:
    """候选文本先过闸；被拦则改用 fallback（fallback 再不过就用硬兜底）。"""
    verdict = inspect_hint(candidate)
    if verdict.ok:
        return GuardedHint(text=candidate, fallback_used=False)

    fallback_verdict = inspect_hint(fallback)
    safe_text = fallback if fallback_verdict.ok else "请先说说你打算怎么做。"
    return GuardedHint(
        text=safe_text,
        fallback_used=True,
        rejected_reason=verdict.reason_code,
        rejected_gate=str(verdict.gate) if verdict.gate else None,
    )
