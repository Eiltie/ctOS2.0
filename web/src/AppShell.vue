<script setup lang="ts">
/**
 * 壳层：顶栏 + 页面内容，是所有模块共同的部分。
 *
 * 结构：
 *   ┌──────────────────────────────────────────────┐
 *   │ 顶栏：品牌 · 对话 / 出行 / 客服               │
 *   ├──────────────────────────────────────────────┤
 *   │ 页面内容（各页面自己决定要不要左侧列表）        │
 *   └──────────────────────────────────────────────┘
 *
 * 为什么左侧列表不放在这里：
 *   三个模块的列表长得完全不一样（会话 / 出行记录 / 没有），
 *   强行抽到这里会变成一堆 if。让它留在各自页面里更清楚。
 *
 * 玩法切换也不在这里：
 *   它只属于「对话」模块，现在放在对话自己的侧栏顶部，
 *   不再单独占一条横栏。
 */
import TopBar from '@/shared/components/TopBar.vue'
</script>

<template>
  <div class="shell">
    <TopBar />

    <div class="shell-body">
      <!-- 页面自己决定内容区怎么排（含左侧列表） -->
      <RouterView />
    </div>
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
