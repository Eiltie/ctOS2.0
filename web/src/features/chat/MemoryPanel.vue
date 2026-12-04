<script setup lang="ts">
/**
 * 对话记忆面板。
 *
 * 一个会话聊长了之后，早期对话会被压缩成一段摘要（见 modules/chat/memory.py），
 * 之后每轮对话都带着它，模型才能"记得"前面说过什么。
 *
 * 为什么让用户看得到：
 *   摘要是模型自己写的，可能记错、可能记了没用的东西。
 *   看不见就只能一直错下去；看得见才有机会清掉重来。
 *
 * 和角色记忆的区别：
 *   那个按"角色"记，换会话还记着（人设的延续）；
 *   这个按"会话"记，换个会话就是新的开始 —— 普通聊天不需要跨会话记忆。
 */
import { ref } from 'vue'
import { chatStore } from './store'

const { state } = chatStore

const clearing = ref(false)

async function doClear() {
  const sessionId = state.currentSessionId
  if (sessionId === null) return
  if (!confirm('清掉这段记忆？之后它不会再记得这个会话早期的对话。聊天记录本身不受影响。')) {
    return
  }

  clearing.value = true
  try {
    await chatStore.wipeMemory(sessionId)
  } finally {
    clearing.value = false
  }
}
</script>

<template>
  <Transition name="panel">
    <div v-if="state.memoryOpen" class="panel-mask" @click.self="chatStore.closeMemory()">
      <aside class="panel">
        <header class="panel-head">
          <div class="panel-title">它记得这段聊过什么</div>
          <button type="button" class="panel-close" @click="chatStore.closeMemory()">
            ✕
          </button>
        </header>

        <div class="panel-body">
          <div v-if="state.memoryLoading" class="panel-loading">加载中…</div>

          <template v-else-if="state.memoryText">
            <div class="memory-text">{{ state.memoryText }}</div>
            <p class="memory-note">
              聊得长了，系统会把早期的对话压成这段摘要。你现在还能往上翻到原文，
              但它之后主要靠这段来记着前面说过什么。
            </p>
          </template>

          <div v-else class="memory-empty">
            <div class="empty-icon">🌱</div>
            <div class="empty-title">还没攒出记忆</div>
            <p class="empty-desc">
              这个会话还比较短，早期内容都还在上下文里，不需要压缩。
              聊长了之后，这里会出现它记住的事。
            </p>
          </div>
        </div>

        <footer v-if="state.memoryText" class="panel-foot">
          <button type="button" class="danger-btn" :disabled="clearing" @click="doClear">
            {{ clearing ? '清空中…' : '清掉这段记忆' }}
          </button>
        </footer>
      </aside>
    </div>
  </Transition>
</template>

<style scoped>
.panel-mask {
  position: fixed;
  inset: 0;
  background: rgba(16, 24, 40, 0.18);
  z-index: var(--z-modal);
  display: flex;
  justify-content: flex-end;
}

.panel {
  width: min(420px, 92vw);
  height: 100%;
  background: var(--c-bg);
  display: flex;
  flex-direction: column;
  box-shadow: var(--sh-pop);
}

.panel-head {
  height: var(--h-head);
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 var(--s-5);
  border-bottom: 1px solid var(--c-line);
  flex-shrink: 0;
}

.panel-title {
  font-size: var(--f-md);
  font-weight: 650;
}

.panel-close {
  font-size: var(--f-sm);
  color: var(--c-text-3);
  padding: 4px 8px;
}

.panel-close:hover {
  color: var(--c-text);
}

.panel-body {
  flex: 1;
  overflow-y: auto;
  padding: var(--s-5);
}

.panel-loading {
  font-size: var(--f-sm);
  color: var(--c-text-3);
}

.memory-text {
  font-size: var(--f-sm);
  line-height: var(--lh-relaxed);
  color: var(--c-text);
  white-space: pre-wrap;
  word-break: break-word;
  padding: var(--s-4);
  background: var(--c-bg-soft);
  border-radius: var(--r-md);
}

.memory-note {
  margin-top: var(--s-3);
  font-size: var(--f-xs);
  color: var(--c-text-3);
  line-height: var(--lh-relaxed);
}

.memory-empty {
  text-align: center;
  padding: var(--s-8) var(--s-4);
}

.empty-icon {
  font-size: 32px;
  margin-bottom: var(--s-3);
}

.empty-title {
  font-size: var(--f-md);
  font-weight: 600;
  margin-bottom: var(--s-2);
}

.empty-desc {
  font-size: var(--f-sm);
  color: var(--c-text-3);
  line-height: var(--lh-relaxed);
}

.panel-foot {
  padding: var(--s-4) var(--s-5);
  border-top: 1px solid var(--c-line);
  flex-shrink: 0;
}

.danger-btn {
  width: 100%;
  padding: 9px 0;
  border-radius: var(--r-md);
  font-size: var(--f-sm);
  color: var(--c-danger);
  background: var(--c-danger-soft);
  transition: opacity var(--t-fast) var(--ease);
}

.danger-btn:hover:not(:disabled) {
  opacity: 0.85;
}

.danger-btn:disabled {
  opacity: 0.5;
}

/* 进场：从右侧滑入 */
.panel-enter-active,
.panel-leave-active {
  transition: opacity var(--t-fast) var(--ease);
}

.panel-enter-active .panel,
.panel-leave-active .panel {
  transition: transform var(--t-fast) var(--ease);
}

.panel-enter-from,
.panel-leave-to {
  opacity: 0;
}

.panel-enter-from .panel,
.panel-leave-to .panel {
  transform: translateX(16px);
}
</style>
