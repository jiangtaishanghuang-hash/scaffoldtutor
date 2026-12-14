import { showToast } from 'vant'
import 'vant/es/toast/style'

/**
 * 全端统一的轻提示（教师端 / 学生端 / 登录页）。
 *
 * 为什么收口：此前 14 个文件各自 `showToast('…')`，成功、失败、纯提示长得一模一样，
 * 用户只能靠读文字判断结果。这里按语义分三档，图标与时长一次定好：
 * - 成功：勾图标，2.4s（操作已生效，看到了就走）
 * - 失败：叉图标，3s（要读完整句，多给 0.6s）
 * - 提示：无图标，2.4s（"请先选班级"这类引导，不制造"出事了"的错觉）
 *
 * 进行中的反馈不在这里做：所有异步动作都有按钮级 loading/禁用态，
 * 再加一个全局 loading toast 会和它抢视线。
 */
const SUCCESS_DURATION = 2400
const FAILURE_DURATION = 3000
const INFO_DURATION = 2400

export function toastSuccess(message: string): void {
  showToast({ message, icon: 'success', duration: SUCCESS_DURATION })
}

export function toastError(message: string): void {
  showToast({ message, icon: 'fail', duration: FAILURE_DURATION })
}

export function toastInfo(message: string): void {
  showToast({ message, duration: INFO_DURATION })
}
