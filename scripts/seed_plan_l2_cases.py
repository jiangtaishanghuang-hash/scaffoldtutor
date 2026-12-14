"""L2 计划校验测试数据注入：节点白名单层（demo 计划版）。

为什么单独做这一层：
- 计划校验是纯函数：`validate_plan(raw, whitelist)` 不落库；
- L2 只回答“node_ref 是否在课程白名单里”，不负责环/悬空依赖（L3）；
- 演示计划固定用 kp-2.1 / kp-2.2 / kp-2.3 三个节点，所以这组用例
  可以直接回归“该拦的拦住、该放的放行、错误码不串层”。

用法：
    python scripts/seed_plan_l2_cases.py                 # 生成并自检，写 tests/fixtures/plan/l2_demo_cases.json
    python scripts/seed_plan_l2_cases.py --print         # 只打印，不写文件
    python scripts/seed_plan_l2_cases.py --out <path>    # 写到指定路径
    python scripts/seed_plan_l2_cases.py --check         # 只校验现有夹具，不写文件

退出码：0 = 全部命中预期；1 = 有用例不符合预期。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from plan.validator import (  # noqa: E402
    PlanErrorCode,
    ValidatorConfigError,
    validate_plan,
)

DEFAULT_OUT = ROOT / "tests" / "fixtures" / "plan" / "l2_demo_cases.json"

# 与 scripts/demo_walkthrough.py 的 PLAN 保持一致；这里是 L2 的输入快照。
DEMO_PLAN: dict[str, Any] = {
    "plan_id": "plan-demo-1",
    "nodes": [
        {"node_id": "n-1", "node_ref": "kp-2.1", "title": "二次函数定义与图像"},
        {"node_id": "n-2", "node_ref": "kp-2.2", "title": "开口方向与顶点"},
        {"node_id": "n-3", "node_ref": "kp-2.3", "title": "最值与实际应用"},
    ],
    "dependencies": [
        {"from_node": "n-1", "to_node": "n-2"},
        {"from_node": "n-2", "to_node": "n-3"},
    ],
}

DEMO_WHITELIST = ["kp-2.1", "kp-2.2", "kp-2.3"]


def _node(node_id: str, node_ref: str, title: str | None = None) -> dict[str, Any]:
    row: dict[str, Any] = {"node_id": node_id, "node_ref": node_ref}
    if title is not None:
        row["title"] = title
    return row


def _plan(nodes: list[dict[str, Any]], dependencies: list[dict[str, str]] | None = None) -> dict[str, Any]:
    return {
        "plan_id": "p-l2-demo",
        "nodes": nodes,
        "dependencies": dependencies or [],
    }


_UNSET = object()


def _case(
    case_id: str,
    kind: str,
    plan: dict[str, Any],
    expected: dict[str, Any],
    whitelist: list[str] | None | object = _UNSET,
) -> dict[str, Any]:
    return {
        "case_id": case_id,
        "kind": kind,
        "plan": plan,
        "whitelist": DEMO_WHITELIST if whitelist is _UNSET else whitelist,
        "expected": expected,
    }


def build_cases() -> list[dict[str, Any]]:
    """L2 用例矩阵：合法、未知引用、空白、配置空、层间短路。"""
    return [
        _case(
            "l2-legal-demo-chain",
            "legal",
            DEMO_PLAN,
            {"ok": True},
        ),
        _case(
            "l2-legal-minimal",
            "legal",
            _plan([_node("n-1", "kp-2.1", "二次函数定义与图像")]),
            {"ok": True},
        ),
        _case(
            "l2-legal-parallel",
            "legal",
            _plan(
                [
                    _node("n-1", "kp-2.1"),
                    _node("n-2", "kp-2.2"),
                    _node("n-3", "kp-2.3"),
                ]
            ),
            {"ok": True},
        ),
        _case(
            "l2-legal-two-nodes",
            "legal",
            _plan(
                [_node("n-1", "kp-2.1"), _node("n-2", "kp-2.3")],
                [{"from_node": "n-1", "to_node": "n-2"}],
            ),
            {"ok": True},
        ),
        _case(
            "l2-unknown-first",
            "illegal_l2",
            _plan([_node("n-1", "kp-9.9")]),
            {
                "ok": False,
                "code": PlanErrorCode.NODE_REF_UNKNOWN.value,
                "location": "nodes[0]",
            },
        ),
        _case(
            "l2-unknown-middle",
            "illegal_l2",
            _plan(
                [
                    _node("n-1", "kp-2.1"),
                    _node("n-2", "kp-9.9"),
                    _node("n-3", "kp-2.3"),
                ]
            ),
            {
                "ok": False,
                "code": PlanErrorCode.NODE_REF_UNKNOWN.value,
                "location": "nodes[1]",
            },
        ),
        _case(
            "l2-unknown-case-sensitive",
            "illegal_l2",
            _plan([_node("n-1", "KP-2.1")]),
            {
                "ok": False,
                "code": PlanErrorCode.NODE_REF_UNKNOWN.value,
                "location": "nodes[0]",
            },
        ),
        _case(
            "l2-ref-blank",
            "illegal_l2",
            _plan([_node("n-1", "")]),
            {
                "ok": False,
                "code": PlanErrorCode.NODE_REF_BLANK.value,
                "location": "nodes[0]",
            },
        ),
        _case(
            "l2-ref-spaces",
            "illegal_l2",
            _plan([_node("n-1", "   ")]),
            {
                "ok": False,
                "code": PlanErrorCode.NODE_REF_BLANK.value,
                "location": "nodes[0]",
            },
        ),
        _case(
            "l2-empty-whitelist",
            "config",
            _plan([_node("n-1", "kp-2.1")]),
            {
                "ok": False,
                "code": PlanErrorCode.CONFIG_EMPTY_WHITELIST.value,
                "location": "workflow",
            },
            whitelist=[],
        ),
        _case(
            "l2-blank-whitelist",
            "config",
            _plan([_node("n-1", "kp-2.1")]),
            {
                "ok": False,
                "code": PlanErrorCode.CONFIG_EMPTY_WHITELIST.value,
                "location": "workflow",
            },
            whitelist=["   "],
        ),
        _case(
            "l2-none-whitelist",
            "config",
            _plan([_node("n-1", "kp-2.1")]),
            {"raises": "ValidatorConfigError"},
            whitelist=None,
        ),
        _case(
            "l2-unknown-before-dangling",
            "short_circuit",
            _plan(
                [_node("n-1", "kp-9.9")],
                [{"from_node": "n-1", "to_node": "ghost"}],
            ),
            {
                "ok": False,
                "code": PlanErrorCode.NODE_REF_UNKNOWN.value,
                "location": "nodes[0]",
            },
        ),
        _case(
            "l2-unknown-before-cycle",
            "short_circuit",
            _plan(
                [
                    _node("n-1", "kp-9.9"),
                    _node("n-2", "kp-2.2"),
                    _node("n-3", "kp-2.3"),
                ],
                [
                    {"from_node": "n-1", "to_node": "n-2"},
                    {"from_node": "n-2", "to_node": "n-3"},
                    {"from_node": "n-3", "to_node": "n-1"},
                ],
            ),
            {
                "ok": False,
                "code": PlanErrorCode.NODE_REF_UNKNOWN.value,
                "location": "nodes[0]",
            },
        ),
        _case(
            "l2-blank-id-before-unknown",
            "short_circuit",
            _plan([_node("   ", "kp-9.9")]),
            {
                "ok": False,
                "code": PlanErrorCode.NODE_ID_BLANK.value,
                "location": "nodes[0]",
            },
        ),
        _case(
            "l2-duplicate-id-before-unknown",
            "short_circuit",
            _plan([_node("n-1", "kp-2.1"), _node("n-1", "kp-9.9")]),
            {
                "ok": False,
                "code": PlanErrorCode.NODE_ID_DUPLICATE.value,
                "location": "nodes[1]",
            },
        ),
    ]


def evaluate(case: dict[str, Any]) -> dict[str, Any]:
    whitelist = case["whitelist"]
    try:
        result = validate_plan(case["plan"], whitelist)
    except ValidatorConfigError as exc:
        return {"raises": "ValidatorConfigError", "message": str(exc)}

    if result.ok:
        return {"ok": True}
    assert result.error is not None
    return {
        "ok": False,
        "code": result.error.code.value,
        "location": result.error.location,
    }


def _matches(expected: dict[str, Any], actual: dict[str, Any]) -> bool:
    return all(actual.get(key) == value for key, value in expected.items())


def check_cases(cases: list[dict[str, Any]]) -> list[str]:
    failures: list[str] = []
    for case in cases:
        actual = evaluate(case)
        if not _matches(case["expected"], actual):
            failures.append(
                f"{case['case_id']}: expected={case['expected']} actual={actual}"
            )
    return failures


def main() -> int:
    parser = argparse.ArgumentParser(description="L2 节点白名单测试数据注入")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="夹具输出路径")
    parser.add_argument("--print", action="store_true", help="只打印，不写文件")
    parser.add_argument("--check", action="store_true", help="只校验现有夹具，不写文件")
    args = parser.parse_args()

    cases = build_cases()
    failures = check_cases(cases)
    if failures:
        print("L2 用例自检失败：", file=sys.stderr)
        for line in failures:
            print(f"  - {line}", file=sys.stderr)
        return 1

    payload = {
        "schema_version": 1,
        "source": "scripts/demo_walkthrough.py::PLAN",
        "whitelist": DEMO_WHITELIST,
        "cases": cases,
    }
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"

    if args.check:
        target = args.out
        if not target.exists():
            print(f"夹具不存在：{target}", file=sys.stderr)
            return 1
        try:
            existing = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            print(f"夹具读取失败：{target} ({exc})", file=sys.stderr)
            return 1
        if existing != payload:
            print(f"夹具与当前用例不一致：{target}", file=sys.stderr)
            return 1
        print(f"L2 夹具一致：{target}（{len(cases)} 条）")
        return 0

    if args.print:
        print(text, end="")
        return 0

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text, encoding="utf-8")
    print(f"L2 用例 {len(cases)} 条，全部命中；已写入 {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
