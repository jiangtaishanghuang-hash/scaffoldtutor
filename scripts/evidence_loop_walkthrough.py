"""Walk the personalized evidence loop over the real HTTP API and local SQLite.

Run from the repository root with:
    PYTHONPATH=.pytest-shim .venv/Scripts/python.exe scripts/evidence_loop_walkthrough.py

The dedicated database is recreated on every run. No external database or cloud
service is used; plan generation explicitly supplies local course materials.
"""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
if os.name == "nt":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

DB_FILE = ROOT / ".pytmp" / "evidence-loop.db"
os.environ["AUTH_COOKIE_SECRET"] = "0123456789abcdef0123456789abcdef"
os.environ["AUTH_SESSION_TTL_SECONDS"] = "28800"
os.environ["AUTH_COOKIE_SECURE"] = "0"
os.environ["AUTH_SEED_ENABLED"] = "1"
os.environ["AUTH_SEED_PASSWORD"] = "demo-pass-123"
os.environ["DB_PATH"] = str(DB_FILE)

if DB_FILE.exists():
    DB_FILE.unlink()
DB_FILE.parent.mkdir(parents=True, exist_ok=True)

from fastapi.testclient import TestClient  # noqa: E402

from api import db as api_db  # noqa: E402
from api.auth.seed import seed_demo_data  # noqa: E402
from api.main import app  # noqa: E402

MATERIALS = [
    {"node_ref": "kp-2.1", "title": "Quadratic functions and graphs"},
    {"node_ref": "kp-2.2", "title": "Vertex, symmetry axis and extrema"},
    {"node_ref": "kp-2.3", "title": "Quadratic applications"},
]
CORRECT_ANSWERS = {"Q1": "A", "Q2": "C", "Q3": "B", "Q4": "A", "Q5": "D"}
INCORRECT_ANSWERS = {"Q1": "B", "Q2": "B", "Q3": "A", "Q4": "C", "Q5": "A"}


def expect(response, status: int, label: str) -> dict:
    payload = response.json()
    if response.status_code != status:
        raise SystemExit(
            f"{label}: expected HTTP {status}, got {response.status_code}: {payload}"
        )
    print(f"HTTP {status} {label}")
    return payload


def login(username: str) -> TestClient:
    client = TestClient(app)
    expect(
        client.post(
            "/api/auth/login",
            json={"username": username, "password": "demo-pass-123"},
        ),
        200,
        f"login {username}",
    )
    return client


def create_turn(student: TestClient, student_id: str, topic: str) -> str:
    created = expect(
        student.post(
            "/api/turns", json={"student_id": student_id, "topic": topic}
        ),
        201,
        f"create turn for {student_id}",
    )
    turn_id = created["turn_id"]
    generated = expect(
        student.post(
            f"/api/turns/{turn_id}/plan/generate",
            json={"goal": "Study quadratic functions", "materials": MATERIALS},
        ),
        201,
        f"generate local material plan {turn_id}",
    )
    if generated.get("plan_source") != "materials":
        raise SystemExit("plan generation did not use the explicit local materials mode")
    print(f"Local plan source: {generated['plan_source']}")
    return turn_id


def submit_answers(student: TestClient, turn_id: str, answers: dict[str, str]) -> None:
    expect(
        student.post(f"/api/turns/{turn_id}/assessments", json={"answers": answers}),
        201,
        f"submit pre-assessment {turn_id}",
    )


def main() -> None:
    api_db.init_db()
    seed_demo_data()
    student1 = login("student1")
    student2 = login("student2")
    teacher = login("teacher1")

    turn1 = create_turn(student1, "usr-s11", "Quadratic functions: learner A")
    turn2 = create_turn(student2, "usr-s12", "Quadratic functions: learner B")
    submit_answers(student1, turn1, CORRECT_ANSWERS)
    submit_answers(student2, turn2, INCORRECT_ANSWERS)
    expect(
        student1.put(
            "/api/preferences",
            json={
                "explanation_style": "examples_first",
                "session_minutes": 30,
                "learning_goal": "",
            },
        ),
        200,
        "save learner A preferences",
    )
    expect(
        student2.put(
            "/api/preferences",
            json={
                "explanation_style": "concise",
                "session_minutes": 45,
                "learning_goal": "",
            },
        ),
        200,
        "save learner B preferences",
    )

    first1 = expect(
        student1.post(
            f"/api/turns/{turn1}/submissions",
            json={"content": "My first solution: complete the square.", "node_ref": "kp-2.1"},
        ),
        201,
        "learner A first submission",
    )
    expect(
        student2.post(
            f"/api/turns/{turn2}/submissions",
            json={"content": "I am unsure how to find the vertex.", "node_ref": "kp-2.2"},
        ),
        201,
        "learner B first submission",
    )

    adjustment1 = expect(
        teacher.post(f"/api/turns/{turn1}/path/adjustments"),
        201,
        "learner A personalized path proposal",
    )
    adjustment2 = expect(
        teacher.post(f"/api/turns/{turn2}/path/adjustments"),
        201,
        "learner B personalized path proposal",
    )
    actions1 = {item["node_ref"]: item["action"] for item in adjustment1["actions"]}
    actions2 = {item["node_ref"]: item["action"] for item in adjustment2["actions"]}
    if actions1 == actions2:
        raise SystemExit("personalized path proposals did not differ")
    if adjustment1["preference_snapshot"] == adjustment2["preference_snapshot"]:
        raise SystemExit("path proposals did not retain each learner's preference snapshot")
    print(f"Path comparison differs: A={actions1}; B={actions2}")

    draft = expect(
        teacher.post(
            f"/api/turns/{turn1}/evaluations/draft",
            json={"class_id": "cls-c1", "evidence_refs": ["E1"]},
        ),
        200,
        "teacher evaluation draft with E1",
    )["evaluation"]
    pinned = next(
        item for item in draft["evidence_items"] if item["ref_id"] == first1["submission_id"]
    )
    if pinned.get("content") != "My first solution: complete the square.":
        raise SystemExit("teacher draft did not resolve E1 to original submission text")
    print(f"Teacher opened E1: {pinned['content']}")

    confirmed = expect(
        teacher.post(
            f"/api/evaluations/{draft['evaluation_id']}/confirm",
            json={"score": 82, "comment": "Good setup", "feedback": "Explain the vertex step."},
        ),
        200,
        "teacher confirms feedback",
    )
    expect(student1.get(f"/api/turns/{turn1}/evaluation"), 200, "student sees confirmed feedback")

    revised = expect(
        student1.post(
            f"/api/turns/{turn1}/submissions",
            json={
                "content": "Revision 2: completing the square gives the vertex.",
                "node_ref": "kp-2.1",
                "supersedes_id": first1["submission_id"],
            },
        ),
        201,
        "learner A submits linked revision",
    )
    expect(
        student1.post(
            f"/api/turns/{turn1}/submissions",
            json={"content": "Additional note for another node.", "node_ref": "kp-2.2"},
        ),
        201,
        "unrelated new submission",
    )
    history = expect(student1.get(f"/api/turns/{turn1}/submissions"), 200, "submission history")
    if len(history["items"]) != 3:
        raise SystemExit("submission history should retain original and both later records")
    if revised["supersedes_id"] != first1["submission_id"] or revised["revision_no"] != 2:
        raise SystemExit("revision link or revision number was not returned")

    visible = expect(
        student1.get(f"/api/turns/{turn1}/evaluation"), 200, "confirmed evaluation after new submission"
    )
    original_pin = next(
        item for item in visible["evidence_items"] if item["ref_id"] == first1["submission_id"]
    )
    if original_pin.get("content") != pinned["content"]:
        raise SystemExit("confirmed evaluation pin drifted after later submissions")
    print(f"Pinned evaluation {confirmed['evaluation_id']} still resolves original submission.")

    updated = expect(
        teacher.post(f"/api/turns/{turn1}/path/adjustments"),
        201,
        "updated path proposal after revision",
    )
    kp21 = next(item for item in updated["actions"] if item["node_ref"] == "kp-2.1")
    if revised["submission_id"] not in kp21["reason"]:
        raise SystemExit("updated path reason does not cite the latest submission pin")
    print(f"Updated path cites revision pin {revised['submission_id']}.")

    expect(
        teacher.post(
            f"/api/path/adjustments/{updated['adjustment_id']}/approve",
            json={"note": "Approved after reviewing the evidence."},
        ),
        200,
        "teacher approves updated path",
    )
    plan = expect(student1.get(f"/api/turns/{turn1}/plan"), 200, "student sees approved plan")
    if plan.get("plan_version") != 2:
        raise SystemExit("approved path was not published as the current plan version")
    expect(student1.post(f"/api/turns/{turn1}/steps/1/start"), 200, "student continues same turn")
    print("Evidence loop completed: assess -> submit -> evaluate -> revise -> approve -> continue.")


if __name__ == "__main__":
    main()
