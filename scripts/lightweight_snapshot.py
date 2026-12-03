"""生成 X7 快照：T9 之外业务文件的 sha256（`docs/lightweight_hashes.json`）。

用途：`tests/test_lightweight_guards.py::test_x7_business_files_did_not_drift`
守住"轻量化改造不得反向改动业务模块"。改动业务文件后必须显式重跑本脚本，
让 diff 出现在快照里，而不是悄悄漂移。

偏差：真正的 T0-1 快照应在 T9 动工前生成；本快照在 T9 落地后补拍，
只能证明"此后不再漂移"。
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGETS = (
    "api",
    "agents",
    "assessments",
    "context",
    "core",
    "evaluations",
    "gate",
    "infra",
    "plan",
    "plan_version",
    "pathplan",
    "progress",
    "reports",
    "scheduler",
    "submissions",
)
SINGLE_FILES = ("models.py",)
OUTPUT = ROOT / "docs" / "lightweight_hashes.json"


def collect() -> dict[str, str]:
    files: list[Path] = []
    for directory in TARGETS:
        base = ROOT / directory
        if base.is_dir():
            files.extend(sorted(base.rglob("*.py")))
    for name in SINGLE_FILES:
        path = ROOT / name
        if path.is_file():
            files.append(path)
    digests: dict[str, str] = {}
    for path in files:
        relative = path.relative_to(ROOT).as_posix()
        # 行尾归一：Windows 下 core.autocrlf=true 会让 checkout 把 LF 写成 CRLF，
        # 直接对字节哈希会把"行尾翻转"误判成业务漂移（X7 假红）。统一按 LF 计算。
        data = path.read_bytes().replace(b"\r\n", b"\n")
        digests[relative] = hashlib.sha256(data).hexdigest()
    return dict(sorted(digests.items()))


def main() -> int:
    digests = collect()
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(
        json.dumps(digests, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(f"{len(digests)} files -> {OUTPUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
