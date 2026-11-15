import {
  createRouter,
  createWebHashHistory,
  type RouteRecordRaw
} from 'vue-router'
import type { NavItem, PageMeta, RouteKey } from '@/types'

export const pageMetas: PageMeta[] = [
  { key: 'taskBoard', path: '/task-board', title: '任务台', order: 1 },
  { key: 'study', path: '/study', title: '学习', order: 2 },
  { key: 'profile', path: '/profile', title: '我的', order: 3 }
]

export const navItems: NavItem[] = [
  { key: 'taskBoard', label: '任务台', icon: 'todo-list-o', path: '/task-board' },
  { key: 'study', label: '学习', icon: 'records', path: '/study' },
  { key: 'profile', label: '我的', icon: 'user-o', path: '/profile' }
]

export const DEFAULT_ROUTE: RouteKey = 'taskBoard'

const routes: RouteRecordRaw[] = [
  { path: '/', redirect: '/task-board' },
  {
    path: '/task-board',
    name: 'taskBoard',
    component: () => import('@/student/pages/TaskBoardPage.vue'),
    meta: { title: '任务台' }
  },
  {
    path: '/study',
    name: 'study',
    component: () => import('@/student/pages/StudyPage.vue'),
    meta: { title: '学习' }
  },
  {
    path: '/profile',
    name: 'profile',
    component: () => import('@/student/pages/ProfilePage.vue'),
    meta: { title: '我的' }
  },
  {
    path: '/stream/:turnId',
    name: 'streamView',
    component: () => import('@/student/pages/StreamView.vue'),
    meta: { title: '学习' }
  },
  {
    path: '/teacher/:pathMatch(.*)*',
    name: 'teacher',
    component: () => import('@/teacher/TeacherEntry.vue'),
    meta: { title: '教师端', shell: 'bare' }
  },
  {
    path: '/login',
    name: 'login',
    component: () => import('@/auth/LoginPage.vue'),
    meta: { title: '登录', shell: 'bare' }
  },
  {
    path: '/:pathMatch(.*)*',
    name: 'notFound',
    component: () => import('@/student/pages/NotFoundPage.vue'),
    meta: { title: '页面不存在' }
  }
]

export const router = createRouter({
  history: createWebHashHistory(),
  routes
})

export function keyFromPath(path: string): RouteKey | undefined {
  return pageMetas.find((meta) => meta.path === path)?.key
}