<script setup lang="ts">
/**
 * 出行里的一轮。
 *
 * 现在没有「三种形态」了，一轮就是：
 *   1. 用户提问
 *   2. Agent 的回答（流式，一段自然语言）
 *   3. 回答下面折叠的工具调用痕迹（它查了什么）
 *   4. 如果需要，一张「等你拍板」的卡片
 *
 * 工具痕迹默认收起。这样界面干净，但想核对它查了什么可以点开看。
 */
import { computed, ref } from 'vue'
import type { TripTurn } from './events'
import AskPanel from './AskPanel.vue'
import AttachmentImage from '@/shared/attachments/AttachmentImage.vue'
import MarkdownBlock from '@/shared/components/MarkdownBlock.vue'
import { tripStore } from './store'

const props = defineProps<{
  turn: TripTurn
  /** 这一轮之后还有没有别的轮（用来决定要不要留间隔） */
  isLast: boolean
}>()

/** 工具痕迹默认收起 */
const showTools = ref(false)

const hasTools = computed(() => props.turn.tools.length > 0)

/** 工具那一行的摘要：查天气、查路线、排攻略… */
const toolSummary = computed(() =>
  props.turn.tools.map((tool) => tool.text.replace('正在', '').replace('…', '')).join('、'),
)

/** 还在思考（没正文、没卡片、还在跑） */
const isThinking = computed(
  () => props.turn.streaming && !props.turn.reply && !props.turn.pending && !props.turn.error,
)

function answer(text: string) {
  tripStore.answerQuestion(props.turn, text)
}
</script>

<template>
  <div :data-anchor="turn.uid" class="turn">
    <!-- 用户提问 -->
    <div class="msg msg--me">
      <div class="msg-avatar">V</div>
      <div class="msg-body">
        <!-- 这一轮带的图片 -->
        <div v-if="turn.images.length" class="msg-images">
          <AttachmentImage v-for="id in turn.images" :key="id" :image-id="id" />
        </div>
        <div class="msg-bubble">{{ turn.query }}</div>
      </div>
    </div>

    <!-- Agent 的回答 -->
    <div class="msg msg--ai">
      <div class="msg-avatar">ct</div>
      <div class="msg-body">
        <!-- 还在想：显示当前在干什么 -->
        <div v-if="isThinking" class="msg-bubble msg-bubble--typing">
          {{ turn.phase || '正在思考…' }}
          <span class="dot" /><span class="dot" /><span class="dot" />
        </div>

        <!-- 正文：有表格/列表就渲染成结构，纯文字仍按原样显示 -->
        <MarkdownBlock
          v-else-if="turn.reply"
          :text="turn.reply"
          class="msg-markdown"
        />

        <!-- 工具痕迹：它查了什么 -->
        <div v-if="hasTools" class="trace">
          <button type="button" class="trace-toggle" @click="showTools = !showTools">
            <span class="trace-caret">{{ showTools ? '▾' : '▸' }}</span>
            查了 {{ turn.tools.length }} 项：{{ toolSummary }}
          </button>

          <div v-if="showTools" class="trace-list">
            <div v-for="tool in turn.tools" :key="tool.uid" class="trace-item">
              <div class="trace-name">
                <span class="trace-state" :class="{ 'trace-state--doing': !tool.done }">
                  {{ tool.done ? '✓' : '·' }}
                </span>
                {{ tool.name }}
                <span v-if="tool.args" class="trace-args">{{ tool.args }}</span>
              </div>
              <div v-if="tool.result" class="trace-result">{{ tool.result }}</div>
            </div>
          </div>
        </div>

        <!-- 停下来等你拍板 -->
        <AskPanel v-if="turn.pending" :ask="turn.pending" @answer="answer" />
      </div>
    </div>

    <!-- 错误 -->
    <div v-if="turn.error" class="turn-error">{{ turn.error }}</div>

    <!-- 这一轮之后的间隔 -->
    <div v-if="!isLast" class="turn-divider" />
  </div>
</template>

<style scoped>
.turn {
  margin-bottom: var(--s-8);
}

/* ---------- 消息 ---------- */
.msg {
  display: flex;
  gap: var(--s-4);
  align-items: flex-start;
  margin-bottom: var(--s-5);
}

.msg--me {
  flex-direction: row-reverse;
}

.msg-avatar {
  width: 30px;
  height: 30px;
  border-radius: var(--r-pill);
  display: grid;
  place-items: center;
  font-size: var(--f-sm);
  flex-shrink: 0;
  background: var(--c-bg-hover);
  color: var(--c-text-2);
}

.msg--me .msg-avatar {
  font-weight: 600;
}

.msg-body {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: var(--s-1);
}

.msg--me .msg-body {
  align-items: flex-end;
  max-width: 72%;
}

.msg--ai .msg-body {
  flex: 1;
}

.msg-bubble {
  padding: 12px 16px;
  border-radius: var(--r-xl);
  border-top-right-radius: var(--r-sm);
  background: var(--c-bubble-me);
  font-size: var(--f-md);
  line-height: var(--lh-relaxed);
  white-space: pre-wrap;
  word-break: break-word;
}

.msg-images {
  display: flex;
  gap: var(--s-2);
  flex-wrap: wrap;
  margin-bottom: var(--s-1);
}

.msg-bubble-plain {
  font-size: var(--f-md);
  line-height: var(--lh-relaxed);
  white-space: pre-wrap;
  word-break: break-word;
  color: var(--c-text);
}

.msg-bubble--typing {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  background: transparent;
  padding: 4px 0;
  font-size: var(--f-sm);
  color: var(--c-text-3);
}

.dot {
  width: 4px;
  height: 4px;
  border-radius: 50%;
  background: var(--c-text-3);
  animation: bounce 1.2s infinite;
}

.dot:nth-child(2) {
  animation-delay: 0.15s;
}

.dot:nth-child(3) {
  animation-delay: 0.3s;
}

@keyframes bounce {
  0%,
  60%,
  100% {
    opacity: 0.35;
  }
  30% {
    opacity: 1;
  }
}

/* ---------- 工具痕迹 ---------- */
.trace {
  margin-top: var(--s-2);
}

.trace-toggle {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 4px 10px;
  border: 1px solid var(--c-line);
  border-radius: var(--r-pill);
  background: var(--c-bg-soft);
  color: var(--c-text-3);
  font-size: var(--f-xs);
  cursor: pointer;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.trace-toggle:hover {
  color: var(--c-text-2);
  border-color: var(--c-line-strong);
}

.trace-caret {
  font-size: 9px;
}

.trace-list {
  margin-top: var(--s-2);
  border-left: 2px solid var(--c-line);
  padding-left: var(--s-3);
  display: flex;
  flex-direction: column;
  gap: var(--s-2);
}

.trace-item {
  font-size: var(--f-xs);
}

.trace-name {
  color: var(--c-text-2);
  display: flex;
  align-items: baseline;
  gap: 5px;
  flex-wrap: wrap;
}

.trace-state {
  color: var(--c-brand);
}

.trace-state--doing {
  color: var(--c-text-3);
}

.trace-args {
  color: var(--c-text-3);
  font-family: var(--f-mono, monospace);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 100%;
}

.trace-result {
  margin-top: 2px;
  color: var(--c-text-3);
  line-height: var(--lh-normal);
  white-space: pre-wrap;
  word-break: break-word;
}

/* ---------- 错误 ---------- */
.turn-error {
  margin-left: 44px;
  padding: 8px 12px;
  border-radius: var(--r-md);
  background: var(--c-danger-soft);
  color: var(--c-danger);
  font-size: var(--f-sm);
}

.turn-divider {
  height: 1px;
  margin: var(--s-6) 0;
  background: var(--c-line);
}
</style>
