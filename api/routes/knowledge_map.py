"""知识地图端点：只读投影，不写库。

地图是"节点 + 先修关系 + 当前状态"的一次投影：节点与状态来自状态摘要，
先修关系来自课程规则。同一份证据必须画出同一张图，所以层号由最长先修链算得，
没有任何随机布局。
"""

from __future__ import annotations

import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, Path

from api.auth.dependencies import get_principal
from api.auth.models import Principal, Role
from api.db import get_connection
from api.errors import ApiError
from api.schemas import KnowledgeMapEdgeView, KnowledgeMapNodeView, KnowledgeMapResponse
from pathplan import map_service
from pathplan.errors import PathError

router = APIRouter(prefix="/api/turns", tags=["knowledge-map"])

TurnId = Annotated[str, Path(min_length=1, max_length=64)]


@router.get("/{turn_id}/path/map", response_model=KnowledgeMapResponse)
def get_knowledge_map(
    turn_id: TurnId,
    principal: Principal = Depends(get_principal),
) -> KnowledgeMapResponse:
    conn = get_connection()
    try:
        knowledge_map = map_service.load_map(
            conn,
            turn_id=turn_id,
            actor_id=principal.user_id,
            is_student=principal.role is Role.STUDENT,
        )
    except PathError as exc:
        raise ApiError(exc.status_code, str(exc.code), exc.message) from exc
    except sqlite3.Error as exc:
        raise ApiError(503, "STORAGE_UNAVAILABLE", "knowledge map unavailable") from exc
    finally:
        conn.close()

    nodes = [
        KnowledgeMapNodeView(
            node_ref=node.node_ref,
            title=node.title,
            level=node.level,
            prerequisites=list(node.prerequisites),
            depth=node.depth,
            last_event_at=node.last_event_at,
        )
        for node in knowledge_map.nodes
    ]
    edges = [
        KnowledgeMapEdgeView(from_node=edge.from_node, to_node=edge.to_node)
        for edge in knowledge_map.edges
    ]
    return KnowledgeMapResponse(
        course_id=knowledge_map.course_id,
        course_title=knowledge_map.course_title,
        nodes=nodes,
        edges=edges,
        total=len(nodes),
    )
