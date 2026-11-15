from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Optional

from pydantic import BaseModel


class TurnStatus(StrEnum):
    DRAFT = "DRAFT"
    READY = "READY"
    RUNNING = "RUNNING"
    PENDING_GATE = "PENDING_GATE"
    DONE = "DONE"
    FAILED = "FAILED"


class GateState(StrEnum):
    PENDING_GATE = "PENDING_GATE"


TURN_INITIAL_STATUS: TurnStatus = TurnStatus.DRAFT
GATE_INITIAL_STATE: GateState = GateState.PENDING_GATE


class Turn(BaseModel):
    turn_id: str
    student_id: str
    topic: str
    status: TurnStatus = TURN_INITIAL_STATUS
    seq: int = 0
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class Step(BaseModel):
    step_id: str
    turn_id: str
    node_ref: Optional[str] = None
    status: str
    order_no: int
    created_at: Optional[datetime] = None


class Event(BaseModel):
    event_id: str
    turn_id: str
    type: str
    payload: dict[str, object]
    seq: int
    created_at: Optional[datetime] = None


class Gate(BaseModel):
    gate_id: str
    turn_id: str
    state: GateState = GATE_INITIAL_STATE
    submitted_at: Optional[datetime] = None
    payload_ref: Optional[str] = None


class Memory(BaseModel):
    memory_id: str
    student_id: str
    content: str
    source_ref: str
    created_at: Optional[datetime] = None


class KbCard(BaseModel):
    card_id: str
    kb_id: str
    title: str
    content: str
    scope: str
    updated_at: Optional[datetime] = None