"""部署清单守卫：后端镜像必须带齐运行期包。

2026-12-04 复现：`deploy/Dockerfile` 停留在 P1 之前，漏 COPY 了
assessments/evaluations/gate/pathplan/progress/reports/submissions；
`api.main` 导入这些路由时 ModuleNotFoundError，uvicorn 起不来，
nginx 对登录请求只能 502/超时。本测试从运行期源码的 import 反推必需包，
新增顶层包时若忘了加 COPY，会在这里直接红。
"""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# 这些目录里的源码会进后端镜像并参与运行；scripts/tests/web/docs 不算。
RUNTIME_DIRS = (
    "api",
    "agents",
    "assessments",
    "context",
    "core",
    "evaluations",
    "gate",
    "infra",
    "lightweight",
    "pathplan",
    "plan",
    "plan_version",
    "progress",
    "reports",
    "scheduler",
    "submissions",
    "workflows",
)


def _imported_packages() -> set[str]:
    imported: set[str] = set()
    for name in RUNTIME_DIRS:
        base = ROOT / name
        if not base.is_dir():
            continue
        for path in base.rglob("*.py"):
            try:
                tree = ast.parse(path.read_text(encoding="utf-8"))
            except SyntaxError:  # pragma: no cover - 源码坏了由别的测试发现
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module:
                    imported.add(node.module.split(".")[0])
                elif isinstance(node, ast.Import):
                    imported.update(alias.name.split(".")[0] for alias in node.names)
    # 只保留仓库根目录下的包（标准库/第三方不算）
    return {
        name
        for name in imported
        if name not in {"__future__"} and (ROOT / name / "__init__.py").is_file()
    }


def _copied_paths() -> set[str]:
    text = (ROOT / "deploy" / "Dockerfile").read_text(encoding="utf-8")
    return {
        line.split()[1].rstrip("/")
        for line in text.splitlines()
        if line.startswith("COPY ") and len(line.split()) >= 2
    }


def test_backend_image_copies_all_runtime_packages() -> None:
    required = _imported_packages() | {"models.py"}
    missing = required - _copied_paths()
    assert not missing, f"deploy/Dockerfile 缺少运行期包：{sorted(missing)}"


def test_backend_image_copies_curriculum_data() -> None:
    # 2026-12-13 复现：漏 COPY curriculum，路径建议/知识地图都因
    # /app/curriculum/path_rules.yaml 不存在而 500，登录与普通页面却正常。
    assert "COPY curriculum ./curriculum" in (ROOT / "deploy" / "Dockerfile").read_text(
        encoding="utf-8"
    )


def test_backend_image_uses_single_worker() -> None:
    # sqlite 单文件 + 进程内缓存：多 worker 会各自持连接/缓存，回放与幂等都不成立
    assert '"--workers", "1"' in (ROOT / "deploy" / "Dockerfile").read_text(encoding="utf-8")


def test_nginx_proxies_api_and_health_to_backend() -> None:
    conf = (ROOT / "deploy" / "nginx.conf").read_text(encoding="utf-8")
    assert "location /api/" in conf
    assert "proxy_pass http://backend:8000;" in conf
    assert "proxy_buffering off;" in conf  # SSE 不能被缓冲
    assert "location = /health" in conf


def test_compose_exposes_web_on_8080_and_uses_env_file() -> None:
    compose = (ROOT / "deploy" / "docker-compose.yml").read_text(encoding="utf-8")
    assert '"8080:80"' in compose
    assert '"8081:80"' in compose
    assert "env_file:" in compose
    assert "backend" in compose
