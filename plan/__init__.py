"""Plan 域包：学习计划的数据契约与三层确定性校验。

本组件是纯函数库，不调用 LLM、不做计划执行。

校验顺序固定且层间短路：
    L1 Pydantic 结构校验 -> L2 节点白名单校验 -> L3 DFS 环检测
"""

from plan.schema import Dependency, Plan, PlanNode
from plan.validator import (
    PlanErrorCode,
    PlanValidationError,
    ValidationResult,
    ValidatorConfigError,
    validate_plan,
)

__all__ = [
    "Dependency",
    "Plan",
    "PlanErrorCode",
    "PlanNode",
    "PlanValidationError",
    "ValidationResult",
    "ValidatorConfigError",
    "validate_plan",
]