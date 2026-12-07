<script setup lang="ts">
/**
 * 客服浮层的入口（demo）。
 *
 * 两种入口，共用同一个状态：
 *   1. 右下角悬浮按钮（常驻，随时能开）
 *   2. 顶栏右上角的「客服」按钮（从顶栏原来那个 tab 的位置挪过来）
 *
 * 为什么按钮只在 open 为 false 时出现：
 *   浮层打开时它还挂在右下角会盖住面板底部的输入框。
 *   要关，用面板右上角的 ✕、点遮罩、按 Esc，或者再点一次顶栏那个客服按钮。
 */
import { customerPanel } from '@/shared/lib/customerPanel'
import { customerStore } from './store'

const { open } = customerPanel
</script>

<template>
  <Transition name="launcher">
    <button
      v-if="!open"
      type="button"
      class="launcher"
      title="智能客服"
      aria-label="打开智能客服"
      @click="customerPanel.openByUser()"
    >
      <svg
        width="20"
        height="20"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        stroke-width="1.9"
        stroke-linecap="round"
        stroke-linejoin="round"
        aria-hidden="true"
      >
        <path d="M4 13a8 8 0 0 1 16 0v3.5a2.5 2.5 0 0 1-2.5 2.5H15" />
      </svg>

      <!-- 聊过之后挂一个小点，提示「里面还有内容」 -->
      <span v-if="customerStore.hasMessages.value" class="launcher-badge" />
    </button>
  </Transition>
</template>

<style scoped>
.launcher {
  position: fixed;
  right: var(--s-6);
  bottom: var(--s-6);
  z-index: var(--z-toast);
  display: grid;
  place-items: center;
  width: 48px;
  height: 48px;
  border-radius: var(--r-pill);
  background: var(--c-text);
  color: var(--c-text-inverse);
  box-shadow: var(--sh-pop);
  transition:
    transform var(--t-fast) var(--ease-soft),
    background var(--t-fast) var(--ease-soft);
}

.launcher:hover {
  background: var(--c-coffee);
  transform: translateY(-2px);
}

.launcher:active {
  transform: translateY(0);
}

.launcher-badge {
  position: absolute;
  top: 8px;
  right: 8px;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--c-brand);
  box-shadow: 0 0 0 2px var(--c-text);
}

.launcher-enter-active,
.launcher-leave-active {
  transition:
    opacity var(--t-fast) var(--ease-soft),
    transform var(--t-fast) var(--ease-soft);
}

.launcher-enter-from,
.launcher-leave-to {
  opacity: 0;
  transform: scale(0.9);
}

@media (max-width: 768px) {
  .launcher {
    right: var(--m-pad);
    bottom: calc(var(--s-4) + env(safe-area-inset-bottom, 0px));
  }
}
</style>
