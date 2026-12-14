from __future__ import annotations

import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))


def load_env(path: Path) -> None:
    for line in path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


load_env(Path(".env"))
os.environ.update(
    {
        "DB_PATH": "real_model_verify.db",
        "PLAN_NODE_WHITELIST": "kp-2.1,kp-2.2,kp-2.3",
        "AUTH_COOKIE_SECRET": "0123456789abcdef0123456789abcdef",
        "AUTH_COOKIE_SECURE": "0",
        "AUTH_SEED_ENABLED": "1",
        "AUTH_SEED_PASSWORD": os.environ.get("AUTH_SEED_PASSWORD", "demo-pass-123"),
    }
)

db = Path(os.environ["DB_PATH"])
if db.exists():
    db.unlink()

from fastapi.testclient import TestClient  # noqa: E402

from api import db as api_db  # noqa: E402
from api.auth.seed import seed_demo_data  # noqa: E402
from api.main import app  # noqa: E402

api_db.init_db()
seed_demo_data()
client = TestClient(app)
login = client.post(
    "/api/auth/login",
    json={
        "username": "student1",
        "password": os.environ["AUTH_SEED_PASSWORD"],
    },
)
print("login", login.status_code)
if login.status_code != 200:
    print(login.text[:300])
    raise SystemExit(1)

turn = client.post("/api/turns", json={"student_id": "usr-s11", "topic": "二次函数的图像"})
print("create_turn", turn.status_code)
if turn.status_code != 201:
    print(turn.text[:500])
    raise SystemExit(1)
turn_id = turn.json()["turn_id"]

started = time.time()
gen = client.post(
    f"/api/turns/{turn_id}/plan/generate",
    json={"goal": "两周内学会二次函数的图像与性质"},
)
elapsed = int((time.time() - started) * 1000)
print("generate", gen.status_code, "elapsed_ms", elapsed)
if gen.status_code != 201:
    print(gen.text[:800])
    raise SystemExit(1)

body = gen.json()
print("plan_version", body.get("plan_version"))
print("plan_id", body.get("plan_id"))
print("plan_source", body.get("plan_source"))
nodes = body.get("plan", {}).get("nodes", [])
deps = body.get("plan", {}).get("dependencies", [])
print(
    "nodes",
    len(nodes),
    [(n.get("node_id"), n.get("node_ref"), n.get("title")) for n in nodes],
)
print("deps", len(deps), [(d.get("from_node"), d.get("to_node")) for d in deps])

detail = client.get(f"/api/turns/{turn_id}")
print(
    "turn_status",
    detail.status_code,
    detail.json().get("turn", {}).get("status") if detail.status_code == 200 else "",
)
if detail.status_code == 200:
    print("steps", len(detail.json().get("steps", [])))
