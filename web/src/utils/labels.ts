/** 面向学生/教师的显示文案；原始枚举和 node_ref 只留在接口与日志里。 */

const STEP_STATUS: Record<string, string> = {
  PENDING: '待开始',
  RUNNING: '进行中',
  DONE: '已完成'
}

const TURN_STATUS: Record<string, string> = {
  DRAFT: '草稿',
  PENDING_GATE: '待教师放行',
  READY: '可开始',
  RUNNING: '进行中',
  DONE: '已完成',
  REJECTED: '已退回'
}

const EVIDENCE_STATUS: Record<string, string> = {
  PENDING: '待完成',
  RUNNING: '进行中',
  DONE: '已完成',
  MISSING: '缺证据'
}

const EVENT_LABEL: Record<string, string> = {
  STEP_STARTED: '开始步骤',
  STEP_COMPLETED: '完成步骤',
  GATE_RESOLVED: '教师放行',
  HINT_SHOWN: '查看提示'
}

export function stepStatusLabel(status: string | null | undefined): string {
  return status ? STEP_STATUS[status] ?? status : ''
}

export function turnStatusLabel(status: string | null | undefined): string {
  return status ? TURN_STATUS[status] ?? status : ''
}

export function evidenceStatusLabel(status: string | null | undefined): string {
  return status ? EVIDENCE_STATUS[status] ?? status : ''
}

/** kp-2.1 → 知识点 2.1；其它自定义编号保持原样。 */
export function nodeRefLabel(ref: string | null | undefined): string {
  if (!ref) return '未标注知识点'
  const match = /^kp[-_](\d+(?:\.\d+)*)$/i.exec(ref)
  return match ? `知识点 ${match[1]}` : ref
}

/** 证据 label 里可能混着 node_ref、原始状态和事件类型，统一转成人话。 */
export function humanEvidenceLabel(label: string | null | undefined): string {
  if (!label) return ''
  return label
    .split(' · ')
    .map((part) => {
      if (EVENT_LABEL[part]) return EVENT_LABEL[part]
      if (EVIDENCE_STATUS[part]) return EVIDENCE_STATUS[part]
      if (/^kp[-_]\d/i.test(part)) return nodeRefLabel(part)
      if (/^seq\s+\d+$/i.test(part)) return part.replace(/^seq\s+/i, '第 ') + ' 条记录'
      return part
    })
    .join(' · ')
}

/** 2026-12-14T10:20:00+00:00 → 2026/12/14 18:20（本地时区）。 */
export function formatDateTime(value: string | null | undefined): string {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit'
  })
}


/** 评语/反馈里模型可能写 E1、kp-2.1、PENDING，展示前统一转成人话。 */
export function humanText(text: string | null | undefined): string {
  if (!text) return ''
  return text
    .replace(/\bE(\d+)\b/g, '证据 $1')
    .replace(/\bkp[-_](\d+(?:\.\d+)*)\b/gi, '知识点 $1')
    .replace(/\b(PENDING|RUNNING|DONE)\b/g, (status) => EVIDENCE_STATUS[status] ?? status)
}
