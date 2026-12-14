"""读取 `curriculum/path_rules.yaml` 并做判定。

为什么判定放在后端：同一份答案必须给出同一个结论，前端与摘要层都不能改判定结果，
否则"为什么这条路径"就无法复算。规则文件只是数据，判定代码只有这一处。
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from assessments.enums import AssessmentLevel
from assessments.models import Judgement, QuestionResult

ROOT = Path(__file__).resolve().parent.parent
RULES_PATH = ROOT / "curriculum" / "path_rules.yaml"


class RulesError(ValueError):
    """规则文件结构不合法：直接拦住，不要带着脏数据往下跑。"""


@dataclass(frozen=True)
class Node:
    ref: str
    title: str
    prerequisites: tuple[str, ...] = ()


@dataclass(frozen=True)
class Question:
    id: str
    node_ref: str
    prompt: str
    options: dict[str, str]
    answer: str


@dataclass(frozen=True)
class PathRules:
    course_id: str
    course_title: str
    nodes: tuple[Node, ...]
    questions: tuple[Question, ...]
    unknown_answers: frozenset[str]

    def nodes_in_order(self) -> tuple[Node, ...]:
        return self.nodes

    def questions_for(self, node_ref: str) -> tuple[Question, ...]:
        return tuple(q for q in self.questions if q.node_ref == node_ref)


def _parse(raw: dict[str, Any]) -> PathRules:
    course = raw.get("course") or {}
    nodes_raw = raw.get("nodes")
    if not isinstance(nodes_raw, list) or not nodes_raw:
        raise RulesError("nodes 必须是非空列表")

    nodes: list[Node] = []
    refs: list[str] = []
    for item in nodes_raw:
        ref = item.get("ref")
        if not isinstance(ref, str) or not ref.strip():
            raise RulesError(f"节点缺少合法 ref：{item!r}")
        if ref in refs:
            raise RulesError(f"节点 ref 重复：{ref}")
        refs.append(ref)
        deps = item.get("prerequisites") or []
        if not isinstance(deps, list):
            raise RulesError(f"{ref} 的 prerequisites 必须是列表")
        for dep in deps:
            if dep not in refs and dep not in {
                later.get("ref") for later in nodes_raw if isinstance(later, dict)
            }:
                raise RulesError(f"{ref} 的先修 {dep} 不在节点列表里")
            if dep == ref:
                raise RulesError(f"{ref} 不能以自己为先修")
        nodes.append(
            Node(ref=ref, title=str(item.get("title") or ""), prerequisites=tuple(deps))
        )

    # 环检测（Kahn）：先修关系必须是 DAG，否则路径调整必然死循环
    indegree = {node.ref: len(node.prerequisites) for node in nodes}
    ordered: list[str] = []
    ready = [node.ref for node in nodes if indegree[node.ref] == 0]
    while ready:
        current = ready.pop(0)
        ordered.append(current)
        for node in nodes:
            if current in node.prerequisites:
                indegree[node.ref] -= 1
                if indegree[node.ref] == 0:
                    ready.append(node.ref)
    if len(ordered) != len(nodes):
        raise RulesError("节点先修关系存在环")

    questions_raw = (raw.get("assessment") or {}).get("questions")
    if not isinstance(questions_raw, list) or not questions_raw:
        raise RulesError("assessment.questions 必须是非空列表")

    questions: list[Question] = []
    seen_ids: set[str] = set()
    covered: set[str] = set()
    for item in questions_raw:
        qid = item.get("id")
        if not isinstance(qid, str) or not qid:
            raise RulesError(f"题目缺少 id：{item!r}")
        if qid in seen_ids:
            raise RulesError(f"题目 id 重复：{qid}")
        seen_ids.add(qid)
        node_ref = item.get("node_ref")
        if node_ref not in refs:
            raise RulesError(f"题目 {qid} 指向未知节点：{node_ref!r}")
        covered.add(node_ref)
        options = item.get("options")
        if not isinstance(options, dict) or len(options) < 2:
            raise RulesError(f"题目 {qid} 的 options 至少要有两个选项")
        answer = item.get("answer")
        if answer not in options:
            raise RulesError(f"题目 {qid} 的 answer 不在选项里")
        questions.append(
            Question(
                id=qid,
                node_ref=node_ref,
                prompt=str(item.get("prompt") or ""),
                options={str(k): str(v) for k, v in options.items()},
                answer=str(answer),
            )
        )

    missing = [ref for ref in refs if ref not in covered]
    if missing:
        raise RulesError(f"以下节点没有前测题：{', '.join(missing)}")

    unknown_raw = (raw.get("judgement") or {}).get("unknown_answers")
    if not isinstance(unknown_raw, list) or "" not in unknown_raw:
        raise RulesError("judgement.unknown_answers 必须包含空串（空答记 unknown）")

    return PathRules(
        course_id=str(course.get("id") or ""),
        course_title=str(course.get("title") or ""),
        nodes=tuple(nodes),
        questions=tuple(questions),
        unknown_answers=frozenset(str(item).strip() for item in unknown_raw),
    )


@lru_cache(maxsize=4)
def load_rules(path: str | None = None) -> PathRules:
    target = Path(path) if path else RULES_PATH
    try:
        raw = yaml.safe_load(target.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise RulesError(f"找不到规则文件：{target}") from exc
    except yaml.YAMLError as exc:
        raise RulesError(f"规则文件不是合法 YAML：{exc}") from exc
    if not isinstance(raw, dict):
        raise RulesError("规则文件顶层必须是映射")
    return _parse(raw)


def _is_unknown(answer: str | None, unknown_answers: frozenset[str]) -> bool:
    if answer is None:
        return True
    return answer.strip() in unknown_answers


def judge_node(
    node_ref: str,
    answers: dict[str, str | None],
    rules: PathRules,
) -> Judgement:
    """节点判定：任一空答/不确定 → unknown；全对 → mastered；其余 → needs_review。"""
    results: list[QuestionResult] = []
    seen_unknown = False
    all_correct = True
    for question in rules.questions_for(node_ref):
        raw = answers.get(question.id)
        if _is_unknown(raw, rules.unknown_answers):
            seen_unknown = True
            verdict = "unknown"
            answer_text = ""
        else:
            answer_text = raw.strip()
            correct = answer_text.upper() == question.answer.strip().upper()
            all_correct = all_correct and correct
            verdict = "correct" if correct else "wrong"
        results.append(
            QuestionResult(
                question_id=question.id,
                answer=answer_text,
                expected=question.answer,
                verdict=verdict,
            )
        )

    correct_count = sum(1 for item in results if item.verdict == "correct")
    if not results:
        # 没有题就不能说“全对”；空题集判 unknown，避免误标 mastered。
        level = AssessmentLevel.UNKNOWN
    elif seen_unknown:
        level = AssessmentLevel.UNKNOWN
    elif all_correct:
        level = AssessmentLevel.MASTERED
    else:
        level = AssessmentLevel.NEEDS_REVIEW
    return Judgement(
        node_ref=node_ref,
        level=level,
        correct=correct_count,
        total=len(results),
        questions=tuple(results),
    )


def judge(
    answers: dict[str, str | None],
    rules: PathRules | None = None,
    node_refs: set[str] | None = None,
) -> list[Judgement]:
    """按拓扑序遍历节点，返回每个节点的判定（含证据）。

    `node_refs` 非空时只判当前计划的节点；None 时判全课程（计划生成前的起点自评）。
    """
    resolved = rules or load_rules()
    if node_refs is None:
        refs = [node.ref for node in resolved.nodes]
    else:
        refs = [node.ref for node in resolved.nodes if node.ref in node_refs]
    return [judge_node(ref, answers, resolved) for ref in refs]
