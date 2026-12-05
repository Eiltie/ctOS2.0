/**
 * 桌面端侧栏的收起状态。
 *
 * 为什么是全局状态：
 *   按钮在顶栏（TopBar），侧栏在页面里（SessionList / TripList），
 *   两者不在同一个组件树分支上。和移动端抽屉一样，用模块级状态最直接。
 *
 * 为什么单独一个文件而不塞进 drawer.ts：
 *   drawer.ts 管的是「手机上把侧栏做成抽屉」，这里管的是「桌面上把侧栏收起」，
 *   两套行为互不干扰：手机上永远看抽屉，桌面上才看 collapsed。
 *
 * 状态会记在 localStorage 里：
 *   侧栏收起是用户的布局偏好，刷新页面、切到别的模块都应该保持，
 *   否则每点一次链接它就自己弹回来，很烦。
 */
import { ref } from 'vue'

const STORAGE_KEY = 'ctos:sidebar-collapsed'

function readInitial(): boolean {
  if (typeof window === 'undefined') return false

  try {
    return window.localStorage.getItem(STORAGE_KEY) === '1'
  } catch {
    // 隐私模式 / 存储被禁用时，读不到就按展开处理
    return false
  }
}

/** 桌面端侧栏是否收起 */
const collapsed = ref(readInitial())

function persist(value: boolean) {
  if (typeof window === 'undefined') return

  try {
    window.localStorage.setItem(STORAGE_KEY, value ? '1' : '0')
  } catch {
    // 存不下也不影响这一次的使用，忽略即可
  }
}

function setCollapsed(value: boolean) {
  collapsed.value = value
  persist(value)
}

function toggle() {
  setCollapsed(!collapsed.value)
}

export const sidebar = {
  collapsed,
  setCollapsed,
  toggle,
}
