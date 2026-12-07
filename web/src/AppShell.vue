<script setup lang="ts">
/**
 * 壳层：顶栏 + 页面内容 + 客服浮层，是所有模块共同的部分。
 *
 * 结构：
 *   ┌──────────────────────────────────────────────┐
 *   │ 顶栏：品牌 · 对话 / 出行        · 账号 · 客服 │
 *   ├──────────────────────────────────────────────┤
 *   │ 页面内容（各页面自己决定要不要左侧列表）        │
 *   │                                    ┊ 客服浮层 ┊
 *   └──────────────────────────────────────────────┘
 *
 * 为什么左侧列表不放在这里：
 *   各模块的列表长得完全不一样（会话 / 出行记录），
 *   强行抽到这里会变成一堆 if。让它留在各自页面里更清楚。
 *
 * 玩法切换也不在这里：
 *   它只属于「对话」模块，现在放在对话自己的侧栏顶部，
 *   不再单独占一条横栏。
 *
 * 客服为什么放在这里而不是当一条路由：
 *   它不再是一个模块（没有自己的列表、不存会话、就一个问答框），
 *   挂在壳层上才能「在任何页面随时打开」，而且开合不切换页面。
 */
import { watch } from 'vue'
import { useRoute } from 'vue-router'
import TopBar from '@/shared/components/TopBar.vue'
import CustomerPanel from '@/features/customer/CustomerPanel.vue'
import CustomerLauncher from '@/features/customer/CustomerLauncher.vue'
import { customerPanel } from '@/shared/lib/customerPanel'

const route = useRoute()

/**
 * 旧地址 /customer 落在壳层里，这里把它当成「打开客服浮层」：
 * 有人存过书签、或者从外部链接点进来，落地时客服就已经是开着的。
 * （router.ts 里把它整页跳到 /chat?mode=customer）
 *
 * 用 watch 而不是只在 onMounted 里判断：
 *   直接访问时两种写法一样；但站内从别处跳到 /chat?mode=customer 时
 *   壳层已经挂着，只有 watch 会触发。
 */
watch(
  () => route.query.mode,
  (mode) => {
    if (String(mode ?? '') === 'customer') customerPanel.autoShow()
  },
  { immediate: true },
)

/**
 * 切换页面时自动收起客服。
 *
 * 为什么不是「不切页面就不收起」：浮层会盖住右侧 390px，
 * 用户点顶栏切到出行，多半是想看全幅的出行页；
 * 如果这次收起不是用户主动关的（他没点 ✕ / 遮罩 / Esc），
 * 点回去时会重新打开，感觉像「它还在那儿」。
 */
watch(
  () => route.path,
  () => {
    if (customerPanel.open.value && !customerPanel.touched.value) {
      customerPanel.close()
    }
    customerPanel.touched.value = false
  },
)
</script>

<template>
  <div class="shell">
    <TopBar />

    <div class="shell-body">
      <!-- 页面自己决定内容区怎么排（含左侧列表） -->
      <RouterView />
    </div>

    <!-- 客服：右下角悬浮按钮 + 右侧浮层，不占路由、不占版面 -->
    <CustomerLauncher />
    <CustomerPanel />
  </div>
</template>

<style scoped>
.shell {
  display: flex;
  flex-direction: column;
  height: 100%;
}

.shell-body {
  flex: 1;
  display: flex;
  min-height: 0; /* 关键：否则内部滚动区会被撑高，滚不动 */
}
</style>
