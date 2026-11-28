"""提示阶梯与闸门（T12）。

三段式教学节奏：提示 1（方向）→ 提示 2（定位）→ **闸门**（学生先提交自己的思考）
→ 提示 3（具体线索）。闸门不是惩罚，而是把"看懂"变成"说出来"：
学生不交出思考，就不放行下一级提示，避免把提示当答案抄。

安全策略独立成模块（`gate.safety`），三道闸串联 + fallback 模板，
每个闸都是纯函数、可单独单测，便于用对抗样本回归（20 条 0 泄露）。

事件：`HINT_SHOWN` / `HINT_REJECTED` / `GATE_CREATED` 都是非迁移事件，
不改变回合状态，但占用 `turns.seq`，可被回放与热力图消费。
"""

from gate.errors import HintError
from gate.models import (
    GateSubmission,
    GateView,
    GuardedHint,
    HintMaterial,
    HintOutcome,
    SafetyVerdict,
)
from gate.service import request_hint, submit_reflection

__all__ = [
    "GateSubmission",
    "GateView",
    "GuardedHint",
    "HintError",
    "HintMaterial",
    "HintOutcome",
    "SafetyVerdict",
    "request_hint",
    "submit_reflection",
]
