"""回合卡点热力图领域包：阶段口径、聚合与节点下钻。

本包只承载热力图的领域实现，HTTP 入口位于 ``api.routes.turn_heatmap``；
包初始化阶段不导入任何业务子模块，避免导入副作用。
"""

from __future__ import annotations