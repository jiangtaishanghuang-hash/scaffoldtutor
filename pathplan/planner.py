"""从状态摘要推出建议动作：纯函数，无 I/O。

判定规则（顺序即优先级）：
- mastered 且所有先修都 mastered → checkpoint（保留主线，做一次掌握检查）
- mastered 但先修没到位 → normal（先补先修，不跳）
- needs_review → review
- in_progress → continue
- insufficient → assess（证据不足时先取证，不猜）
- not_started → normal
"""

from __future__ import annotations

from assessments import rules as rules_module
from pathplan.enums import PathAction
from pathplan.models import PathActionItem
from progress.enums import ProgressLevel
from progress.models import ProgressSummary


def _prerequisites_ready(
    node_ref: str,
    levels: dict[str, str],
    rules: rules_module.PathRules,
) -> bool:
    node = next((item for item in rules.nodes if item.ref == node_ref), None)
    if node is None:
        return True
    for prerequisite in node.prerequisites:
        if levels.get(prerequisite) != ProgressLevel.MASTERED.value:
            return False
    return True


def _action_for(level: str, *, prerequisites_ready: bool) -> tuple[PathAction, str]:
    if level == ProgressLevel.MASTERED.value:
        if prerequisites_ready:
            return PathAction.CHECKPOINT, "已掌握且先修都已完成，设置检查点后继续主线"
        return PathAction.NORMAL, "已掌握，但先修还没到位，按顺序学"
    if level == ProgressLevel.NEEDS_REVIEW.value:
        return PathAction.REVIEW, "有失败或提示过多的证据，先复习"
    if level == ProgressLevel.IN_PROGRESS.value:
        return PathAction.CONTINUE, "正在学，继续当前步骤"
    if level == ProgressLevel.INSUFFICIENT.value:
        return PathAction.ASSESS, "还没有证据，先做前测或提交物"
    return PathAction.NORMAL, "未开始，按计划学习"


def decide_actions(
    summary: ProgressSummary,
    rules: rules_module.PathRules | None = None,
) -> tuple[PathActionItem, ...]:
    resolved = rules or rules_module.load_rules()
    levels = {node.node_ref: node.level.value for node in summary.nodes}
    titles = {node.node_ref: node.title for node in summary.nodes}

    # 正常计划按课程顺序；计划节点全部不在课程图谱时，只处理计划节点，
    # 不把整门课补进来（否则矩阵计划会被改成“二次函数 + 矩阵”）。
    known = {node.ref for node in resolved.nodes}
    summary_refs = list(levels)
    if summary_refs and not any(ref in known for ref in summary_refs):
        ordered = summary_refs
    else:
        ordered = [node.ref for node in resolved.nodes]
        ordered.extend(ref for ref in summary_refs if ref not in known)

    actions: list[PathActionItem] = []
    for ref in ordered:
        level = levels.get(ref)
        if level is None:
            # 课程里有、但这个回合没有证据：与 insufficient 同处理。
            level = ProgressLevel.INSUFFICIENT.value
        action, reason = _action_for(
            level, prerequisites_ready=_prerequisites_ready(ref, levels, resolved)
        )
        actions.append(
            PathActionItem(
                node_ref=ref,
                title=titles.get(ref),
                action=action,
                level=level,
                reason=reason,
            )
        )
    return tuple(actions)
