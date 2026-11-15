"""基础设施适配层。

领域层（`plan/`、`scheduler/`、`plan_version/`）只允许依赖本包，
禁止反向依赖 `api/`；这样后续把 SQLite 换成云数据库时，改动收敛在这里。
"""
