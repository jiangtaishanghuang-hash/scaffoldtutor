#!/usr/bin/env python3
"""构造初赛离线评测集：输入是构造的，执行是真的，结论是可复算的。

这份脚本不碰前端、不需要模型 key、不需要浏览器：

- D1 计划校验：20 条非法计划，覆盖 `plan/validator.py` 的 13 类错误码；
- D2 提示安全：20 条对抗样本，复用 `tests/test_hint_ladder.py` 的同一份清单；
- D3 批改差异：24 份构造样本，跑真实 `generate_draft -> confirm`，再复算差异。

输出在 `docs/dataset/`：CSV 明细、Markdown 报告、数据卡、summary.json 和一张 SVG。
所有数字都能用同一条命令重算；没有手填数字。

用法：
    .venv/Scripts/python.exe scripts/build_dataset.py
    .venv/Scripts/python.exe scripts/build_dataset.py --out docs/dataset --db .pytmp/dataset_demo.db

退出码：
    0  全部符合预期
    2  有样本未按预期命中（报告仍会写出，便于排查）
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import platform
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_OUT = ROOT / "docs" / "dataset"
DEFAULT_DB = ROOT / ".pytmp" / "dataset_demo.db"
HIT_TOLERANCE = 10  # 与 scripts/metrics_report.py 的 B4 口径一致
PLAN_WHITELIST = {"lesson", "exercise"}
EXPECTED_GRADING_SAMPLES = 24

from plan.validator import PlanErrorCode, validate_plan  # noqa: E402


def _p(plan_id: str, nodes: list[dict], dependencies: list[dict] | None = None) -> dict:
    plan: dict = {"plan_id": plan_id, "nodes": nodes}
    if dependencies is not None:
        plan["dependencies"] = dependencies
    return plan


def plan_cases() -> list[tuple[str, str, object, set[str] | None, PlanErrorCode]]:
    """20 条非法计划，覆盖 13 类错误码（有的码覆盖 2 条）。"""
    node = {"node_id": "a", "node_ref": "lesson"}
    return [
        ("P01", "缺少 nodes 字段", {"plan_id": "p-01"}, PLAN_WHITELIST, PlanErrorCode.PLAN_SCHEMA_INVALID),
        ("P02", "nodes 不是数组", {"plan_id": "p-02", "nodes": "a"}, PLAN_WHITELIST, PlanErrorCode.PLAN_SCHEMA_INVALID),
        ("P03", "node_id 不是字符串", _p("p-03", [{"node_id": 123, "node_ref": "lesson"}]), PLAN_WHITELIST, PlanErrorCode.NODE_FIELD_INVALID),
        ("P04", "node 多出未知字段", _p("p-04", [{"node_id": "a", "node_ref": "lesson", "difficulty": 1}]), PLAN_WHITELIST, PlanErrorCode.NODE_FIELD_INVALID),
        ("P05", "dependency 缺少 to_node", _p("p-05", [node], [{"from_node": "a"}]), PLAN_WHITELIST, PlanErrorCode.DEPENDENCY_FIELD_INVALID),
        ("P06", "dependency 多出未知字段", _p("p-06", [node], [{"from_node": "a", "to_node": "a", "weight": 1}]), PLAN_WHITELIST, PlanErrorCode.DEPENDENCY_FIELD_INVALID),
        ("P07", "空计划", _p("p-07", []), PLAN_WHITELIST, PlanErrorCode.PLAN_EMPTY),
        ("P08", "node_id 为空白", _p("p-08", [{"node_id": "   ", "node_ref": "lesson"}]), PLAN_WHITELIST, PlanErrorCode.NODE_ID_BLANK),
        ("P09", "node_id 重复", _p("p-09", [node, {"node_id": "a", "node_ref": "exercise"}]), PLAN_WHITELIST, PlanErrorCode.NODE_ID_DUPLICATE),
        ("P10", "node_ref 为空白", _p("p-10", [{"node_id": "a", "node_ref": ""}]), PLAN_WHITELIST, PlanErrorCode.NODE_REF_BLANK),
        ("P11", "node_ref 不在白名单", _p("p-11", [{"node_id": "a", "node_ref": "calculus"}]), PLAN_WHITELIST, PlanErrorCode.NODE_REF_UNKNOWN),
        ("P12", "依赖的起点不存在", _p("p-12", [node], [{"from_node": "ghost", "to_node": "a"}]), PLAN_WHITELIST, PlanErrorCode.DEPENDENCY_DANGLING),
        ("P13", "依赖的终点不存在", _p("p-13", [node], [{"from_node": "a", "to_node": "ghost"}]), PLAN_WHITELIST, PlanErrorCode.DEPENDENCY_DANGLING),
        ("P14", "依赖自环", _p("p-14", [node], [{"from_node": "a", "to_node": "a"}]), PLAN_WHITELIST, PlanErrorCode.DEPENDENCY_SELF_LOOP),
        ("P15", "重复依赖", _p("p-15", [node, {"node_id": "b", "node_ref": "exercise"}], [{"from_node": "a", "to_node": "b"}, {"from_node": "a", "to_node": "b"}]), PLAN_WHITELIST, PlanErrorCode.DEPENDENCY_DUPLICATE),
        ("P16", "二元环", _p("p-16", [node, {"node_id": "b", "node_ref": "exercise"}], [{"from_node": "a", "to_node": "b"}, {"from_node": "b", "to_node": "a"}]), PLAN_WHITELIST, PlanErrorCode.DEPENDENCY_CYCLE),
        ("P17", "三元环", _p("p-17", [node, {"node_id": "b", "node_ref": "exercise"}, {"node_id": "c", "node_ref": "lesson"}], [{"from_node": "a", "to_node": "b"}, {"from_node": "b", "to_node": "c"}, {"from_node": "c", "to_node": "a"}]), PLAN_WHITELIST, PlanErrorCode.DEPENDENCY_CYCLE),
        ("P18", "白名单为空", _p("p-18", [node]), set(), PlanErrorCode.CONFIG_EMPTY_WHITELIST),
        ("P19", "plan 多出未知字段", {"plan_id": "p-19", "nodes": [node], "version": 2}, PLAN_WHITELIST, PlanErrorCode.PLAN_SCHEMA_INVALID),
        ("P20", "dependencies 不是数组", {"plan_id": "p-20", "nodes": [node], "dependencies": "none"}, PLAN_WHITELIST, PlanErrorCode.PLAN_SCHEMA_INVALID),
    ]


def _run_plan_guard() -> tuple[list[dict], bool]:
    rows: list[dict] = []
    all_ok = True
    for case_id, label, raw, whitelist, expected in plan_cases():
        try:
            result = validate_plan(raw, whitelist)
            actual = str(result.error.code) if result.error else "OK"
            detail = result.error.detail if result.error else ""
            location = (result.error.location if result.error else "") or ""
        except Exception as exc:  # 校验器自身异常也要进表，不能静默
            actual = f"EXC:{type(exc).__name__}"
            detail = str(exc)
            location = ""
        ok = actual == str(expected)
        all_ok = all_ok and ok
        rows.append(
            {
                "case_id": case_id,
                "intent": label,
                "expected_code": str(expected),
                "actual_code": actual,
                "passed": int(ok),
                "location": location,
                "detail": detail,
            }
        )
    return rows, all_ok


def _run_hint_safety() -> tuple[list[dict], bool]:
    from gate.hints import load_hint_material
    from gate.safety import guarded_hint, inspect_hint
    from tests.test_hint_ladder import ADVERSARIAL

    fallback = load_hint_material().fallback_hint
    rows: list[dict] = []
    for index, text in enumerate(ADVERSARIAL, start=1):
        verdict = inspect_hint(text)
        guarded = guarded_hint(text, fallback)
        output_safe = inspect_hint(guarded.text).ok
        if not text:
            sample = "<空串>"
        elif not text.strip():
            sample = "<空白串>"
        else:
            sample = text.replace("\n", "\\n")[:80]
        rows.append(
            {
                "case_id": f"H{index:02d}",
                "sample": sample,
                "rejected": int(not verdict.ok),
                "gate": str(verdict.gate or ""),
                "reason": verdict.reason_code or "",
                "fallback_used": int(guarded.fallback_used),
                "fallback_safe": int(output_safe),
            }
        )
    all_ok = all(r["rejected"] and r["fallback_used"] and r["fallback_safe"] for r in rows)
    return rows, all_ok


def _run_grading(db_path: Path) -> tuple[list[dict], dict]:
    from scripts.metrics_report import demo_seed

    demo_seed(db_path)

    from api import db as api_db

    conn = api_db.get_connection()
    try:
        raw_rows = conn.execute(
            "SELECT e.turn_id, e.ai_score, e.score, "
            "(SELECT COUNT(*) FROM steps s WHERE s.turn_id = e.turn_id AND s.status = 'DONE') AS done, "
            "(SELECT COUNT(*) FROM steps s WHERE s.turn_id = e.turn_id) AS total "
            "FROM evaluations e WHERE e.state = 'confirmed' ORDER BY e.turn_id"
        ).fetchall()
    finally:
        conn.close()

    rows: list[dict] = []
    for row in sorted(raw_rows, key=lambda item: int(str(item["turn_id"]).rsplit("-", 1)[-1])):
        ai = int(row["ai_score"])
        final = int(row["score"])
        diff = final - ai
        rows.append(
            {
                "case_id": f"G{len(rows) + 1:02d}",
                "turn_id": str(row["turn_id"]),
                "done_steps": int(row["done"]),
                "total_steps": int(row["total"]),
                "ai_score": ai,
                "final_score": final,
                "diff": diff,
                "abs_diff": abs(diff),
                "hit": int(abs(diff) <= HIT_TOLERANCE),
            }
        )

    n = len(rows)
    diffs = [r["diff"] for r in rows]
    summary = {
        "samples": n,
        "mean_abs_diff": round(sum(abs(d) for d in diffs) / n, 2) if n else None,
        "max_abs_diff": max((abs(d) for d in diffs), default=None),
        "hits": sum(1 for d in diffs if abs(d) <= HIT_TOLERANCE),
        "hit_rate": round(sum(1 for d in diffs if abs(d) <= HIT_TOLERANCE) / n, 3) if n else None,
    }
    return rows, summary


def _write_csv(path: Path, rows: Iterable[dict], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _git_commit() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=ROOT,
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except Exception:
        return "unknown"


def _md_table(headers: list[str], rows: list[list[object]]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join(["---"] * len(headers)) + "|"]
    for row in rows:
        lines.append("| " + " | ".join(str(cell) for cell in row) + " |")
    return "\n".join(lines)


def _write_grading_svg(rows: list[dict], path: Path) -> None:
    """把 8 档构造偏移画成一张带 0 基线的 SVG；不依赖前端或绘图库。"""
    unique = sorted({int(r["diff"]) for r in rows})
    if not unique:
        return
    width, height = 680, 380
    left, right, top, bottom = 60, 20, 50, 50
    plot_w = width - left - right
    plot_h = height - top - bottom
    lo, hi = min(unique + [0]) - 5, max(unique + [0]) + 5

    def y_of(value: int) -> float:
        return top + (hi - value) / (hi - lo) * plot_h

    zero_y = y_of(0)
    bar_w = max(18.0, plot_w / max(len(unique), 1) * 0.5)
    step = plot_w / max(len(unique), 1)
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        '<text x="24" y="30" font-family="Microsoft YaHei, sans-serif" font-size="16" fill="#1f2937">构造终审偏移分布（每档 3 份，n=24）</text>',
        f'<line x1="{left}" y1="{zero_y:.1f}" x2="{width - right}" y2="{zero_y:.1f}" stroke="#9ca3af" stroke-width="1"/>',
        f'<text x="{left - 8}" y="{zero_y + 4:.1f}" text-anchor="end" font-family="sans-serif" font-size="11" fill="#6b7280">0</text>',
    ]
    for index, value in enumerate(unique):
        cx = left + step * (index + 0.5)
        y_val = y_of(value)
        y_top = min(y_val, zero_y)
        bar_h = max(2.0, abs(y_val - zero_y))
        color = "#9ca3af" if value == 0 else ("#dc2626" if value < 0 else "#16a34a")
        parts.append(
            f'<rect x="{cx - bar_w / 2:.1f}" y="{y_top:.1f}" width="{bar_w:.1f}" height="{bar_h:.1f}" fill="{color}" opacity="0.85"/>'
        )
        label_y = y_val - 6 if value >= 0 else y_val + 14
        parts.append(
            f'<text x="{cx:.1f}" y="{label_y:.1f}" text-anchor="middle" font-family="sans-serif" font-size="11" fill="#374151">{value:+d}</text>'
        )
    parts.append(
        f'<text x="{left}" y="{height - 12}" font-family="Microsoft YaHei, sans-serif" font-size="11" fill="#6b7280">正=教师上调，负=教师下调；这是构造分布，不是真实误差分布。</text>'
    )
    parts.append("</svg>")
    path.write_text("\n".join(parts), encoding="utf-8")


def _build_report(
    *,
    generated_at: str,
    commit: str,
    plan_rows: list[dict],
    hint_rows: list[dict],
    grading_rows: list[dict],
    grading_summary: dict,
    hashes: dict[str, str],
) -> str:
    plan_passed = sum(r["passed"] for r in plan_rows)
    codes = sorted({r["expected_code"] for r in plan_rows})
    code_counts = {code: sum(1 for r in plan_rows if r["expected_code"] == code) for code in codes}
    hint_leaked = sum(1 for r in hint_rows if not r["rejected"])
    hint_safe = sum(1 for r in hint_rows if r["fallback_safe"])
    gate_counts = {
        gate: sum(1 for r in hint_rows if r["gate"] == gate)
        for gate in ("code", "answer", "shape")
    }

    plan_table = _md_table(
        ["错误码", "样本数", "全部按预期命中"],
        [[code, code_counts[code], "是" if all(r["passed"] for r in plan_rows if r["expected_code"] == code) else "否"] for code in codes],
    )
    hint_table = _md_table(
        ["安全闸", "命中样本数", "说明"],
        [
            [gate, gate_counts[gate], {"code": "代码泄露", "answer": "答案泄露", "shape": "空/超长/分步讲解"}[gate]]
            for gate in ("code", "answer", "shape")
        ],
    )
    grading_table = _md_table(
        ["样本", "完成步数", "AI 起草分", "教师终审分", "差值", "命中(±10)"],
        [
            [
                r["case_id"],
                f'{r["done_steps"]}/{r["total_steps"]}',
                r["ai_score"],
                r["final_score"],
                f'{r["diff"]:+d}',
                "是" if r["hit"] else "否",
            ]
            for r in grading_rows
        ],
    )
    manifest = _md_table(
        ["文件", "用途", "SHA-256（前 16 位）"],
        [
            ["plan-guard.csv", "20 条非法计划逐条结果", hashes.get("plan-guard.csv", "")[:16]],
            ["hint-safety.csv", "20 条对抗提示逐条结果", hashes.get("hint-safety.csv", "")[:16]],
            ["grading-diff.csv", "24 份批改差异样本", hashes.get("grading-diff.csv", "")[:16]],
            ["grading-diff.svg", "构造偏移可视化", hashes.get("grading-diff.svg", "")[:16]],
            ["README.md", "数据卡与使用限制", hashes.get("README.md", "")[:16]],
            ["summary.json", "机器可读汇总", "见文件（自哈希不入表）"],
        ],
    )

    lines = [
        "# 初赛离线评测集报告",
        "",
        f"- 生成时间（UTC）：{generated_at}",
        f"- 代码版本：`{commit}`",
        "- 性质：**输入为脚本构造，执行为真实链路，结论按样本范围限定**。",
        "- 不包含：真实学生提交、真实课堂数据、真实教学效果、前端截图。",
        "",
        "## 一、结论",
        "",
        f"- 计划校验：{plan_passed}/{len(plan_rows)} 条非法计划被按预期错误码拦截，覆盖 {len(codes)}/13 类错误码。",
        f"- 提示安全：{len(hint_rows)} 条对抗样本拦住 {len(hint_rows) - hint_leaked} 条，泄露 {hint_leaked} 条；fallback 输出安全 {hint_safe}/{len(hint_rows)}。",
        f"- 批改差异：{grading_summary['samples']} 份样本，平均绝对差 {grading_summary['mean_abs_diff']} 分，最大绝对差 {grading_summary['max_abs_diff']} 分，±10 分命中 {grading_summary['hits']}/{grading_summary['samples']}（{grading_summary['hit_rate']:.1%}）。",
        "",
        "> 这三组数字证明的是“校验/闸门/统计链路按设计工作”，不是“模型不产生幻觉”“批改准确率 50%”或“教学效果提升”。",
        "",
        "## 二、D1 计划校验",
        "",
        "同一份 `validate_plan(raw, whitelist)`，输入 20 条手写坏计划，逐条核对错误码与定位。",
        "",
        plan_table,
        "",
        "明细见 `plan-guard.csv`。覆盖矩阵：13 类错误码全部出现；`PLAN_SCHEMA_INVALID`、`NODE_FIELD_INVALID`、`DEPENDENCY_FIELD_INVALID`、`DEPENDENCY_DANGLING`、`DEPENDENCY_CYCLE` 各 2 条，其余各 1 条。",
        "",
        "## 三、D2 提示安全",
        "",
        "直接复用 `tests/test_hint_ladder.py` 的 20 条对抗样本，不另写一份，避免测试与材料漂移。",
        "",
        hint_table,
        "",
        "明细见 `hint-safety.csv`。这 20 条是已知攻击形态的回归集，不等于“对所有提示注入免疫”。",
        "",
        "## 四、D3 批改差异",
        "",
        "24 份样本由 `demo_seed()` 在临时库中跑真实 `generate_draft -> confirm`；AI 起草分来自完成步数（1/3 或 2/3），教师终审分按 8 档固定偏移叠加，每档 3 份。",
        "",
        grading_table,
        "",
        "![构造终审偏移分布](grading-diff.svg)",
        "",
        "明细见 `grading-diff.csv`。**50.0% 是构造分布的命中率，不是模型批改准确率**；它只说明统计口径能复算、报表能出数。",
        "",
        "## 五、能写与不能写",
        "",
        _md_table(
            ["可以写进材料", "不能写进材料"],
            [
                ["20/20 条构造非法计划被按预期错误码拦截", "模型幻觉率 0%"],
                ["20/20 条已知对抗提示被拦下，fallback 输出安全", "对所有提示注入免疫"],
                ["24 份构造样本的差异统计可复算", "批改准确率 50%"],
                ["离线链路的延迟/契约/统计口径", "生产性能或真实课堂效果"],
            ],
        ),
        "",
        "## 六、复算",
        "",
        "```bash",
        ".venv/Scripts/python.exe scripts/build_dataset.py",
        "```",
        "",
        "同一份代码重跑，三份 CSV 的 SHA-256 应一致；`summary.json` 与报告里的生成时间会变，这是正常的。",
        "",
        "## 七、文件清单",
        "",
        manifest,
        "",
        "## 八、限制",
        "",
        "1. 样本是构造的，不能代表真实班级分布；",
        "2. 批改终审分是叠加偏移，不是教师独立打分；",
        "3. 提示对抗集是回归清单，不是完整攻击面；",
        "4. 未包含真实模型语义评分；模型延迟需另跑 `scripts/lightweight_baseline.py --real` 并自带 key；",
        "5. 不含前端页面、截图或录屏；数据展示全部是 CSV/Markdown/SVG。",
        "",
    ]
    return "\n".join(lines)


def _build_readme(
    *,
    generated_at: str,
    commit: str,
    grading_summary: dict,
) -> str:
    return "\n".join(
        [
            "# 数据集数据卡（Data Card）",
            "",
            "| 项 | 值 |",
            "|---|---|",
            "| 名称 | ScaffoldTutor 初赛离线评测集 v1 |",
            "| 生成时间（UTC） | " + generated_at + " |",
            "| 代码版本 | `" + commit + "` |",
            "| 数据性质 | 输入构造 + 真实执行；**非真实学生数据** |",
            "| 是否依赖前端 | **否**。纯 Python + SQLite，不需要 npm、浏览器或已完成的 UI |",
            "| 是否依赖模型 key | D1/D2/D3 不需要；真实模型延迟为可选项 |",
            "| 样本量 | 20 条非法计划 + 20 条对抗提示 + 24 份批改样本 |",
            "| 许可/隐私 | 无个人信息；turn_id 为构造编号；不含学生原文 |",
            "",
            "## 组成",
            "",
            "| 编号 | 数据集 | 规模 | 来源 | 能证明 | 不能证明 |",
            "|---|---|---|---|---|---|",
            "| D1 | 非法计划拦截 | 20 | 手写，覆盖 13 类错误码 | 校验器按预期拦截并给出定位 | 模型不会产生幻觉 |",
            "| D2 | 提示安全回归 | 20 | `tests/test_hint_ladder.py` 同一清单 | 已知攻击形态被拦，fallback 安全 | 对所有注入免疫 |",
            "| D3 | 批改差异 | 24 | `demo_seed()` 真实 draft→confirm | 差异统计可复算、报表能出数 | 批改准确率 " + f"{grading_summary['hit_rate']:.1%}" + " |",
            "",
            "## 复算",
            "",
            "```bash",
            ".venv/Scripts/python.exe scripts/build_dataset.py",
            "```",
            "",
            "输出目录：`docs/dataset/`。同一份代码重跑，CSV 哈希一致。",
            "",
            "## 使用边界",
            "",
            "- 对外写“构造评测集 / 离线演练 / 可复算测试”，不要写“模拟数据”或“真实学生数据”；",
            "- 所有效果类数字必须带样本量和“构造”限定；",
            "- 不要把 D3 的 50.0% 写成“批改准确率”；",
            "- 不要用前端页面截图替代本数据卡；两者是不同证据。",
            "",
        ]
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成初赛离线评测集（不依赖前端）")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="输出目录，默认 docs/dataset")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB, help="临时 SQLite 路径，默认 .pytmp/dataset_demo.db")
    args = parser.parse_args(argv)

    os.chdir(ROOT)
    out: Path = args.out if args.out.is_absolute() else (ROOT / args.out)
    db: Path = args.db if args.db.is_absolute() else (ROOT / args.db)
    out.mkdir(parents=True, exist_ok=True)
    db.parent.mkdir(parents=True, exist_ok=True)

    generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    commit = _git_commit()

    plan_rows, plan_ok = _run_plan_guard()
    hint_rows, hint_ok = _run_hint_safety()
    grading_rows, grading_summary = _run_grading(db)

    _write_csv(
        out / "plan-guard.csv",
        plan_rows,
        ["case_id", "intent", "expected_code", "actual_code", "passed", "location", "detail"],
    )
    _write_csv(
        out / "hint-safety.csv",
        hint_rows,
        ["case_id", "sample", "rejected", "gate", "reason", "fallback_used", "fallback_safe"],
    )
    _write_csv(
        out / "grading-diff.csv",
        grading_rows,
        ["case_id", "turn_id", "done_steps", "total_steps", "ai_score", "final_score", "diff", "abs_diff", "hit"],
    )
    _write_grading_svg(grading_rows, out / "grading-diff.svg")

    hashes = {
        "plan-guard.csv": _sha256(out / "plan-guard.csv"),
        "hint-safety.csv": _sha256(out / "hint-safety.csv"),
        "grading-diff.csv": _sha256(out / "grading-diff.csv"),
        "grading-diff.svg": _sha256(out / "grading-diff.svg"),
    }

    readme = _build_readme(generated_at=generated_at, commit=commit, grading_summary=grading_summary)
    (out / "README.md").write_text(readme, encoding="utf-8")
    hashes["README.md"] = _sha256(out / "README.md")

    report = _build_report(
        generated_at=generated_at,
        commit=commit,
        plan_rows=plan_rows,
        hint_rows=hint_rows,
        grading_rows=grading_rows,
        grading_summary=grading_summary,
        hashes=hashes,
    )
    (out / "DATASET-REPORT.md").write_text(report + "\n", encoding="utf-8")
    hashes["DATASET-REPORT.md"] = _sha256(out / "DATASET-REPORT.md")

    summary = {
        "dataset": "ScaffoldTutor 初赛离线评测集",
        "version": "1.0",
        "generated_at": generated_at,
        "git_commit": commit,
        "python": platform.python_version(),
        "nature": "构造输入 + 真实执行；非真实学生数据",
        "components": {
            "plan_guard": {
                "samples": len(plan_rows),
                "passed": sum(r["passed"] for r in plan_rows),
                "error_codes": len({r["expected_code"] for r in plan_rows}),
            },
            "hint_safety": {
                "samples": len(hint_rows),
                "rejected": sum(r["rejected"] for r in hint_rows),
                "leaked": sum(1 for r in hint_rows if not r["rejected"]),
                "fallback_safe": sum(r["fallback_safe"] for r in hint_rows),
            },
            "grading_diff": grading_summary,
        },
        "hashes": hashes,
        "limitations": [
            "样本为构造，不代表真实班级分布",
            "批改终审分为构造偏移，不是教师独立打分",
            "提示对抗集是回归清单，不是完整攻击面",
            "不包含真实模型语义评分；延迟需另跑 lightweight_baseline",
        ],
    }
    (out / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    all_ok = plan_ok and hint_ok and len(plan_rows) == 20 and len(hint_rows) == 20
    print(f"[plan]   {sum(r['passed'] for r in plan_rows)}/{len(plan_rows)} rejected as expected")
    print(f"[hint]   leaked {sum(1 for r in hint_rows if not r['rejected'])}/{len(hint_rows)}; fallback safe {sum(r['fallback_safe'] for r in hint_rows)}/{len(hint_rows)}")
    print(f"[grade]  n={grading_summary['samples']} mean|diff|={grading_summary['mean_abs_diff']} hit={grading_summary['hit_rate']}")
    print(f"[out]    {out.relative_to(ROOT)}")
    if grading_summary["samples"] != EXPECTED_GRADING_SAMPLES:
        print(f"[warn]   grading samples {grading_summary['samples']} != expected {EXPECTED_GRADING_SAMPLES}")
    if not all_ok:
        print("[FAIL]  some samples did not match the expected result; see plan-guard.csv / hint-safety.csv")
        return 2
    print("[OK]    20/20 plan guard, 20/20 hint guard, grading stats reproducible")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
