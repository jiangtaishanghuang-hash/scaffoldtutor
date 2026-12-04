import { request } from '@/api/http'
import { codeToMessage } from '@/api/errors'
import type { HttpResult } from '@/types'

/**
 * 学生 × 知识点矩阵：后端只给计数，前端只负责排版。
 * 与周报分开放，避免把两张表塞进同一块。
 */
export interface MatrixNode {
  nodeRef: string
  title: string
}

export interface MatrixCell {
  nodeRef: string
  hints: number
  failed: number
  completed: number
  submissions: number
}

export interface MatrixStudent {
  studentId: string
  displayName: string
  cells: MatrixCell[]
}

export interface ClassMatrix {
  classId: string
  days: number
  startDate: string
  endDate: string
  nodes: MatrixNode[]
  students: MatrixStudent[]
}

interface MatrixNodeDto {
  node_ref: string
  title: string
}

interface MatrixCellDto {
  node_ref: string
  hints: number
  failed: number
  completed: number
  submissions: number
}

interface MatrixStudentDto {
  student_id: string
  display_name: string
  cells: MatrixCellDto[]
}

interface ClassMatrixDto {
  class_id: string
  days: number
  start_date: string
  end_date: string
  nodes: MatrixNodeDto[]
  students: MatrixStudentDto[]
}

function toMatrix(dto: ClassMatrixDto): ClassMatrix {
  return {
    classId: dto.class_id,
    days: dto.days,
    startDate: dto.start_date,
    endDate: dto.end_date,
    nodes: (dto.nodes ?? []).map((node) => ({
      nodeRef: node.node_ref,
      title: node.title
    })),
    students: (dto.students ?? []).map((student) => ({
      studentId: student.student_id,
      displayName: student.display_name,
      cells: (student.cells ?? []).map((cell) => ({
        nodeRef: cell.node_ref,
        hints: cell.hints,
        failed: cell.failed,
        completed: cell.completed,
        submissions: cell.submissions
      }))
    }))
  }
}

export async function fetchClassMatrix(
  classId: string,
  days = 7
): Promise<HttpResult<ClassMatrix>> {
  const result = await request<ClassMatrixDto>({
    path: `/api/classes/${encodeURIComponent(classId)}/matrix`,
    method: 'GET',
    query: { days: String(days) }
  })
  if (!result.ok) {
    return { ok: false, status: result.status, error: result.error }
  }
  const data = result.data
  if (!data || !Array.isArray(data.nodes) || !Array.isArray(data.students)) {
    return {
      ok: false,
      status: result.status,
      error: { code: 'UNKNOWN', message: codeToMessage('UNKNOWN') }
    }
  }
  return { ok: true, status: result.status, data: toMatrix(data) }
}
