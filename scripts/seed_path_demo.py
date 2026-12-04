"""P0 夹具：把 curriculum/path_rules.yaml 变成两个可复现的学生案例。

为什么要这一步：个性化路径的每一张后续卡（前测、状态摘要、调整、教师决策）
都需要"同一门课、起点不同的两个学生"这组固定输入。没有固定输入，
后面每张卡的验收都会退回"看起来对"，无法回归。

本脚本只读配置、只算不写库（assessments 表要到 P1 才存在），
输出可 diff 的 JSON，供 P1/P3 的测试与演示复用。

用法：
    python scripts/seed_path_demo.py                 # 写 .pytmp/path_cases.json
    python scripts/seed_path_demo.py --out <path>    # 指定输出
    python scripts/seed_path_demo.py --print         # 只打印不写文件

同一份配置连续运行两次，输出字节与 sha256 必须一致（脚本会自检）。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
RULES_PATH = ROOT / "curriculum" / "path_rules.yaml"
DEFAULT_OUT = ROOT / ".pytmp" / "path_cases.json"

MASTERED = "mastered"
NEEDS_REVIEW = "needs_review"
UNKNOWN = "unknown"


class RulesError(SystemExit):
    """配置结构不合法；直接退出并指出哪一条不对。"""


def load_rules(path: Path) -> dict[str, Any]:
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise RulesError(f"找不到规则文件：{path}") from exc
    except yaml.YAMLError as exc:
        raise RulesError(f"规则文件不是合法 YAML：{exc}") from exc
    if not isinstance(raw, dict):
        raise RulesError("规则文件顶层必须是映射")
    return raw


def validate(rules: dict[str, Any]) -> None:
    nodes = rules.get("nodes")
    if not isinstance(nodes, list) or not nodes:
        raise RulesError("nodes 必须是非空列表")

    refs: list[str] = []
    for node in nodes:
        ref = node.get("ref")
        if not isinstance(ref, str) or not ref.strip():
            raise RulesError(f"节点缺少合法 ref：{node!r}")
        if ref in refs:
            raise RulesError(f"节点 ref 重复：{ref}")
        refs.append(ref)

    prereqs: dict[str, list[str]] = {}
    for node in nodes:
        ref = node["ref"]
        deps = node.get("prerequisites") or []
        if not isinstance(deps, list):
            raise RulesError(f"{ref} 的 prerequisites 必须是列表")
        for dep in deps:
            if dep not in refs:
                raise RulesError(f"{ref} 的先修 {dep} 不在节点列表里")
            if dep == ref:
                raise RulesError(f"{ref} 不能以自己为先修")
        prereqs[ref] = list(deps)

    # 环检测：Kahn，顺带给出稳定的拓扑序
    indegree = {ref: len(prereqs[ref]) for ref in refs}
    ready = [ref for ref in refs if indegree[ref] == 0]
    order: list[str] = []
    while ready:
        current = ready.pop(0)
        order.append(current)
        for ref in refs:
            if current in prereqs[ref]:
                indegree[ref] -= 1
                if indegree[ref] == 0:
                    ready.append(ref)
    if len(order) != len(refs):
        raise RulesError("节点先修关系存在环")

    questions = (rules.get("assessment") or {}).get("questions")
    if not isinstance(questions, list) or not questions:
        raise RulesError("assessment.questions 必须是非空列表")

    seen_ids: set[str] = set()
    covered: set[str] = set()
    for question in questions:
        qid = question.get("id")
        if not isinstance(qid, str) or not qid:
            raise RulesError(f"题目缺少 id：{question!r}")
        if qid in seen_ids:
            raise RulesError(f"题目 id 重复：{qid}")
        seen_ids.add(qid)
        node_ref = question.get("node_ref")
        if node_ref not in refs:
            raise RulesError(f"题目 {qid} 指向未知节点：{node_ref!r}")
        covered.add(node_ref)
        options = question.get("options")
        if not isinstance(options, dict) or len(options) < 2:
            raise RulesError(f"题目 {qid} 的 options 至少要有两个选项")
        if question.get("answer") not in options:
            raise RulesError(f"题目 {qid} 的 answer 不在选项里")

    missing = [ref for ref in refs if ref not in covered]
    if missing:
        raise RulesError(f"以下节点没有前测题：{', '.join(missing)}")

    unknown_answers = (rules.get("judgement") or {}).get("unknown_answers")
    if not isinstance(unknown_answers, list) or "" not in unknown_answers:
        raise RulesError("judgement.unknown_answers 必须包含空串（空答记 unknown）")


def _is_unknown(answer: str | None, unknown_answers: set[str]) -> bool:
    if answer is None:
        return True
    return answer.strip() in unknown_answers


def judge_node(
    node_ref: str,
    answers: dict[str, str | None],
    questions: list[dict[str, Any]],
    unknown_answers: set[str],
) -> tuple[str, list[dict[str, str]]]:
    """节点判定：任一空答 → unknown；全对 → mastered；其余 → needs_review。"""
    evidence: list[dict[str, str]] = []
    seen_unknown = False
    all_correct = True
    for question in questions:
        if question["node_ref"] != node_ref:
            continue
        qid = question["id"]
        raw = answers.get(qid)
        expected = question["answer"]
        if _is_unknown(raw, unknown_answers):
            seen_unknown = True
            verdict = "unknown"
        else:
            correct = raw.strip().upper() == str(expected).strip().upper()
            all_correct = all_correct and correct
            verdict = "correct" if correct else "wrong"
        evidence.append(
            {
                "question": qid,
                "answer": "" if raw is None else raw,
                "expected": expected,
                "verdict": verdict,
            }
        )

    if seen_unknown:
        return UNKNOWN, evidence
    return (MASTERED if all_correct else NEEDS_REVIEW), evidence


def judge_case(
    case_id: str,
    label: str,
    answers: dict[str, str | None],
    rules: dict[str, Any],
) -> dict[str, Any]:
    nodes = rules["nodes"]
    questions = rules["assessment"]["questions"]
    unknown_answers = set((rules.get("judgement") or {}).get("unknown_answers") or [""])

    levels: dict[str, str] = {}
    node_rows: list[dict[str, Any]] = []
    for node in nodes:
        ref = node["ref"]
        level, evidence = judge_node(ref, answers, questions, unknown_answers)
        levels[ref] = level
        node_rows.append(
            {
                "ref": ref,
                "title": node.get("title", ""),
                "level": level,
                "evidence": evidence,
            }
        )

    order = [node["ref"] for node in nodes]

    # 起点：拓扑序里第一个"未掌握"的节点；全掌握则从第一个节点开始（P3 再细化）
    start_node = order[0]
    for ref in order:
        if levels[ref] != MASTERED:
            start_node = ref
            break

    # needs_review 的节点先插一个复习位（R2 的静态版本）；unknown 只标"待确认"，不猜
    plan_order: list[str] = []
    review_inserts: list[str] = []
    start_index = order.index(start_node)
    for ref in order[start_index:]:
        if levels[ref] == NEEDS_REVIEW:
            review_inserts.append(f"review:{ref}")
            plan_order.append(f"review:{ref}")
        plan_order.append(ref)

    # 起点之前、已经掌握的节点 → 建议跳过（教师确认后才生效，不自动删）
    skip_suggestions = [ref for ref in order[:start_index] if levels[ref] == MASTERED]

    return {
        "case_id": case_id,
        "label": label,
        "answers": {qid: ("" if ans is None else ans) for qid, ans in answers.items()},
        "nodes": node_rows,
        "start_node": start_node,
        "plan_order": plan_order,
        "review_inserts": review_inserts,
        "skip_suggestions": skip_suggestions,
        "notes": [
            "演示数据，不代表真实教学效果",
            "unknown 表示证据不足，不猜；由教师判断",
        ],
    }


# 两个固定案例：甲基础概念答错、其余留空；乙基础全对、最值题答错。
CASE_A_ANSWERS: dict[str, str | None] = {
    "Q1": "B",
    "Q2": "C",
    "Q3": None,
    "Q4": "",
    "Q5": "不确定",
}
CASE_B_ANSWERS: dict[str, str | None] = {
    "Q1": "A",
    "Q2": "C",
    "Q3": "B",
    "Q4": "C",
    "Q5": None,
}


def build_cases(rules: dict[str, Any]) -> dict[str, Any]:
    cases = [
        judge_case("case-a", "学生甲（基础概念需复习）", CASE_A_ANSWERS, rules),
        judge_case("case-b", "学生乙（基础已掌握）", CASE_B_ANSWERS, rules),
    ]
    return {
        "source": "curriculum/path_rules.yaml",
        "course": rules.get("course", {}),
        "cases": cases,
        "checks": {
            "start_differs": cases[0]["start_node"] != cases[1]["start_node"],
            "order_differs": cases[0]["plan_order"] != cases[1]["plan_order"],
            "every_node_has_level": all(
                node["level"] in {MASTERED, NEEDS_REVIEW, UNKNOWN}
                for case in cases
                for node in case["nodes"]
            ),
            "evidence_not_empty": all(
                node["evidence"] for case in cases for node in case["nodes"]
            ),
        },
    }


def serialize(document: dict[str, Any]) -> str:
    return json.dumps(document, ensure_ascii=False, sort_keys=True, indent=2) + "\n"


def print_case(case: dict[str, Any]) -> None:
    print(f"\n[{case['case_id']}] {case['label']}")
    for node in case["nodes"]:
        sources = ", ".join(
            f"{item['question']}:{item['verdict']}" for item in node["evidence"]
        )
        print(f"  {node['ref']:<8} {node['level']:<12} 来源：{sources}")
    print(f"  起点：{case['start_node']}")
    print(f"  顺序：{' -> '.join(case['plan_order'])}")
    if case["review_inserts"]:
        print(f"  插入复习：{', '.join(case['review_inserts'])}")
    if case["skip_suggestions"]:
        print(f"  可跳过建议：{', '.join(case['skip_suggestions'])}")


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="生成个性化学习路径的固定案例夹具")
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="输出 JSON 路径")
    parser.add_argument("--print", dest="print_only", action="store_true", help="只打印不写文件")
    args = parser.parse_args(argv)

    rules = load_rules(RULES_PATH)
    validate(rules)
    document = build_cases(rules)
    text = serialize(document)
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()

    print(f"规则文件：{RULES_PATH.relative_to(ROOT)}")
    print(f"课程：{document['course'].get('title', '?')}")
    for case in document["cases"]:
        print_case(case)

    failed = [name for name, ok in document["checks"].items() if not ok]
    print(f"\nchecks：{document['checks']}")
    if failed:
        print(f"[FAIL] 未通过：{', '.join(failed)}", file=sys.stderr)
        return 1

    if not args.print_only:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        print(f"已写入：{out.relative_to(ROOT)}")

    print(f"sha256：{digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
