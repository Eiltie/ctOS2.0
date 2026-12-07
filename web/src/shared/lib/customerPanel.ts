/**
 * 客服浮层的开合状态。
 *
 * 为什么放在 shared/lib：
 *   按钮在壳层（AppShell）和顶栏（TopBar），浮层本体在 features/customer/，
 *   两边不在同一个路由分支上，只能靠模块级状态沟通，
 *   和 drawer.ts / sidebar.ts 的写法一致。
 *
 * 为什么这里只放「开/关」，不放消息：
 *   消息流是客服自己的事，留在 features/customer/store.ts。
 *   shared/ 不能反过来 import features/，所以这里必须是纯状态。
 */
import { ref } from 'vue'

/** 浮层是否打开 */
const open = ref(false)

/**
 * 用户有没有自己动过开关（点按钮 / 点遮罩 / 按 Esc）。
 *
 * 用在「浮层关着」的时候 —— 比如切到别的页面，顺手把客服收起来；
 * 如果用户马上又点开，就说明他还在用，不再去关它。
 */
const touched = ref(false)

function toggle() {
  touched.value = true
  open.value = !open.value
}

/** 用户明确要求打开（点悬浮按钮 / 顶栏客服按钮） */
function openByUser() {
  touched.value = true
  open.value = true
}

function close() {
  touched.value = true
  open.value = false
}

/**
 * 程序自动打开（旧地址 /customer 跳转过来时用）。
 *
 * 为什么不做「用户关过就不再弹」的判断：
 *   AppShell 只挂载一次，这个判断实际上管不到「用户关掉 → 再进旧链接」这个场景，
 *   只会添麻烦（旧链接本来就是明确要打开客服的意思）。
 */
function autoShow() {
  open.value = true
}

export const customerPanel = {
  open,
  touched,
  toggle,
  openByUser,
  close,
  autoShow,
}
