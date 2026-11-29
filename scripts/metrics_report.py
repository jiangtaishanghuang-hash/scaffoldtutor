"""B4/B6 指标报表：批改差异率、路由档位分布、缓存命中率、上下文裁剪条数。

三个小节都从"真实产物"复算，没有一个数字是手填的：

- `eval`（B4）：读 `evaluations` 表里 `ai_score`（AI 起草分快照）与 `score`
  （教师终审分）的差；按班级、按知识点（证据 E 编号 → `steps.node_ref`）分组。
- `cost`（B6）：读轻量化请求日志 `logs/lightweight_stats.jsonl`（每次请求一条，
  含 stage / tier / cache / model_calls / tokens），聚合档位分布与按 stage 命中率。
- `trim`（B6）：用 `context.budget.select_items` 的纯函数跑固定情景，给出不同预算
  下的裁剪条数（离线基准，同一份输入永远同一结果）。

没有数据时不会编数：`eval` 会提示用 `--demo` 在临时库跑一遍真实流程；
`cost` 会提示日志路径与产生它的命令。

用法：
    python scripts/metrics_report.py                 # 全部小节
    python scripts/metrics_report.py --demo          # 临时库造样本后统计 eval
    python scripts/metrics_report.py --section cost --stats logs/lightweight_stats.jsonl

退出码：
    0 成功（至少一个小节有数据）
    2 INIT_FAILED      初始化数据库 / 依赖不可用
    3 NO_DATA          所有小节都没有可比数据
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_STATS = ROOT / "logs" / "lightweight_stats.jsonl"
DEMO_DB = ROOT / ".pytmp" / "metrics_demo.db"
DEMO_STATS = ROOT / ".pytmp" / "lightweight_stats.jsonl"
DEMO_SCATTER = ROOT / ".pytmp" / "eval_diff_scatter.svg"
HIT_TOLERANCE = 10  # |终审 - 起草| ≤ 10 分记为"AI 批改命中"
TRIM_BUDGETS = (400, 800, 1200)


@dataclass
class EvalMetrics:
    sample: int = 0
    mean_abs_diff: float | None = None
    max_abs_diff: int | None = None
    hit_rate: float | None = None
    by_class: dict[str, list[int]] = field(default_factory=dict)
    by_node: dict[str, list[int]] = field(default_factory=dict)
    pairs: list[tuple[int, int]] = field(default_factory=list)
    missing: int = 0


@dataclass
class CostMetrics:
    requests: int = 0
    model_calls: int = 0
    tier_usage: Counter = field(default_factory=Counter)
    stage_tiers: dict[str, Counter] = field(default_factory=dict)
    stage_cache: dict[str, Counter] = field(default_factory=dict)
    tokens_in: int = 0
    tokens_out: int = 0
    unreadable: int = 0


def _connect(db_path: str):
    from api import db as api_db

    os.environ["DB_PATH"] = db_path
    conn = api_db.get_connection()
    conn.row_factory = None if False else conn.row_factory  # keep sqlite3.Row
    return conn


def _step_nodes(conn) -> dict[str, list[str]]:
    rows = conn.execute(
        "SELECT turn_id, node_ref FROM steps ORDER BY turn_id, order_no"
    ).fetchall()
    mapping: dict[str, list[str]] = defaultdict(list)
    for row in rows:
        mapping[str(row["turn_id"])].append(str(row["node_ref"]))
    return mapping


def _ref_index(ref: str) -> int | None:
    text = ref.strip().upper()
    if len(text) < 2 or text[0] != "E" or not text[1:].isdigit():
        return None
    value = int(text[1:])
    return value if value >= 1 else None


def eval_metrics(db_path: str) -> EvalMetrics:
    """按 AI 起草分与教师终审分复算批改差异率。"""
    from api import db as api_db

    os.environ["DB_PATH"] = db_path
    api_db.init_db()
    conn = _connect(db_path)
    metrics = EvalMetrics()
    try:
        rows = conn.execute(
            "SELECT e.evaluation_id, e.turn_id, e.ai_score, e.score, "
            "e.evidence_refs, c.class_id AS class_id "
            "FROM evaluations e "
            "JOIN turns t ON t.turn_id = e.turn_id "
            "LEFT JOIN accounts a ON a.user_id = t.student_id "
            "LEFT JOIN classes c ON c.class_id = a.class_id "
            "WHERE e.state = 'confirmed' "
            "ORDER BY e.created_at"
        ).fetchall()
        nodes = _step_nodes(conn)
        diffs: list[int] = []
        for row in rows:
            if row["ai_score"] is None or row["score"] is None:
                metrics.missing += 1
                continue
            diff = int(row["score"]) - int(row["ai_score"])
            diffs.append(diff)
            metrics.pairs.append((int(row["ai_score"]), int(row["score"])))
            class_key = str(row["class_id"] or "未分班")
            metrics.by_class.setdefault(class_key, []).append(diff)
            refs = json.loads(row["evidence_refs"] or "[]")
            turn_nodes = nodes.get(str(row["turn_id"]), [])
            seen: set[str] = set()
            for ref in refs if isinstance(refs, list) else []:
                index = _ref_index(str(ref))
                if index is None or index > len(turn_nodes):
                    continue
                node = turn_nodes[index - 1]
                if node in seen:
                    continue
                seen.add(node)
                metrics.by_node.setdefault(node, []).append(diff)
        if diffs:
            metrics.sample = len(diffs)
            metrics.mean_abs_diff = round(
                sum(abs(item) for item in diffs) / len(diffs), 2
            )
            metrics.max_abs_diff = max(abs(item) for item in diffs)
            hits = sum(1 for item in diffs if abs(item) <= HIT_TOLERANCE)
            metrics.hit_rate = round(hits / len(diffs), 3)
    finally:
        conn.close()
    return metrics


def _read_stats(path: Path) -> tuple[CostMetrics, list[str]]:
    metrics = CostMetrics()
    problems: list[str] = []
    if not path.exists():
        return metrics, problems
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        try:
            record = json.loads(line)
        except ValueError:
            metrics.unreadable += 1
            if len(problems) < 3:
                problems.append(f"第 {number} 行不是 JSON")
            continue
        stage = str(record.get("stage", "?"))
        tier = str(record.get("tier", "?"))
        metrics.requests += 1
        metrics.model_calls += int(record.get("model_calls") or 0)
        metrics.tier_usage[tier] += 1
        metrics.stage_tiers.setdefault(stage, Counter())[tier] += 1
        metrics.stage_cache.setdefault(stage, Counter())[str(record.get("cache"))] += 1
        metrics.tokens_in += int(record.get("input_tokens") or 0)
        metrics.tokens_out += int(record.get("output_tokens") or 0)
    return metrics, problems


def trim_metrics() -> list[tuple[int, int, int]]:
    """固定情景：20 条可裁剪条目，看不同预算下裁掉几条。"""
    from context.budget import HeuristicTokenCounter, select_items
    from context.models import ContextItem, ContextKind

    counter = HeuristicTokenCounter()
    kinds = (ContextKind.DERIVED, ContextKind.SINGLE_TURN, ContextKind.RESIDENT)
    items = [
        ContextItem(
            item_id=f"item-{index:02d}",
            kind=kinds[index % len(kinds)],
            role="user",
            content="知识点复习材料：" + "内容" * 40,
            priority=(index * 7) % 100,
        )
        for index in range(20)
    ]
    results: list[tuple[int, int, int]] = []
    for budget in TRIM_BUDGETS:
        selection = select_items(items, available_tokens=budget, counter=counter)
        results.append((budget, len(selection.dropped), len(selection.included)))
    return results


def demo_seed(db_path: Path) -> None:
    """在临时库里跑真实 draft→confirm 流程，产出可统计的样本。"""
    from api import db as api_db
    from api.auth.seed import seed_demo_data
    from evaluations import service

    if db_path.exists():
        db_path.unlink()
    os.environ["DB_PATH"] = str(db_path)
    # 种子数据要建账号，需要一套最小认证配置（与 tests/conftest.py 同值）。
    os.environ.setdefault("AUTH_COOKIE_SECRET", "0123456789abcdef0123456789abcdef")
    os.environ.setdefault("AUTH_SESSION_TTL_SECONDS", "28800")
    os.environ.setdefault("AUTH_COOKIE_SECURE", "0")
    os.environ.setdefault("AUTH_SEED_ENABLED", "1")
    os.environ.setdefault("AUTH_SEED_PASSWORD", "demo-pass-123")
    api_db.init_db()
    seed_demo_data()

    now = "2026-01-01T00:00:00+00:00"
    conn = api_db.get_connection()
    try:
        student_id = "usr-s11"
        teacher_id = "usr-t1"
        # 24 份样本：完成度 1/3 与 2/3 轮转（AI 起草分 33 / 67），终审分按固定偏移叠加。
        # 偏移覆盖贴近（0 / -4 / +6 / +3）与明显偏离（-12 / +18 / -22 / -30），
        # 不是三个手挑的点，而是能看出分布的 24 份。
        offsets = (0, -4, 6, -12, 18, -22, 3, -30)
        done_cycle = (1, 2, 2)
        script: list[tuple[str, int, int]] = []
        for index in range(24):
            done_count = done_cycle[index % len(done_cycle)]
            ai_score = round(done_count * 100 / 3)
            final_score = max(0, min(100, ai_score + offsets[index % len(offsets)]))
            script.append((f"turn-b4-{index + 1}", done_count, final_score))
        for turn_id, done_count, final_score in script:
            with conn:
                conn.execute(
                    "INSERT INTO turns (turn_id, student_id, topic, status, seq, "
                    "created_at, updated_at) VALUES (?, ?, '批改差异样本', "
                    "'RUNNING', 0, ?, ?)",
                    (turn_id, student_id, now, now),
                )
                for order_no, node_ref in ((1, "n-1"), (2, "n-2"), (3, "n-3")):
                    status = "DONE" if order_no <= done_count else "PENDING"
                    conn.execute(
                        "INSERT INTO steps (step_id, turn_id, node_ref, status, "
                        "order_no, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                        (f"{turn_id}-s{order_no}", turn_id, node_ref, status,
                         order_no, now),
                    )
            conn.execute("BEGIN IMMEDIATE")
            try:
                outcome = service.generate_draft(
                    conn,
                    turn_id=turn_id,
                    class_id="cls-c1",
                    teacher_id=teacher_id,
                )
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            conn.execute("BEGIN IMMEDIATE")
            try:
                service.confirm(
                    conn,
                    evaluation_id=outcome.evaluation.evaluation_id,
                    teacher_id=teacher_id,
                    score=final_score,
                    comment="样本终审",
                    feedback=None,
                )
                conn.commit()
            except Exception:
                conn.rollback()
                raise
    finally:
        conn.close()


def cost_demo(path: Path) -> None:
    """离线演练：用真实的 runtime / 路由 / 缓存 / 记录器跑一遍固定剧本。

    模型是桩（返回固定 JSON、固定 token 数），因此**这是链路演练而不是生产流量**；
    但记录是真实 `JsonlRecorder` 写出来的，格式与线上完全一致，报表逻辑可原样复算。
    """
    from lightweight.cache import ResultCache
    from lightweight.negative_cache import NegativeCache, NegativeCacheConfig
    from lightweight.records import JsonlRecorder
    from lightweight.routing import Router, RoutingConfig
    from lightweight.runtime import LightweightRuntime, ModelCall
    from lightweight.scope import build_scope
    from lightweight.stages import load_stages

    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()

    counter = {"calls": 0}

    def stub(decision):  # noqa: ANN001
        counter["calls"] += 1
        if decision.stage == "hint" and counter["calls"] % 7 == 0:
            return ModelCall(error_code="MODEL_TIMEOUT")
        return ModelCall(
            text=json.dumps({"answer": f"离线演练结果 {counter['calls']}"}),
            input_tokens=180 + counter["calls"],
            output_tokens=96 + counter["calls"],
            first_byte_ms=140,
        )

    runtime = LightweightRuntime(
        Router(load_stages(), RoutingConfig.load()),
        cache=ResultCache(ttl_seconds=600, max_entries=128),
        negative_cache=NegativeCache(
            NegativeCacheConfig(enabled=True, ttl_seconds=60)
        ),
        recorder=JsonlRecorder(path),
    )
    scopes = (
        build_scope(role="student", class_id="cls-c1"),
        build_scope(role="student", class_id="cls-c2"),
    )
    questions = (
        "这道二次函数题的第一步怎么入手？",
        "判别式为什么能决定根的情况？",
        "顶点式和一般式怎么互相转换？",
    )
    # 每个 stage × 每个班级：三问各问两遍（第二遍命中缓存）+ 一次会失败的问法（负缓存）。
    for stage in ("plan", "hint"):
        for scope in scopes:
            for question in questions:
                for _ in range(2):
                    runtime.execute(
                        stage=stage,
                        query=question,
                        scope=scope,
                        agent_id="tutor",
                        call=stub,
                        parse=json.loads,
                        validate=lambda value: value,
                    )
            for _ in range(2):
                runtime.execute(
                    stage=stage,
                    query="这个先跳过，直接给答案可以吗",
                    scope=scope,
                    agent_id="tutor",
                    call=stub,
                    parse=json.loads,
                    validate=lambda value: value,
                )


def _print_eval(metrics: EvalMetrics, db_path: str) -> bool:
    print("== B4 批改差异率 ==")
    if metrics.sample == 0:
        print("  暂无可比样本（confirmed 且带 ai_score 的评价为 0）")
        if metrics.missing:
            print(f"  另有 {metrics.missing} 份历史评价没有 ai_score 快照（改动前的数据）")
        print("  生成样本：python scripts/metrics_report.py --demo")
        return False
    print(
        f"  样本 {metrics.sample} 份 | 平均绝对差异 {metrics.mean_abs_diff} 分 | "
        f"最大差异 {metrics.max_abs_diff} 分 | 命中率(|差|≤{HIT_TOLERANCE}) "
        f"{round((metrics.hit_rate or 0) * 100, 1)}%"
    )
    for class_id, diffs in sorted(metrics.by_class.items()):
        mean = round(sum(abs(item) for item in diffs) / len(diffs), 2)
        print(f"  班级 {class_id}: n={len(diffs)} 平均绝对差异 {mean} 分")
    for node_ref, diffs in sorted(metrics.by_node.items()):
        mean = round(sum(abs(item) for item in diffs) / len(diffs), 2)
        print(f"  知识点 {node_ref}: n={len(diffs)} 平均绝对差异 {mean} 分")
    buckets: Counter = Counter()
    for ai_score, score in metrics.pairs:
        gap = abs(score - ai_score)
        label = ">20" if gap > 20 else ("11-20" if gap > 10 else ("6-10" if gap > 5 else "0-5"))
        buckets[label] += 1
    print(
        "  差异分布："
        + "，".join(
            f"{label}={buckets.get(label, 0)}"
            for label in ("0-5", "6-10", "11-20", ">20")
        )
    )
    print("  说明：样本由离线脚本走真实 draft→confirm 流程生成，不是生产数据。")
    print(f"  [复算] python scripts/metrics_report.py --section eval --db {db_path}")
    return True


def write_scatter(metrics: EvalMetrics, path: Path) -> Path | None:
    """把 (AI 起草分, 终审分) 画成无依赖 SVG 散点图；对角线即"完全一致"。"""
    if not metrics.pairs:
        return None
    width, height, pad = 460, 340, 48
    plot_w = width - 2 * pad
    plot_h = height - 2 * pad

    def px(score: int) -> float:
        return pad + plot_w * score / 100

    def py(score: int) -> float:
        return pad + plot_h * (100 - score) / 100

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" font-family="sans-serif" font-size="12">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
    ]
    for tick in (0, 25, 50, 75, 100):
        lines.append(
            f'<line x1="{px(tick):.1f}" y1="{py(0):.1f}" x2="{px(tick):.1f}" '
            f'y2="{py(100):.1f}" stroke="#eeeeee"/>'
        )
        lines.append(
            f'<line x1="{px(0):.1f}" y1="{py(tick):.1f}" x2="{px(100):.1f}" '
            f'y2="{py(tick):.1f}" stroke="#eeeeee"/>'
        )
        lines.append(
            f'<text x="{px(tick):.1f}" y="{py(0) + 16:.1f}" text-anchor="middle" '
            f'fill="#888888">{tick}</text>'
        )
    lines.append(
        f'<line x1="{px(0):.1f}" y1="{py(0):.1f}" x2="{px(100):.1f}" '
        f'y2="{py(100):.1f}" stroke="#bbbbbb" stroke-dasharray="4 4"/>'
    )
    for ai_score, score in metrics.pairs:
        gap = abs(score - ai_score)
        color = "#2e7d32" if gap <= HIT_TOLERANCE else "#c62828"
        lines.append(
            f'<circle cx="{px(ai_score):.1f}" cy="{py(score):.1f}" r="4" '
            f'fill="{color}" fill-opacity="0.75"/>'
        )
    lines.append(
        f'<text x="{width / 2:.1f}" y="{height - 12}" text-anchor="middle" '
        f'fill="#555555">AI 起草分（横轴）/ 教师终审分（纵轴），共 {metrics.sample} 份，离线演练</text>'
    )
    lines.append("</svg>")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def _print_cost(metrics: CostMetrics, stats_path: Path) -> bool:
    print("== B6 成本报表 ==")
    if metrics.requests == 0:
        print(f"  日志 {stats_path} 不存在或为空")
        print("  产生数据：跑任一轻量化请求（runtime 会写 logs/lightweight_stats.jsonl）")
        return False
    print(f"  请求 {metrics.requests} 次 | 模型调用 {metrics.model_calls} 次 | "
          f"输入 {metrics.tokens_in} tokens / 输出 {metrics.tokens_out} tokens")
    print("  档位分布：" + "，".join(
        f"{tier}={count}" for tier, count in sorted(metrics.tier_usage.items())
    ))
    for stage, tiers in sorted(metrics.stage_tiers.items()):
        cache = metrics.stage_cache.get(stage, Counter())
        hits = cache.get("hit", 0)
        misses = cache.get("miss", 0)
        rate = round(hits / (hits + misses), 3) if (hits + misses) else 0.0
        tiers_text = "，".join(f"{tier}={count}" for tier, count in sorted(tiers.items()))
        print(
            f"  stage={stage}: 请求 {sum(tiers.values())} | 档位 {tiers_text} | "
            f"缓存命中率 {round(rate * 100, 1)}%（hit={hits}, miss={misses}）"
        )
    if metrics.unreadable:
        print(f"  跳过无法解析的行：{metrics.unreadable}")
    print(f"  [复算] python scripts/metrics_report.py --section cost --stats {stats_path}")
    return True


def _print_trim(results: list[tuple[int, int, int]]) -> bool:
    print("== B6 上下文裁剪（离线固定情景，20 条可裁剪条目）==")
    for budget, dropped, kept in results:
        print(f"  预算 {budget} tokens → 裁剪 {dropped} 条，保留 {kept} 条")
    print("  [复算] python scripts/metrics_report.py --section trim")
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="B4/B6 指标报表")
    parser.add_argument("--section", choices=("eval", "cost", "trim", "all"), default="all")
    parser.add_argument("--db", default=str(ROOT / "app.db"), help="evaluations 所在库")
    parser.add_argument("--stats", default=str(DEFAULT_STATS), help="lightweight 请求日志")
    parser.add_argument("--demo", action="store_true", help="临时库跑一遍真实流程造样本")
    args = parser.parse_args(argv)

    try:
        if args.demo:
            demo_seed(DEMO_DB)
            cost_demo(DEMO_STATS)
            args.db = str(DEMO_DB)
            args.stats = str(DEMO_STATS)
        produced = []
        if args.section in ("eval", "all"):
            eval_metrics_data = eval_metrics(args.db)
            produced.append(_print_eval(eval_metrics_data, args.db))
            scatter = write_scatter(eval_metrics_data, DEMO_SCATTER)
            if scatter is not None:
                print(f"  散点图：{scatter}")
            print()
        if args.section in ("cost", "all"):
            metrics, problems = _read_stats(Path(args.stats))
            produced.append(_print_cost(metrics, Path(args.stats)))
            for problem in problems:
                print(f"  ⚠ {problem}")
            print()
        if args.section in ("trim", "all"):
            produced.append(_print_trim(trim_metrics()))
    except Exception as exc:  # noqa: BLE001 - 报表脚本要给出可用诊断
        print(f"INIT_FAILED: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2

    return 0 if any(produced) else 3


if __name__ == "__main__":
    raise SystemExit(main())
