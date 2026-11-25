"""成果检验（T20）与 AI 预批改 / 证据熔断（T23）。

设计要点：
- 一条 `evaluations` 记录就是一个"批改事实"，state 只有 draft/confirmed/invalidated
  三态；invalidated 是终态，用于"整份草稿作废"，而不是把坏数据删掉。
- 证据引用只存 `E<n>` 编号；编号到实体（step/event）的映射由
  `evaluations.evidence` 在写入时回查，模型无法凭空造出证据。
- 熔断器按班级记账：伪造引用一次即 OPEN（硬条件），连续失败率达标也 OPEN；
  OPEN 期间草稿生成直接拒绝，降级为"规则批改 + 人工终审"。
"""
