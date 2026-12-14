"""知识地图：把"节点 + 先修关系 + 当前状态"摆成一张可点开的图。

三条原则：
1. 地图是**投影**，不是新事实——节点来自计划/步骤/前测，状态来自状态摘要，
   先修关系来自课程规则；这里只做布局计算（层号）与连线，不落库。
2. 同一份摘要在同一份规则下必须得到同一张图（层号由最长先修链算，不用随机布局），
   否则教师两次打开会看到"地图在动"。
3. 先修关系里出现课程外的节点时只保留边、不造节点——地图只画这门课的东西。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from assessments.rules import PathRules
from progress.models import ProgressSummary


@dataclass(frozen=True)
class KnowledgeNode:
    node_ref: str
    title: str
    level: str
    prerequisites: tuple[str, ...] = field(default_factory=tuple)
    depth: int = 0
    last_event_at: str | None = None


@dataclass(frozen=True)
class KnowledgeEdge:
    from_node: str
    to_node: str


@dataclass(frozen=True)
class KnowledgeMap:
    course_id: str
    course_title: str
    nodes: tuple[KnowledgeNode, ...] = field(default_factory=tuple)
    edges: tuple[KnowledgeEdge, ...] = field(default_factory=tuple)


def _course_order(rules: PathRules) -> dict[str, int]:
    return {node.ref: index for index, node in enumerate(rules.nodes)}


def build_map(summary: ProgressSummary, rules: PathRules) -> KnowledgeMap:
    """按课程顺序输出节点，按最长先修链算层号，边只连课程内节点。"""
    order = _course_order(rules)
    known = {node.ref for node in rules.nodes}
    titles = {node.ref: node.title for node in rules.nodes}
    titles.update(
        {
            item.node_ref: item.title
            for item in summary.nodes
            if item.title is not None
        }
    )
    prerequisites = {node.ref: tuple(node.prerequisites) for node in rules.nodes}

    levels = {item.node_ref: str(item.level) for item in summary.nodes}
    seen_at = {
        item.node_ref: item.updated_at
        for item in summary.nodes
        if item.updated_at is not None
    }

    refs: list[str] = []
    for item in summary.nodes:
        if item.node_ref not in refs:
            refs.append(item.node_ref)

    # 计划节点全部不在课程图谱里时，不要补整门课来“填满”地图；
    # 否则矩阵计划会显示成另一门二次函数课。正常计划才补课程节点。
    if refs and not any(ref in known for ref in refs):
        plan_only = True
    else:
        plan_only = False
        for node in rules.nodes:
            if node.ref not in refs:
                refs.append(node.ref)
        refs = [ref for ref in refs if ref in known]
        refs.sort(key=lambda ref: order.get(ref, len(order)))

    if plan_only:
        # 课程外节点保留计划顺序，标题暂用 ref；前端会显示“未注册”状态。
        refs = list(dict.fromkeys(refs))

    depths: dict[str, int] = {}

    def depth_of(ref: str, trail: frozenset[str]) -> int:
        if ref in depths:
            return depths[ref]
        parents = [item for item in prerequisites.get(ref, ()) if item in known]
        if ref in trail or not parents:
            depths[ref] = 0
            return 0
        value = 1 + max(depth_of(parent, trail | {ref}) for parent in parents)
        depths[ref] = value
        return value

    nodes: list[KnowledgeNode] = []
    for ref in refs:
        parents = tuple(item for item in prerequisites.get(ref, ()) if item in known)
        nodes.append(
            KnowledgeNode(
                node_ref=ref,
                title=titles.get(ref, ref),
                level=levels.get(ref, "insufficient"),
                prerequisites=parents,
                depth=depth_of(ref, frozenset()),
                last_event_at=seen_at.get(ref),
            )
        )

    edges: list[KnowledgeEdge] = []
    for node in nodes:
        for parent in node.prerequisites:
            edges.append(KnowledgeEdge(from_node=parent, to_node=node.node_ref))

    return KnowledgeMap(
        course_id=rules.course_id,
        course_title="当前计划（未注册课程图谱）" if plan_only else rules.course_title,
        nodes=tuple(nodes),
        edges=tuple(edges),
    )
