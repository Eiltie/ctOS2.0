<script setup lang="ts">
/**
 * 玩法切换 —— 对话模块内部的「闲聊 / 角色扮演」。
 *
 * 它原来是一条横贯页面顶部的玩法条，现在收进对话侧栏顶部。
 * 这样主内容区不用为了切换玩法让出一整行，
 * 同时玩法仍然在「对话」自己的导航区域里，层级不乱。
 *
 * 玩法多了也不怕：这一条可以横向滚动，不会把侧栏撑宽。
 */
import { useRoute, useRouter } from 'vue-router'
import type { ModeDef } from '@/shared/lib/navigation'

const props = defineProps<{
  modes: ModeDef[]
}>()

const route = useRoute()
const router = useRouter()

function isActive(mode: ModeDef): boolean {
  return route.name === mode.route
}

function pick(mode: ModeDef) {
  if (mode.soon) return
  if (isActive(mode)) return
  void router.push({ name: mode.route })
}
</script>

<template>
  <div class="modebar" role="tablist" aria-label="玩法">
    <button
      v-for="mode in props.modes"
      :key="mode.route"
      type="button"
      role="tab"
      class="mode"
      :class="{
        'mode--active': isActive(mode),
        'mode--soon': mode.soon,
      }"
      :aria-selected="isActive(mode)"
      :disabled="mode.soon"
      @click="pick(mode)"
    >
      <span class="mode-icon">{{ mode.icon }}</span>
      <span>{{ mode.label }}</span>
      <span v-if="mode.soon" class="mode-soon">待上线</span>
    </button>
  </div>
</template>

<style scoped>
.modebar {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 10px 12px;
  background: var(--c-bg-sidebar);
  border-bottom: 1px solid var(--c-line);
  flex-shrink: 0;

  /* 玩法多的时候横向滚动，不换行、不撑宽侧栏 */
  overflow-x: auto;
  scrollbar-width: none;
}

.modebar::-webkit-scrollbar {
  display: none;
}

.mode {
  display: flex;
  flex: 1 0 auto;
  align-items: center;
  justify-content: center;
  gap: 5px;
  padding: 6px 10px;
  border: 1px solid transparent;
  border-radius: var(--r-md);
  background: transparent;
  font-size: var(--f-sm);
  color: var(--c-text-2);
  white-space: nowrap;
  transition:
    border-color var(--t-fast) var(--ease-soft),
    color var(--t-fast) var(--ease-soft),
    background var(--t-fast) var(--ease-soft),
    box-shadow var(--t-fast) var(--ease-soft);
}

.mode:hover:not(.mode--active):not(.mode--soon) {
  background: var(--c-bg-hover);
  color: var(--c-text);
}

.mode--active {
  border-color: var(--c-line);
  background: var(--c-bg);
  box-shadow: var(--sh-sm);
  color: var(--c-text);
  font-weight: 600;
}

.mode--soon {
  opacity: 0.55;
  cursor: default;
}

.mode-icon {
  font-size: var(--f-md);
  line-height: 1;
}

.mode-soon {
  font-size: 10px;
  color: var(--c-text-3);
  background: var(--c-bg-soft);
  border-radius: var(--r-pill);
  padding: 1px 6px;
  margin-left: 1px;
}

/* ---------- 窄屏（≤ 768px）----------
   抽屉里的宽度和桌面侧栏差不多，只需要稍微收一点内边距 */
@media (max-width: 768px) {
  .modebar {
    padding: 8px 10px;
  }

  .mode {
    padding: 7px 10px;
  }
}
</style>
