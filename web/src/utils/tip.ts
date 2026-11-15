import { showToast } from 'vant'
import 'vant/es/toast/style'

export function showPendingTip(feature: string): void {
  showToast(`「${feature}」功能开发中，敬请期待`)
}