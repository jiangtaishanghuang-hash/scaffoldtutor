import { defineAsyncComponent, type Component } from 'vue'

export const TEACHER_PREFIX = '/teacher'
export const TEACHER_DEFAULT_PATH = '/teacher/workbench'

export type TeacherPageKey =
  | 'workbench'
  | 'classes'
  | 'plans'
  | 'evaluations'

export interface TeacherPageMeta {
  key: TeacherPageKey
  path: string
  label: string
  order: number
  icon: string
  component: Component
}

export const teacherPages: TeacherPageMeta[] = [
  {
    key: 'workbench',
    path: '/teacher/workbench',
    label: '工作台',
    order: 0,
    icon: 'dashboard',
    component: defineAsyncComponent(
      () => import('@/teacher/pages/WorkbenchPage.vue')
    )
  },
  {
    key: 'classes',
    path: '/teacher/classes',
    label: '班级管理',
    order: 1,
    icon: 'team',
    component: defineAsyncComponent(
      () => import('@/teacher/pages/ClassesPage.vue')
    )
  },
  {
    key: 'plans',
    path: '/teacher/plans',
    label: '计划审批',
    order: 2,
    icon: 'plan',
    component: defineAsyncComponent(
      () => import('@/teacher/pages/PlansPage.vue')
    )
  },
  {
    key: 'evaluations',
    path: '/teacher/evaluations',
    label: '成果评价',
    order: 3,
    icon: 'chart',
    component: defineAsyncComponent(
      () => import('@/teacher/pages/EvaluationsPage.vue')
    )
  }
]

export function resolveTeacherPage(
  segments: string[]
): TeacherPageMeta | null {
  if (segments.length === 0) {
    return teacherPages[0]
  }
  if (segments.length !== 1) {
    return null
  }
  const key = segments[0]
  if (key === '') {
    return teacherPages[0]
  }
  return teacherPages.find((page) => page.key === key) ?? null
}

export function isTeacherPath(path: string): boolean {
  return path === TEACHER_PREFIX || path.startsWith(`${TEACHER_PREFIX}/`)
}
