import {
  createRouter,
  createWebHashHistory,
  type RouteRecordRaw
} from 'vue-router'
import type { NavItem, PageMeta, RouteKey } from '@/types'

export const pageMetas: PageMeta[] = [
  { key: 'taskBoard', path: '/plan/today', title: '计划', order: 1 },
  { key: 'weekly', path: '/weekly', title: '学习周报', order: 2 },
  { key: 'replay', path: '/replay', title: '支架式学伴', order: 3 },
  { key: 'profile', path: '/profile', title: '我的', order: 4 }
]

export const navItems: NavItem[] = [
  { key: 'taskBoard', label: '计划', icon: 'task', path: '/plan/today' },
  { key: 'weekly', label: '周报', icon: 'chart', path: '/weekly' },
  { key: 'replay', label: '学伴', icon: 'history', path: '/replay' },
  { key: 'profile', label: '我的', icon: 'user', path: '/profile' }
]

export const DEFAULT_ROUTE: RouteKey = 'taskBoard'

const routes: RouteRecordRaw[] = [
  { path: '/', redirect: '/task-board' },
  {
    path: '/task-board',
    redirect: '/plan/today'
  },
  {
    path: '/plan/today',
    name: 'plan',
    component: () => import('@/student/pages/TaskBoardPage.vue'),
    meta: { title: '计划', header: false }
  },
  {
    path: '/plan/week',
    redirect: '/weekly'
  },
  {
    path: '/plan/advice',
    redirect: '/weekly'
  },
  {
    path: '/plan/feedback',
    redirect: '/weekly'
  },
  {
    path: '/weekly',
    name: 'weekly',
    component: () => import('@/student/pages/TaskBoardPage.vue'),
    meta: { title: '学习周报', header: false }
  },
  {
    path: '/replay',
    name: 'replay',
    component: () => import('@/student/pages/ReplayPage.vue'),
    meta: { title: '支架式学伴', header: false }
  },
  {
    // 旧书签/旧链接兼容：不再保留独立“学习”页。
    path: '/study',
    redirect: '/replay'
  },
  {
    path: '/profile',
    name: 'profile',
    component: () => import('@/student/pages/ProfilePage.vue'),
    meta: { title: '我的', header: false }
  },
  {
    path: '/stream/:turnId',
    name: 'streamView',
    component: () => import('@/student/pages/StreamView.vue'),
    meta: { title: '本课学习', header: false, tabbar: false }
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