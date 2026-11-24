<script setup lang="ts">
/**
 * Agent 停下来等你拍板的卡片。
 *
 * 这是「人在回路」的界面部分：后端在 ask_user 工具里 interrupt 停住，
 * 前端弹出这张卡片。用户点一个选项，或者自己打字说别的，
 * 都通过 answerQuestion 打 POST /trip/resume 接着跑。
 *
 * 为什么选项是字符串而不是结构化对象：
 *   选项本身就是一句人话（"推迟到11月29日""不改，那天就在室内"），
 *   由模型自己组织。前端不需要理解它的含义，原样显示就好。
 */
import { ref } from 'vue'
import type { PendingAsk } from './events'

defineProps<{
  ask: PendingAsk
}>()

const emit = defineEmits<{
  answer: [text: string]
}>()

/** 用户自己在输入框里打的答案 */
const custom = ref('')

function pick(option: string) {
  emit('answer', option)
}

function submitCustom() {
  const text = custom.value.trim()
  if (!text) return
  custom.value = ''
  emit('answer', text)
}
</script>

<template>
  <div class="ask">
    <div class="ask-head">
      <span class="ask-icon">⏸</span>
      <span class="ask-title">需要你拍板</span>
    </div>

    <div class="ask-question">{{ ask.question }}</div>

    <div v-if="ask.options.length" class="ask-options">
      <button
        v-for="(option, index) in ask.options"
        :key="index"
        type="button"
        class="ask-option"
        @click="pick(option)"
      >
        {{ option }}
      </button>
    </div>

    <!-- 也能自己打字：选项只是常见几种，用户想说什么都行 -->
    <div class="ask-custom">
      <input
        v-model="custom"
        type="text"
        class="ask-input"
        placeholder="或者自己说…"
        @keyup.enter="submitCustom"
      />
      <button type="button" class="ask-send" :disabled="!custom.trim()" @click="submitCustom">
        回答
      </button>
    </div>
  </div>
</template>

<style scoped>
.ask {
  border: 1px solid var(--c-warn);
  border-radius: var(--r-lg);
  background: var(--c-warn-soft);
  padding: var(--s-4);
  margin-top: var(--s-3);
}

.ask-head {
  display: flex;
  align-items: center;
  gap: var(--s-2);
  margin-bottom: var(--s-2);
}

.ask-icon {
  font-size: var(--f-sm);
}

.ask-title {
  font-size: var(--f-sm);
  font-weight: 650;
  color: var(--c-warn);
}

.ask-question {
  font-size: var(--f-base);
  line-height: var(--lh-relaxed);
  color: var(--c-text);
  margin-bottom: var(--s-3);
  white-space: pre-wrap;
  word-break: break-word;
}

.ask-options {
  display: flex;
  flex-direction: column;
  gap: var(--s-2);
  margin-bottom: var(--s-3);
}

.ask-option {
  text-align: left;
  padding: 10px 14px;
  border: 1px solid var(--c-line-strong);
  border-radius: var(--r-md);
  background: var(--c-bg);
  color: var(--c-text);
  font-size: var(--f-base);
  cursor: pointer;
  transition: border-color var(--t-normal) var(--ease-soft), background var(--t-normal);
}

.ask-option:hover {
  border-color: var(--c-warn);
  background: var(--c-bg-soft);
}

.ask-custom {
  display: flex;
  gap: var(--s-2);
}

.ask-input {
  flex: 1;
  min-width: 0;
  padding: 8px 12px;
  border: 1px solid var(--c-line-strong);
  border-radius: var(--r-md);
  background: var(--c-bg);
  color: var(--c-text);
  font-size: var(--f-sm);
}

.ask-input:focus {
  outline: none;
  border-color: var(--c-warn);
}

.ask-send {
  padding: 8px 16px;
  border: none;
  border-radius: var(--r-md);
  background: var(--c-warn);
  color: #fff;
  font-size: var(--f-sm);
  font-weight: 600;
  cursor: pointer;
}

.ask-send:disabled {
  opacity: 0.4;
  cursor: default;
}
</style>
