"""轻量化运行编排：路由 → 缓存 → 单次模型调用 → 校验 → 记录（T9 C2）。

只做"接线"，不做业务：模型调用与 schema 校验都由调用方注入，
因此这里的路径可以用桩模型完整覆盖（FR-LW-06「失败不换档位、不重试」也由
"一次 execute 只调用一次 call" 保证）。
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass

from lightweight.cache import ResultCache, make_key
from lightweight.errors import LightweightError, LightweightErrorCode
from lightweight.negative_cache import NegativeCache, negative_key
from lightweight.records import JsonlRecorder, LightweightRecord
from lightweight.routing import Router, RoutingDecision
from lightweight.scope import Scope, scope_digest

DEFAULT_SCHEMA_ERROR = "OUTPUT_SCHEMA_INVALID"


@dataclass(frozen=True, slots=True)
class ModelCall:
    """调用方执行一次模型请求后的原始结果（失败时只带 error_code）。"""

    text: str | None = None
    error_code: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    first_byte_ms: int | None = None


@dataclass(frozen=True, slots=True)
class RuntimeResult:
    decision: RoutingDecision
    cache: str
    result: str
    output: object | None
    error_code: str | None
    record: LightweightRecord


class LightweightRuntime:
    def __init__(
        self,
        router: Router,
        *,
        cache: ResultCache | None = None,
        negative_cache: NegativeCache | None = None,
        recorder: JsonlRecorder | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._router = router
        self._cache = cache
        self._negative = negative_cache
        self._recorder = recorder
        self._clock = clock

    def execute(
        self,
        *,
        stage: object,
        query: str,
        scope: Scope,
        agent_id: str,
        call: Callable[[RoutingDecision], ModelCall],
        parse: Callable[[str], object],
        validate: Callable[[object], object],
        turn_id: str = "",
        prompt_version: str = "v1",
        schema_error_code: str = DEFAULT_SCHEMA_ERROR,
    ) -> RuntimeResult:
        started = self._clock()
        decision = self._router.resolve(stage)
        digest = self._router.stage_source_digest

        key = self._cache_key(decision, query, scope, prompt_version)
        cache_state = "miss"
        if self._cache is None:
            cache_state = "disabled"
            key = None
        elif not self._cache.enabled:
            cache_state = "disabled"
            key = None
        elif self._cache.ttl_seconds == 0 or key is None:
            cache_state = "skipped"
            key = None

        if key is not None and self._cache is not None:
            cached = self._cache.get(key)
            if cached is not None:
                value = cached.get("value")
                try:
                    output = validate(value)
                except Exception:
                    # 条目被篡改或 schema 已变：按未命中处理，重新调用（FR-LW-14）。
                    cache_state = "miss"
                else:
                    return self._finish(
                        decision=decision,
                        digest=digest,
                        stage=decision.stage,
                        agent_id=agent_id,
                        turn_id=turn_id,
                        cache="hit",
                        result="passed",
                        output=output,
                        error_code=None,
                        model_calls=0,
                        call=None,
                        started=started,
                    )

        if key is not None and self._negative is not None and self._negative.enabled:
            negative = self._negative.get(negative_key(key))
            if negative is not None:
                # 负缓存命中：不调用模型、不复用正向输出，错误码与首次失败一致（FR-LW-50）。
                return self._finish(
                    decision=decision,
                    digest=digest,
                    stage=decision.stage,
                    agent_id=agent_id,
                    turn_id=turn_id,
                    cache="negative_hit",
                    result="failed",
                    output=None,
                    error_code=str(negative["error_code"]),
                    model_calls=0,
                    call=None,
                    started=started,
                    negative_cache="hit",
                )

        called = call(decision)
        if called.error_code is not None:
            return self._finish(
                decision=decision,
                digest=digest,
                stage=decision.stage,
                agent_id=agent_id,
                turn_id=turn_id,
                cache=cache_state,
                result="failed",
                output=None,
                error_code=called.error_code,
                model_calls=1,
                call=called,
                started=started,
                negative_cache=self._negative_state(key, called.error_code),
            )

        if called.text is None:
            return self._finish(
                decision=decision,
                digest=digest,
                stage=decision.stage,
                agent_id=agent_id,
                turn_id=turn_id,
                cache=cache_state,
                result="failed",
                output=None,
                error_code=schema_error_code,
                model_calls=1,
                call=called,
                started=started,
                negative_cache=self._negative_state(key, schema_error_code),
            )

        try:
            output = validate(parse(called.text))
        except Exception:
            return self._finish(
                decision=decision,
                digest=digest,
                stage=decision.stage,
                agent_id=agent_id,
                turn_id=turn_id,
                cache=cache_state,
                result="failed",
                output=None,
                error_code=schema_error_code,
                model_calls=1,
                call=called,
                started=started,
                negative_cache=self._negative_state(key, schema_error_code),
            )

        if key is not None and self._cache is not None:
            self._cache.put(key, {"value": output})

        return self._finish(
            decision=decision,
            digest=digest,
            stage=decision.stage,
            agent_id=agent_id,
            turn_id=turn_id,
            cache=cache_state,
            result="passed",
            output=output,
            error_code=None,
            model_calls=1,
            call=called,
            started=started,
        )

    def _cache_key(
        self,
        decision: RoutingDecision,
        query: str,
        scope: Scope,
        prompt_version: str,
    ) -> str | None:
        try:
            return make_key(
                stage=decision.stage,
                query=query,
                scope_digest=scope_digest(scope),
                model=decision.model_id,
                prompt_version=prompt_version,
            )
        except LightweightError as exc:
            if exc.code is LightweightErrorCode.CACHE_KEY_INVALID:
                # 隔离维度不足时降级直连，不得退化成"无隔离复用"（C3）。
                return None
            raise

    def _negative_state(self, key: str | None, error_code: str) -> str:
        if self._negative is None or key is None:
            return "off"
        written = self._negative.put(
            negative_key(key),
            error_code=error_code,
            message=error_code,
        )
        return "write" if written else "skipped"

    def _finish(  # noqa: PLR0913, PLR0917
        self,
        *,
        decision: RoutingDecision,
        digest: str,
        stage: str,
        agent_id: str,
        turn_id: str,
        cache: str,
        result: str,
        output: object | None,
        error_code: str | None,
        model_calls: int,
        call: ModelCall | None,
        started: float,
        negative_cache: str = "off",
    ) -> RuntimeResult:
        duration_ms = max(0, round((self._clock() - started) * 1000))
        record = LightweightRecord(
            request_id=f"lw-{uuid.uuid4().hex[:12]}",
            turn_id=turn_id,
            stage=stage,
            agent_id=agent_id,
            tier=decision.tier,
            model_id=decision.model_id,
            cache=cache,
            result=result,
            model_calls=model_calls,
            negative_cache=negative_cache,
            stage_source_digest=digest,
            input_tokens=None if call is None else call.input_tokens,
            output_tokens=None if call is None else call.output_tokens,
            first_byte_ms=None if call is None else call.first_byte_ms,
            duration_ms=duration_ms,
            error_code=error_code,
        )
        if self._recorder is not None:
            self._recorder.record(record)
        return RuntimeResult(
            decision=decision,
            cache=cache,
            result=result,
            output=output,
            error_code=error_code,
            record=record,
        )


__all__ = ["DEFAULT_SCHEMA_ERROR", "LightweightRuntime", "ModelCall", "RuntimeResult"]
