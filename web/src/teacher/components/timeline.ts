/**
 * 推演时间轴的纯展示逻辑（T-12）。
 *
 * 约束：不 import 任何 .vue 文件、不 import 网络层、不抛错。
 * 输入是接口的 snake_case 报告，输出是可直接上屏的视图模型。
 */

export interface ReplayEntryInput {
  event_id: string
  seq: number
  type: string
  payload: Record<string, unknown>
  created_at: string
  from_state: string | null
  to_state: string | null
  is_transition: boolean
  is_divergence: boolean
}

export interface ReplayReportInput {
  turn_id: string
  target_seq: number
  max_seq: number
  state: string | null
  next_seq: number
  event_count: number
  consistent: boolean
  first_divergence: number | null
  divergence_reason: string | null
  matches_current: boolean | null
  entries: ReplayEntryInput[]
  has_more: boolean
}

export interface TimelineEntry {
  seq: number
  type: string
  typeText: string
  createdAt: string
  fromStateText: string | null
  toStateText: string | null
  isTransition: boolean
  isDivergence: boolean
  /** false 表示"事件存在、但此刻状态不可知"（分歧点之后）。 */
  isKnown: boolean
  /** 事件自带的知识点引用（HINT_SHOWN / STEP_FAILED 等），没有则为 null。 */
  nodeRef: string | null
  /** 事件自带的步骤序号（STEP_STARTED / STEP_COMPLETED 等），没有则为 null。 */
  orderNo: number | null
}

export interface TimelineModel {
  turnId: string
  targetSeq: number
  maxSeq: number
  stateText: string | null
  nextSeq: number
  eventCount: number
  consistent: boolean
  firstDivergence: number | null
  reasonCode: string | null
  reasonText: string
  matchesCurrent: boolean | null
  entries: TimelineEntry[]
  hasMore: boolean
}

const STATE_LABELS: Record<string, string> = {
  DRAFT: '草稿',
  READY: '待开始',
  RUNNING: '进行中',
  PENDING_GATE: '等待确认',
  DONE: '已完成',
  FAILED: '失败',
  CANCELLED: '已取消'
}

const TYPE_LABELS: Record<string, string> = {
  TURN_CREATED: '回合创建',
  PLAN_VALIDATED: '计划生效',
  STEP_STARTED: '开始步骤',
  STEP_COMPLETED: '完成步骤',
  GATE_RESOLVED: '确认门禁',
  TURN_FAILED: '回合失败',
  STEP_CREATED: '步骤落库',
  GATE_CREATED: '等待思考（门禁）',
  HINT_SHOWN: '接收提示',
  GATE_REJECTED: '驳回门禁',
  STEP_FAILED: '步骤未通过',
  EVALUATION_INVALIDATED: '评价作废'
}

const REASON_LABELS: Record<string, string> = {
  event_empty: '事件流为空',
  seq_gap: '事件序号断号',
  payload_invalid: '事件载荷无法解析',
  guard_unsatisfied: '迁移守卫全部不成立',
  final_state_mismatch: '末态与回合记录不一致'
}

export function emptyTimelineModel(): TimelineModel {
  return {
    turnId: '',
    targetSeq: 0,
    maxSeq: 0,
    stateText: null,
    nextSeq: 1,
    eventCount: 0,
    consistent: false,
    firstDivergence: null,
    reasonCode: null,
    reasonText: '',
    matchesCurrent: null,
    entries: [],
    hasMore: false
  }
}

export function stateLabel(state: string | null): string {
  if (state === null || state.trim() === '') {
    return '未知状态'
  }
  return STATE_LABELS[state] ?? state
}

export function typeLabel(type: string): string {
  if (type.trim() === '') {
    return '未知事件'
  }
  return TYPE_LABELS[type] ?? type
}

export function describeReason(reason: string | null): string {
  if (reason === null || reason.trim() === '') {
    return ''
  }
  return REASON_LABELS[reason] ?? '推演中断'
}

function toEntry(entry: ReplayEntryInput): TimelineEntry {
  return {
    seq: entry.seq,
    type: entry.type,
    typeText: typeLabel(entry.type),
    createdAt: entry.created_at,
    fromStateText:
      entry.from_state === null ? null : stateLabel(entry.from_state),
    toStateText: entry.to_state === null ? null : stateLabel(entry.to_state),
    isTransition: entry.is_transition,
    isDivergence: entry.is_divergence,
    isKnown: !(entry.from_state === null && entry.to_state === null),
    nodeRef: readNodeRef(entry.payload),
    orderNo: readOrderNo(entry.payload)
  }
}

function readNodeRef(payload: Record<string, unknown>): string | null {
  const value = payload.node_ref
  return typeof value === 'string' && value.trim() !== '' ? value.trim() : null
}

function readOrderNo(payload: Record<string, unknown>): number | null {
  const value = payload.order_no
  return typeof value === 'number' && Number.isInteger(value) && value >= 1
    ? value
    : null
}

export function toTimelineModel(report: ReplayReportInput | null): TimelineModel {
  if (report === null) {
    return emptyTimelineModel()
  }
  const entries = Array.isArray(report.entries) ? report.entries : []
  return {
    turnId: report.turn_id,
    targetSeq: report.target_seq,
    maxSeq: report.max_seq,
    stateText: report.state === null ? null : stateLabel(report.state),
    nextSeq: report.next_seq,
    eventCount: report.event_count,
    consistent: report.consistent,
    firstDivergence: report.first_divergence,
    reasonCode: report.divergence_reason,
    reasonText: describeReason(report.divergence_reason),
    matchesCurrent: report.matches_current,
    entries: entries.map(toEntry),
    hasMore: report.has_more
  }
}

/** 下一页游标：当前页最后一条的 seq；空页返回 0。 */
export function nextPageStart(model: TimelineModel): number {
  const last = model.entries[model.entries.length - 1]
  return last === undefined ? 0 : last.seq
}

/** 首个分歧点落在第几页（0 起）；没有分歧或不在当前页内返回 0。 */
export function locateDivergencePage(
  model: TimelineModel,
  pageSize: number
): number {
  if (model.firstDivergence === null || pageSize <= 0) {
    return 0
  }
  const index = model.entries.findIndex(
    (entry) => entry.seq === model.firstDivergence
  )
  if (index < 0) {
    return 0
  }
  return Math.floor(index / pageSize)
}

export function selectPointResult(
  model: TimelineModel,
  seq: number
): TimelineEntry | null {
  return model.entries.find((entry) => entry.seq === seq) ?? null
}
