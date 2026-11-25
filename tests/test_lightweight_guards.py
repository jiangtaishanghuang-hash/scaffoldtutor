"""X 组静态守卫（tasks.md T6-10）：证明轻量化包没有偷偷长出第二套栈。

偏差说明（写入 tech_debt #23）：
- 规格要求端点放在 `api/routes/lightweight.py`，实际落在 `api/routes/turns.py`
  以复用既有的 `get_principal` / turn 行级过滤；因此 X1 的扫描根只取
  `lightweight/`（加上 `api/routes/lightweight.py` 若将来出现）。
- 规格要求负缓存写入点是 `cache.py` 的 `NegativeCacheGate.put`；实现里是
  `negative_cache.py` 的 `NegativeCache.put`（X6 断言"定义恰好一处"）。
- X7 的快照在 T9 落地之后生成，只能证明"此后不再漂移"，无法回溯证明
  "改动前的文件零修改"。
"""

from __future__ import annotations

import ast
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "lightweight"
EXTRA_ROUTES = ROOT / "api" / "routes" / "lightweight.py"


def _scan_targets() -> list[Path]:
    files = sorted(PACKAGE.rglob("*.py"))
    if EXTRA_ROUTES.exists():
        files.append(EXTRA_ROUTES)
    return files


def _source(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_x1_no_model_sdk_in_lightweight_package() -> None:
    offenders: list[str] = []
    for path in _scan_targets():
        lowered = _source(path).lower()
        for needle in ("langchain", "openai"):
            if needle in lowered:
                offenders.append(f"{path.relative_to(ROOT)}:{needle}")

    assert offenders == []


def test_x2_no_fastapi_in_lightweight_package() -> None:
    offenders = [
        str(path.relative_to(ROOT))
        for path in _scan_targets()
        if "fastapi" in _source(path).lower()
    ]

    assert offenders == []


def test_x3_no_sqlite_or_raw_write_sql() -> None:
    write_sql = re.compile(
        r"\b(INSERT\s+INTO|UPDATE\s+\w+\s+SET|DELETE\s+FROM)\b", re.IGNORECASE
    )
    offenders: list[str] = []
    for path in _scan_targets():
        text = _source(path)
        if "sqlite3" in text.lower():
            offenders.append(f"{path.relative_to(ROOT)}:sqlite3")
        if write_sql.search(text):
            offenders.append(f"{path.relative_to(ROOT)}:sql-write")

    assert offenders == []


def test_x4_no_stage_enumeration_literal() -> None:
    """按 AST 判定 stage 枚举，避免注释/文档字符串误伤（见模块头的偏差说明）。"""
    offenders: list[str] = []
    for path in _scan_targets():
        text = _source(path)
        for number, line in enumerate(text.splitlines(), start=1):
            lowered = line.lower()
            if "literal[" in lowered and "stage" in lowered:
                offenders.append(f"{path.relative_to(ROOT)}:{number}:Literal-stage")
        tree = ast.parse(text)
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and "stage" in node.name.lower():
                bases = {getattr(base, "id", "") for base in node.bases}
                if bases & {"Enum", "StrEnum", "IntEnum"}:
                    offenders.append(f"{path.relative_to(ROOT)}:{node.name}:enum")
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    name = getattr(target, "id", "")
                    if "STAGES" in name.upper():
                        offenders.append(f"{path.relative_to(ROOT)}:{name}:literal-set")

    assert offenders == []


def test_x5_negative_cache_env_prefix_is_read_in_one_place() -> None:
    hits: set[str] = set()
    for path in ROOT.rglob("*.py"):
        relative = path.relative_to(ROOT).as_posix()
        if relative.startswith(("tests/", "scripts/", ".venv/", ".pytest-tmp/")):
            continue
        if "LW_NEGATIVE_CACHE_" in _source(path):
            hits.add(relative)

    assert hits == {"lightweight/config.py"}


def test_x6_negative_write_is_defined_once() -> None:
    """负缓存写入点唯一：全包只有 `NegativeCache.put` 接收 error_code 参数。"""
    definitions: list[str] = []
    for path in _scan_targets():
        tree = ast.parse(_source(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef) or node.name != "put":
                continue
            arguments = {argument.arg for argument in node.args.args}
            arguments |= {argument.arg for argument in node.args.kwonlyargs}
            if "error_code" in arguments:
                definitions.append(path.relative_to(ROOT).as_posix())

    assert definitions == ["lightweight/negative_cache.py"]


def test_x7_business_files_did_not_drift() -> None:
    snapshot_path = ROOT / "docs" / "lightweight_hashes.json"
    if not snapshot_path.exists():
        raise AssertionError(
            "docs/lightweight_hashes.json 缺失；运行 scripts/lightweight_snapshot.py 生成"
        )
    snapshot: dict[str, str] = json.loads(snapshot_path.read_text(encoding="utf-8"))
    changed: list[str] = []
    for relative, expected in snapshot.items():
        path = ROOT / relative
        if not path.exists():
            changed.append(f"{relative}:missing")
            continue
        # 与 scripts/lightweight_snapshot.py 保持一致：按 LF 归一后再哈希，
        # 避免 Windows 上 core.autocrlf 把行尾翻转误判成业务漂移。
        data = path.read_bytes().replace(b"\r\n", b"\n")
        actual = hashlib.sha256(data).hexdigest()
        if actual != expected:
            changed.append(relative)

    assert changed == []
