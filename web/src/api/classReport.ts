import { request } from '@/api/http'
import { codeToMessage } from '@/api/errors'
import type { HttpResult } from '@/types'

/** 班级周报：后端只给计数，前端只负责展示与导出，不二次推算。 */
export interface StudentReport {
  studentId: string
  displayName: string
  turns: number
  completed: number
  hints: number
  failed: number
  rejected: number
  submissions: number
  assessments: number
  lastActivity: string | null
  previousCompleted: number
  previousHints: number
}

export interface NodeReport {
  nodeRef: string
  title: string
  hints: number
  failed: number
  completed: number
  rejected: number
  submissions: number
}

export interface ClassReport {
  classId: string
  days: number
  startDate: string
  endDate: string
  studentCount: number
  activeStudents: number
  turns: number
  completed: number
  hints: number
  failed: number
  rejected: number
  submissions: number
  assessments: number
  degradedEvaluations: number
  confirmedEvaluations: number
  meanAbsDiff: number | null
  hitRate: number | null
  students: StudentReport[]
  previousStartDate: string
  previousEndDate: string
  previousTurns: number
  previousCompleted: number
  previousHints: number
  previousFailed: number
  previousSubmissions: number
  nodes: NodeReport[]
}

interface StudentReportDto {
  student_id: string
  display_name: string
  turns: number
  completed: number
  hints: number
  failed: number
  rejected: number
  submissions: number
  assessments: number
  last_activity: string | null
  previous_completed: number
  previous_hints: number
}

interface NodeReportDto {
  node_ref: string
  title: string
  hints: number
  failed: number
  completed: number
  rejected: number
  submissions: number
}

interface ClassReportDto {
  class_id: string
  days: number
  start_date: string
  end_date: string
  student_count: number
  active_students: number
  turns: number
  completed: number
  hints: number
  failed: number
  rejected: number
  submissions: number
  assessments: number
  degraded_evaluations: number
  confirmed_evaluations: number
  mean_abs_diff: number | null
  hit_rate: number | null
  students: StudentReportDto[]
  previous_start_date: string
  previous_end_date: string
  previous_turns: number
  previous_completed: number
  previous_hints: number
  previous_failed: number
  previous_submissions: number
  nodes: NodeReportDto[]
}

function toStudentReport(dto: StudentReportDto): StudentReport {
  return {
    studentId: dto.student_id,
    displayName: dto.display_name,
    turns: dto.turns,
    completed: dto.completed,
    hints: dto.hints,
    failed: dto.failed,
    rejected: dto.rejected,
    submissions: dto.submissions,
    assessments: dto.assessments,
    lastActivity: dto.last_activity,
    previousCompleted: dto.previous_completed ?? 0,
    previousHints: dto.previous_hints ?? 0
  }
}

export function toClassReport(dto: ClassReportDto): ClassReport {
  return {
    classId: dto.class_id,
    days: dto.days,
    startDate: dto.start_date,
    endDate: dto.end_date,
    studentCount: dto.student_count,
    activeStudents: dto.active_students,
    turns: dto.turns,
    completed: dto.completed,
    hints: dto.hints,
    failed: dto.failed,
    rejected: dto.rejected,
    submissions: dto.submissions,
    assessments: dto.assessments,
    degradedEvaluations: dto.degraded_evaluations,
    confirmedEvaluations: dto.confirmed_evaluations,
    meanAbsDiff: dto.mean_abs_diff,
    hitRate: dto.hit_rate,
    students: (dto.students ?? []).map(toStudentReport),
    previousStartDate: dto.previous_start_date ?? '',
    previousEndDate: dto.previous_end_date ?? '',
    previousTurns: dto.previous_turns ?? 0,
    previousCompleted: dto.previous_completed ?? 0,
    previousHints: dto.previous_hints ?? 0,
    previousFailed: dto.previous_failed ?? 0,
    previousSubmissions: dto.previous_submissions ?? 0,
    nodes: (dto.nodes ?? []).map((item) => ({
      nodeRef: item.node_ref,
      title: item.title,
      hints: item.hints,
      failed: item.failed,
      completed: item.completed,
      rejected: item.rejected,
      submissions: item.submissions
    }))
  }
}

export async function fetchClassReport(
  classId: string,
  days = 7
): Promise<HttpResult<ClassReport>> {
  const result = await request<ClassReportDto>({
    path: `/api/classes/${encodeURIComponent(classId)}/report`,
    method: 'GET',
    query: { days: String(days) }
  })
  if (!result.ok) {
    return { ok: false, status: result.status, error: result.error }
  }
  const data = result.data
  if (!data || !Array.isArray(data.students)) {
    return {
      ok: false,
      status: result.status,
      error: {
        code: 'UNKNOWN',
        message: codeToMessage('UNKNOWN')
      }
    }
  }
  return { ok: true, status: result.status, data: toClassReport(data) }
}

/** 导出 Markdown：数字与页面一致，口径写在表头，便于教研组直接贴进周报。 */
export function toMarkdown(report: ClassReport): string {
  const lines: string[] = []
  lines.push(`# 班级周报 · ${report.classId}`)
  lines.push('')
  lines.push(
    `窗口：${report.startDate} 至 ${report.endDate}（${report.days} 天，UTC；右端取最后一条事件所在日）`
  )
  if (report.previousStartDate !== '') {
    lines.push(
      `上一周期：${report.previousStartDate} 至 ${report.previousEndDate}（等长窗口，同口径；用于对比，不参与本周统计）`
    )
  }
  lines.push('')
  lines.push(
    `学生 ${report.studentCount} 人（活跃 ${report.activeStudents} 人）｜回合 ${report.turns}｜完成步数 ${report.completed}｜提示 ${report.hints}｜未通过 ${report.failed}｜驳回 ${report.rejected}｜提交物 ${report.submissions}｜前测 ${report.assessments}`
  )
  lines.push(
    `上周同期：回合 ${report.previousTurns}｜完成步数 ${report.previousCompleted}｜提示 ${report.previousHints}｜未通过 ${report.previousFailed}｜提交物 ${report.previousSubmissions}`
  )
  const diff =
    report.meanAbsDiff === null
      ? '样本不足'
      : `平均绝对差异 ${report.meanAbsDiff.toFixed(2)} 分，命中率 ${((report.hitRate ?? 0) * 100).toFixed(1)}%`
  lines.push(`批改：终审 ${report.confirmedEvaluations} 份，降级 ${report.degradedEvaluations} 份；${diff}`)
  lines.push('')
  lines.push('| 学生 | 回合 | 完成步数 | 提示 | 未通过 | 驳回 | 提交物 | 前测 | 上周完成 | 上周提示 | 最后活动 |')
  lines.push('| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |')
  for (const student of report.students) {
    lines.push(
      `| ${student.displayName} | ${student.turns} | ${student.completed} | ${student.hints} | ${student.failed} | ${student.rejected} | ${student.submissions} | ${student.assessments} | ${student.previousCompleted} | ${student.previousHints} | ${student.lastActivity ?? '—'} |`
    )
  }
  lines.push('')
  if (report.nodes.length > 0) {
    lines.push('| 知识点 | 提示 | 未通过 | 完成 | 驳回 | 提交物 |')
    lines.push('| --- | --- | --- | --- | --- | --- |')
    for (const node of report.nodes) {
      lines.push(
        `| ${node.title}（${node.nodeRef}） | ${node.hints} | ${node.failed} | ${node.completed} | ${node.rejected} | ${node.submissions} |`
      )
    }
    lines.push('')
  }
  lines.push('> 只数事件，不判断进步或退步；窗口内没有记录的学生显示 0，不代表未参与。')
  return lines.join('\n')
}
