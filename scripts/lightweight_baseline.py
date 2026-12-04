"""桩模型回放：生成同批「启用前 / 启用后」记录并渲染对比表（FR-LW-42/45）。

用途：在没有真实模型凭证的环境里，验证 T9 运行时、缓存与对比表的**真实可运行性**，
并产出一份可复算的样本。它测量的是桩模型固定延迟下的编排开销与命中行为，
**不能**当作真实模型的性能基线；真实基线需在具备凭证的环境用同一脚本换真实客户端重跑。

用法：
    python scripts/lightweight_baseline.py --out logs/baseline --render docs/lightweight_baseline.md

    # 真实模型基线（C6）：至少 20 条不同查询 + 前 10 条重放
    python scripts/lightweight_baseline.py --real --real-samples 20 \
        --out logs/baseline-real --render docs/lightweight_baseline_real_20.md
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:  # 直接 python scripts/xxx.py 时也能导入包
    sys.path.insert(0, str(_ROOT))

from lightweight.cache import ResultCache  # noqa: E402
from lightweight.records import JsonlRecorder, LightweightRecord  # noqa: E402
from lightweight.report import (  # noqa: E402
    build_comparison,
    load_records,
    render_markdown,
)
from lightweight.routing import Route, RoutingConfig, Router  # noqa: E402
from lightweight.runtime import LightweightRuntime, ModelCall  # noqa: E402
from lightweight.scope import build_scope  # noqa: E402
from lightweight.stages import StageCatalog, StageSpec  # noqa: E402

STAGE = "plan"
TIER = "large"
MODEL_ID = "stub-large-2026-11"
STUB_LATENCY_SECONDS = 0.02
QUERIES = [f"求第 {i} 题二次函数最小值" for i in range(1, 21)]
# 20 条不同查询 + 其中 10 条重放，形成可观测的命中率。
BATCH = QUERIES + QUERIES[:10]

# --real：真实模型小样本（3 条 + 2 条重放 = 5 次请求，8 次模型调用）。
REAL_QUERIES = [
    "用一句话说明二次函数图像的开口方向由什么决定",
    "求 y=x^2-4x+3 的顶点坐标，只给结果",
    "为什么抛物线对称轴是 x=-b/(2a)",
]

BASELINE_NOTE = (
    "同批回放：20 条查询 + 前 10 条重放（共 30 次），"
    "基线为「启用轻量化前」的直接模型调用"
)
ENVIRONMENT = (
    "本地桩模型：固定 20 ms 延迟、确定性输出；非真实模型，"
    "数值只反映编排开销与缓存命中行为"
)


def _catalog() -> StageCatalog:
    return StageCatalog([StageSpec(id=STAGE, title="计划", order=1)])


def _router() -> Router:
    config = RoutingConfig(
        tiers={TIER: MODEL_ID},
        routes=[Route(stage=STAGE, tier=TIER)],
        source="<stub>",
    )
    return Router(_catalog(), config)


class StubClient:
    """确定性桩：固定延迟，返回与查询长度相关的稳定文本。"""

    def complete(self, query: str) -> str:
        time.sleep(STUB_LATENCY_SECONDS)
        return f"答案：{query} 的最小值为 0。"


class RealClient:
    """真实模型客户端（OpenAI 兼容），复用 `PLAN_MODEL_*` 配置。"""

    def __init__(self, timeout_s: float = 30.0) -> None:
        from infra.model_http import OpenAICompatHttpClient

        self._client = OpenAICompatHttpClient()
        self._timeout_s = timeout_s
        if not self._client.configured:
            raise SystemExit("缺少 PLAN_MODEL_BASE_URL / PLAN_MODEL_API_KEY")

    def complete(self, query: str) -> str:
        response = self._client.complete(
            [
                {"role": "system", "content": "你是中学数学老师，回答控制在一句话内。"},
                {"role": "user", "content": query},
            ],
            timeout_s=self._timeout_s,
        )
        return response.text


def _record(
    *,
    request_id: str,
    cache: str,
    result: str,
    duration_ms: int,
    first_byte_ms: int,
    model_calls: int,
    error_code: str | None = None,
) -> LightweightRecord:
    return LightweightRecord(
        request_id=request_id,
        turn_id="",
        stage=STAGE,
        agent_id="lightweight",
        tier=TIER,
        model_id=MODEL_ID,
        cache=cache,
        result=result,
        negative_cache="off",
        model_calls=model_calls,
        stage_source_digest=Router(
            _catalog(),
            RoutingConfig(
                tiers={TIER: MODEL_ID},
                routes=[Route(stage=STAGE, tier=TIER)],
                source="<stub>",
            ),
        ).stage_source_digest,
        input_tokens=len(request_id) + 40,
        output_tokens=16,
        first_byte_ms=first_byte_ms,
        duration_ms=duration_ms,
        error_code=error_code,
    )


def run_baseline(recorder: JsonlRecorder, client: StubClient) -> None:
    """基线：不经轻量化运行时，逐条直接调用模型。"""

    for index, query in enumerate(BATCH, start=1):
        started = time.monotonic()
        client.complete(query)
        duration_ms = round((time.monotonic() - started) * 1000)
        recorder.record(
            _record(
                request_id=f"base-{index}",
                cache="disabled",
                result="passed",
                duration_ms=duration_ms,
                first_byte_ms=duration_ms,
                model_calls=1,
            )
        )


def run_after(recorder: JsonlRecorder, client: StubClient) -> None:
    """启用后：经 LightweightRuntime（路由 + 正向缓存 + 记录）。"""

    cache = ResultCache(ttl_seconds=600, max_entries=128)
    runtime = LightweightRuntime(_router(), cache=cache, recorder=recorder)
    scope = build_scope(role="student", class_id="cls-001")

    for index, query in enumerate(BATCH, start=1):
        runtime.execute(
            stage=STAGE,
            query=query,
            scope=scope,
            agent_id="lightweight",
            call=lambda _decision: ModelCall(
                text=client.complete(query),
                input_tokens=len(query),
                output_tokens=16,
                first_byte_ms=round(STUB_LATENCY_SECONDS * 1000),
            ),
            parse=lambda text: text,
            validate=lambda value: value,
            turn_id=f"turn-{index:03d}",
        )


def main(argv: list[str] | None = None) -> int:
    global BATCH, BASELINE_NOTE, ENVIRONMENT, MODEL_ID

    parser = argparse.ArgumentParser(description="桩模型回放并渲染 T9 对比表")
    parser.add_argument("--out", default="logs/baseline", help="输出目录（两个 jsonl）")
    parser.add_argument("--render", default="", help="把渲染结果写入该 markdown 文件")
    parser.add_argument(
        "--real",
        action="store_true",
        help="真实模型小样本（默认 3 条 + 2 条重放；C6 用 --real-samples 20）",
    )
    parser.add_argument(
        "--real-samples",
        type=int,
        default=3,
        help="真实模型的查询条数（默认 3；C6 验收至少 20）",
    )
    args = parser.parse_args(argv)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    baseline_path = out / "baseline.jsonl"
    after_path = out / "after.jsonl"
    for path in (baseline_path, after_path):
        path.unlink(missing_ok=True)

    if args.real:
        import os

        sample_count = max(3, args.real_samples)
        if sample_count <= len(REAL_QUERIES):
            queries = REAL_QUERIES[:sample_count]
        else:
            queries = [
                f"求第 {i} 题：y=x^2-{i}x+{i} 的最小值，只给结果"
                for i in range(1, sample_count + 1)
            ]
        replay = queries[: min(10, len(queries))]
        BATCH = queries + replay
        MODEL_ID = os.environ.get("PLAN_MODEL_ID", "unset")
        BASELINE_NOTE = (
            f"同批回放：{len(queries)} 条查询 + 前 {len(replay)} 条重放"
            f"（共 {len(BATCH)} 次），基线为「启用轻量化前」的直接模型调用"
        )
        ENVIRONMENT = (
            f"真实模型 {MODEL_ID}：{len(queries)} 条查询样本，"
            "耗时为当时网络实况；样本量达到 C6 门槛时给出 p50/p95"
        )
        client = RealClient()
    else:
        client = StubClient()
    run_baseline(JsonlRecorder(baseline_path), client)
    run_after(JsonlRecorder(after_path), client)

    table = build_comparison(
        load_records(baseline_path),
        load_records(after_path),
        baseline_note=BASELINE_NOTE,
        environment=ENVIRONMENT,
    )
    markdown = render_markdown(table)
    if args.render:
        target = Path(args.render)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(markdown + "\n", encoding="utf-8")
    print(markdown)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
