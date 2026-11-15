"""`stage` 同源派生（T9 C1）：只读 `workflows/*.yaml` 与 `skills/*.yaml`。

最小声明约定（2026-11-11 用户裁定）：任一来源文件的**顶层** `stages:` 键声明
本文件涉及的阶段，形如：

    stages:
      - id: plan         # 必填，^[a-z][a-z0-9_]{0,63}$
        title: 计划生成   # 选填，默认回退为 id
        order: 1         # 必填，正整数且全局唯一

本模块只做三件事，不内置任何 stage 字面量：

1. 读取上述两个目录下的 `*.yaml` / `*.yml`，派生受控集合；
2. 集合为空时所有 `require()` 一律 `ROUTE_STAGE_INVALID`（缺失即拒绝，C1-4）；
3. 计算 `stage_source_digest`（集合内容相同则摘要相同）与 `stage_source_refs`。

解析器是内置的 YAML 子集（块映射 / 块序列 / 标量 / 注释），不引入第三方依赖。
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

from lightweight.errors import LightweightError, LightweightErrorCode

STAGE_ID_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
SOURCE_DIRS: tuple[str, ...] = ("workflows", "skills")
DEFAULT_ROOT = Path(".")

_ALLOWED_KEYS = frozenset({"id", "title", "order"})


@dataclass(frozen=True, slots=True)
class StageSpec:
    id: str
    title: str
    order: int


class StageCatalog:
    """受控 `stage` 集合：唯一的路由入口，找不到即受控拒绝。"""

    def __init__(
        self,
        stages: Sequence[StageSpec],
        *,
        refs: Sequence[str] = (),
    ) -> None:
        self._by_id = {stage.id: stage for stage in stages}
        self._ordered = tuple(sorted(self._by_id.values(), key=lambda s: s.order))
        self._refs = tuple(refs)

    @property
    def refs(self) -> tuple[str, ...]:
        return self._refs

    @property
    def ids(self) -> tuple[str, ...]:
        return tuple(stage.id for stage in self._ordered)

    @property
    def stages(self) -> tuple[StageSpec, ...]:
        return self._ordered

    @property
    def digest(self) -> str:
        """集合摘要：与文件字节无关，只取决于派生出的阶段内容。"""
        payload = "\n".join(
            f"{stage.id}|{stage.title}|{stage.order}" for stage in self._ordered
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def __len__(self) -> int:
        return len(self._by_id)

    def __contains__(self, stage_id: object) -> bool:
        return stage_id in self._by_id

    def __iter__(self) -> Iterator[StageSpec]:
        return iter(self._ordered)

    def require(self, stage_id: object) -> StageSpec:
        if not isinstance(stage_id, str) or not stage_id:
            raise LightweightError(
                LightweightErrorCode.ROUTE_STAGE_INVALID, detail="empty"
            )
        stage = self._by_id.get(stage_id)
        if stage is None:
            raise LightweightError(
                LightweightErrorCode.ROUTE_STAGE_INVALID, detail=stage_id
            )
        return stage


def load_stages(root: str | Path = DEFAULT_ROOT) -> StageCatalog:
    """从 `workflows/`、`skills/` 派生受控集合；无来源即空集（不报错）。"""
    base = Path(root)
    stages: list[StageSpec] = []
    refs: list[str] = []

    for directory in SOURCE_DIRS:
        folder = base / directory
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.y*ml")):
            if path.suffix not in {".yaml", ".yml"}:
                continue
            text = path.read_text(encoding="utf-8")
            stages.extend(
                parse_stages(text, source=path.as_posix()),
            )
            refs.append(path.relative_to(base).as_posix())

    _reject_duplicates(stages)
    return StageCatalog(stages, refs=refs)


def parse_stages(text: str, *, source: str = "<text>") -> list[StageSpec]:
    """解析单份配置里的顶层 `stages:`；结构非法一律 `ROUTE_CONFIG_INVALID`。"""
    data = _parse_yaml_subset(text, source=source)
    if data is None:
        return []
    if not isinstance(data, dict):
        raise _bad(source, "top-level must be a mapping")

    raw = data.get("stages")
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise _bad(source, "stages must be a list")

    parsed: list[StageSpec] = []
    for index, item in enumerate(raw, start=1):
        if not isinstance(item, dict):
            raise _bad(source, f"stages[{index}] must be a mapping")
        unknown = sorted(set(item) - _ALLOWED_KEYS)
        if unknown:
            raise _bad(source, f"stages[{index}] unknown keys: {', '.join(unknown)}")
        stage_id = item.get("id")
        if not isinstance(stage_id, str) or not STAGE_ID_RE.match(stage_id):
            raise _bad(source, f"stages[{index}].id invalid")
        order_raw = item.get("order")
        try:
            order = int(str(order_raw))
        except (TypeError, ValueError):
            raise _bad(source, f"stages[{index}].order must be an integer") from None
        if order < 1:
            raise _bad(source, f"stages[{index}].order must be >= 1")
        title = item.get("title", stage_id)
        if not isinstance(title, str) or not title.strip():
            raise _bad(source, f"stages[{index}].title invalid")
        parsed.append(StageSpec(id=stage_id, title=title.strip(), order=order))
    return parsed


def _reject_duplicates(stages: Sequence[StageSpec]) -> None:
    seen_ids: dict[str, str] = {}
    seen_orders: dict[int, str] = {}
    for stage in stages:
        if stage.id in seen_ids:
            raise LightweightError(
                LightweightErrorCode.ROUTE_CONFIG_INVALID,
                detail=f"duplicate stage id: {stage.id}",
            )
        if stage.order in seen_orders:
            raise LightweightError(
                LightweightErrorCode.ROUTE_CONFIG_INVALID,
                detail=f"duplicate stage order: {stage.order}",
            )
        seen_ids[stage.id] = stage.id
        seen_orders[stage.order] = stage.id


def ensure_catalog_usable(catalog: StageCatalog) -> None:
    """装配期校验：受控阶段集合为空即拒绝，不允许"零阶段但可用"。

    `load_stages` 保持"纯加载、空集不报错"的既有语义，故把"空集即错误"的
    判定上移到装配点（`api/routes/turns.py::get_lightweight_stream_service`）。
    """

    if not catalog.stages:
        sources = ",".join(catalog.refs) or "<none>"
        raise LightweightError(
            LightweightErrorCode.ROUTE_STAGE_INVALID,
            detail=f"empty: 阶段集合为空，未在受控集合内找到任何 stage (sources={sources})",
        )


def _bad(source: str, detail: str) -> LightweightError:
    return LightweightError(
        LightweightErrorCode.ROUTE_CONFIG_INVALID,
        detail=f"{source}: {detail}",
    )


# --------------------------------------------------------------------------
# YAML 子集解析：块映射、块序列、单/双引号标量、注释。够读 stages 声明即可，
# 遇到不支持的语法（锚点、多文档、流式集合、Tab 缩进）一律报错而不是猜。
# --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Line:
    indent: int
    text: str
    number: int


def _parse_yaml_subset(text: str, *, source: str) -> object:
    lines: list[_Line] = []
    for number, raw in enumerate(text.splitlines(), start=1):
        stripped = _strip_comment(raw)
        if not stripped.strip():
            continue
        indent = len(stripped) - len(stripped.lstrip(" "))
        if "\t" in stripped[:indent]:
            raise _bad(source, f"line {number}: tab indentation")
        body = stripped.strip()
        if body.startswith("---") or body.startswith("..."):
            raise _bad(source, f"line {number}: multi-document is not supported")
        if body.startswith("&") or body.startswith("*"):
            raise _bad(source, f"line {number}: anchors are not supported")
        lines.append(_Line(indent=indent, text=body, number=number))

    if not lines:
        return None
    value, index = _parse_node(lines, 0, lines[0].indent, source=source)
    if index != len(lines):
        raise _bad(source, f"line {lines[index].number}: unexpected indentation")
    return value


def _parse_node(
    lines: Sequence[_Line], index: int, indent: int, *, source: str
) -> tuple[object, int]:
    line = lines[index]
    if line.text.startswith("- ") or line.text == "-":
        return _parse_sequence(lines, index, indent, source=source)
    return _parse_mapping(lines, index, indent, source=source)


def _parse_sequence(
    lines: Sequence[_Line], index: int, indent: int, *, source: str
) -> tuple[list[object], int]:
    items: list[object] = []
    while index < len(lines):
        line = lines[index]
        if line.indent < indent:
            break
        if line.indent != indent or not (line.text == "-" or line.text.startswith("- ")):
            raise _bad(source, f"line {line.number}: expected a list item")
        remainder = line.text[1:].strip()
        if not remainder:
            index += 1
            if index >= len(lines) or lines[index].indent <= indent:
                raise _bad(source, f"line {line.number}: empty list item")
            value, index = _parse_node(
                lines, index, lines[index].indent, source=source
            )
            items.append(value)
            continue
        value, index = _parse_item_inline(
            lines, index, indent, remainder, source=source
        )
        items.append(value)
    return items, index


def _parse_item_inline(
    lines: Sequence[_Line],
    index: int,
    indent: int,
    remainder: str,
    *,
    source: str,
) -> tuple[object, int]:
    if ":" not in remainder or remainder.startswith(("\"", "'")):
        return _parse_scalar(remainder, source=source), index + 1

    # `- key: value` 的紧凑写法：把首行换成一条虚拟行参与映射解析。
    virtual = _Line(indent=indent + 2, text=remainder, number=lines[index].number)
    rest = list(lines[index + 1 :])
    merged: list[_Line] = [virtual, *rest]
    value, consumed = _parse_mapping(merged, 0, indent + 2, source=source)
    return value, index + consumed


def _parse_mapping(
    lines: Sequence[_Line], index: int, indent: int, *, source: str
) -> tuple[dict[str, object], int]:
    result: dict[str, object] = {}
    while index < len(lines):
        line = lines[index]
        if line.indent < indent:
            break
        if line.indent != indent:
            raise _bad(source, f"line {line.number}: unexpected indentation")
        if line.text.startswith("- "):
            raise _bad(source, f"line {line.number}: unexpected list item")
        key, _, remainder = line.text.partition(":")
        key = key.strip()
        if not key:
            raise _bad(source, f"line {line.number}: empty key")
        if key in result:
            raise _bad(source, f"line {line.number}: duplicate key {key}")
        remainder = remainder.strip()
        if remainder:
            result[key] = _parse_scalar(remainder, source=source)
            index += 1
            continue
        index += 1
        if index < len(lines) and lines[index].indent > indent:
            value, index = _parse_node(lines, index, lines[index].indent, source=source)
        else:
            value = None
        result[key] = value
    return result, index


def _parse_scalar(token: str, *, source: str) -> object:
    if token.startswith(("[", "{")):
        raise _bad(source, "flow collections are not supported")
    if len(token) >= 2 and token[0] == token[-1] and token[0] in {'"', "'"}:
        return token[1:-1]
    if token in {"null", "~"}:
        return None
    return token


def _strip_comment(line: str) -> str:
    quote: str | None = None
    for position, char in enumerate(line):
        if quote is not None:
            if char == quote:
                quote = None
            continue
        if char in {'"', "'"}:
            quote = char
            continue
        if char == "#" and (position == 0 or line[position - 1].isspace()):
            return line[:position]
    return line


__all__ = [
    "DEFAULT_ROOT",
    "SOURCE_DIRS",
    "STAGE_ID_RE",
    "StageCatalog",
    "StageSpec",
    "ensure_catalog_usable",
    "load_stages",
    "parse_stages",
]
