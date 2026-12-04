<script setup lang="ts">
/**
 * 一条消息气泡。
 *
 * 样式：用户和 AI 各有一块浅灰底，左/右对齐区分谁在说话。
 * 曾尝试过「无容器纯文字流」（参考 Claude / 豆包那种排版），
 * 空状态下更干净，但对话一多，气泡的左右结构更好扫读，所以保留气泡。
 *
 * 朝向说话人的那一角收小，让气泡有方向感；
 * 流式输出时会显示一个闪烁光标。
 */
import { computed, ref } from 'vue'
import type { UiMessage } from './store'
import AttachmentImage from '@/shared/attachments/AttachmentImage.vue'
import GeneratedImage from '@/shared/attachments/GeneratedImage.vue'
import MarkdownBlock from '@/shared/components/MarkdownBlock.vue'

const props = defineProps<{
  message: UiMessage
}>()

const emit = defineEmits<{
  /** 点开大图 */
  openImage: [imageId: number]
}>()

const isUser = computed(() => props.message.role === 'user')
const isStreaming = computed(() => props.message.streaming === true)

/** 正文。生成的图不再混在文字里，而是走 message.generated */
const bodyText = computed(() => (props.message.content || '').trim())

/** 生成的图（IMAGE 事件推过来的） */
const generatedImages = computed(() => props.message.generated ?? [])

/** 用户上传的图（走 message.images） */
const uploadedImages = computed(() => props.message.images)

/** 工具调用痕迹 */
const tools = computed(() => props.message.tools ?? [])

/** 工具痕迹默认折叠：大多数人只关心结果，不关心过程 */
const showTools = ref(false)

/** 折叠状态的那行字：查了 2 项：正在画图 */
const toolsSummary = computed(() => {
  const labels = tools.value
    .map((tool) => tool.text.replace(/^正在/, '').replace(/…$/, ''))
    .filter(Boolean)
  const unique = [...new Set(labels)]
  return unique.length ? `用到了 ${unique.join('、')}` : '用到了工具'
})

const isEmptyStreaming = computed(
  () => isStreaming.value && !bodyText.value && generatedImages.value.length === 0,
)

/**
 * 段落拆分的活儿现在交给 MarkdownBlock 了。
 *
 * 以前这里按空行把正文拆成 <p>，是为了段落间距；
 * 现在 MarkdownBlock 解析块级结构时会顺带分段，
 * 两边都拆一遍反而会让「一段里带表格」的情况出错。
 */
</script>

<template>
  <div class="msg" :class="isUser ? 'msg--me' : 'msg--ai'">
    <div class="msg-avatar">{{ isUser ? 'V' : 'ct' }}</div>

    <div class="msg-body">
      <!-- 用户上传的图片附件：真的把图取出来显示，而不是只显示 id -->
      <div v-if="uploadedImages.length" class="msg-images">
        <AttachmentImage
          v-for="id in uploadedImages"
          :key="id"
          :image-id="id"
          clickable
          @open="emit('openImage', id)"
        />
      </div>

      <!-- 正在等第一个字：显示在做什么（正在画图… / 正在思考…） -->
      <div v-if="isEmptyStreaming" class="msg-bubble msg-bubble--typing">
        <span class="typing-text">{{ props.message.phase || '正在思考…' }}</span>
        <span class="dot" />
        <span class="dot" />
        <span class="dot" />
      </div>

      <!-- 正文：有表格/列表就渲染成结构，纯文字仍按段落显示 -->
      <div v-else class="msg-bubble">
        <MarkdownBlock :text="bodyText" :streaming="isStreaming" />
        <span v-if="isStreaming" class="cursor" aria-hidden="true" />
      </div>

      <!-- 工具调用痕迹：折叠起来，只有想看的用户才展开 -->
      <div v-if="tools.length" class="msg-tools">
        <button type="button" class="tools-toggle" @click="showTools = !showTools">
          {{ showTools ? '▾' : '▸' }} {{ toolsSummary }}
        </button>
        <div v-if="showTools" class="tools-list">
          <div v-for="tool in tools" :key="tool.uid" class="tool-row">
            <span class="tool-state">{{ tool.done ? '✓' : '·' }}</span>
            <span class="tool-name">{{ tool.name }}</span>
            <span class="tool-args">{{ tool.args }}</span>
            <div v-if="tool.result" class="tool-result">{{ tool.result }}</div>
          </div>
        </div>
      </div>

      <!-- AI 生成的图：IMAGE 事件推过来的，这里渲成图并给下载 -->
      <div v-if="generatedImages.length" class="msg-generated">
        <GeneratedImage
          v-for="id in generatedImages"
          :key="id"
          :image-id="id"
        />
      </div>

      <!-- 出错 -->
      <div v-if="message.error" class="msg-error">{{ message.error }}</div>
    </div>
  </div>
</template>

<style scoped>
.msg {
  display: flex;
  /* 头像和文字之间留够距离：AI 去了气泡底，这个 gap 就成了唯一的分隔 */
  gap: var(--s-4);
  align-items: flex-start;
  /* 消息之间留空大一些：留白是「不廉价」最直接的来源 */
  margin-bottom: var(--s-7);
  animation: msg-in var(--t-slow) var(--ease-out) both;
}

@keyframes msg-in {
  from {
    opacity: 0;
    transform: translateY(6px);
  }
  to {
    opacity: 1;
    transform: none;
  }
}

.msg--me {
  flex-direction: row-reverse;
}

/* ---------- 头像 ---------- */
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

/* ---------- 气泡 ---------- */
.msg-body {
  display: flex;
  flex-direction: column;
  gap: var(--s-1);
  min-width: 0;
}

/*
 * AI 回复占满整列宽度。
 *
 * 之前 AI 和用户都用 82%，结果是：内容列明明有富余，
 * 气泡却只占八成，右侧又空出一截，看起来「窄列里套着更窄的气泡」。
 * 让 AI 占满，用户收窄，一宽一窄的对比反而让对话结构更清楚。
 */
.msg--ai .msg-body {
  flex: 1;
  max-width: 100%;
}

/* 用户消息：自己说的话通常短，给个上限就够，右对齐 */
.msg--me .msg-body {
  align-items: flex-end;
  max-width: 72%;
}

.msg-bubble {
  padding: 12px 16px;
  border-radius: var(--r-xl);
  font-size: var(--f-md);
  line-height: var(--lh-relaxed);
  color: var(--c-text);
  word-break: break-word;
  transition: background var(--t-fast) var(--ease-soft);
}

/*
 * AI 回复：没有底色，像正文一样直接排在页面上。
 *
 * 为什么去掉气泡底：
 *   一屏里好几块浅灰，看着像蒙了一层，读长文本也显得闷。
 *   去掉之后 AI 的话就是「页面上的文字」，干净、也不抢视线。
 *   左右位置和头像足以说明这是谁说的，不需要靠底色框起来。
 *
 * 内边距：
 *   上下保留（和用户气泡行高一致，换行时不会突然变紧），
 *   左右去掉——否则文字会比容器缩进一截，看着没对齐。
 *   和头像之间靠 .msg 的 gap 留出距离。
 */
.msg--ai .msg-bubble {
  background: transparent;
  padding-left: 0;
  padding-right: 0;
}

/*
 * 用户消息：保留一层极浅的底，用来区分「你说过的话」和 AI 的回复。
 * 右上角收小，指向自己的头像。
 *
 * 为什么用户有底、AI 没有：
 *   用户说的话短、数量少，给个底一眼能认出来；
 *   AI 的话才是阅读的重点，不框起来更干净。
 */
.msg--me .msg-bubble {
  background: var(--c-bubble-me);
  border-top-right-radius: var(--r-sm);
}

/* 流式光标 */
.cursor {
  display: inline-block;
  width: 2px;
  height: 1em;
  margin-left: 2px;
  vertical-align: -2px;
  background: var(--c-text-2);
  animation: blink 1s step-end infinite;
}

@keyframes blink {
  50% {
    opacity: 0;
  }
}

/* ---------- 等待中：一句在做什么 + 三个点 ---------- */
.msg-bubble--typing {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 14px 0;
}

.typing-text {
  font-size: var(--f-sm);
  color: var(--c-text-3);
  margin-right: 4px;
}

.dot {
  width: 6px;
  height: 6px;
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
    transform: translateY(0);
  }
  30% {
    opacity: 1;
    transform: translateY(-3px);
  }
}

/* ---------- 工具调用痕迹 ----------
   默认折叠：它解释「结果是怎么来的」，是过程而不是内容。
   放在正文和图片之间，展开后才占地方。 */
.msg-tools {
  margin-top: 2px;
}

.tools-toggle {
  font-size: var(--f-sm);
  color: var(--c-text-3);
  padding: 2px 0;
  text-align: left;
  transition: color var(--t-fast) var(--ease);
}

.tools-toggle:hover {
  color: var(--c-text-2);
}

.tools-list {
  margin-top: var(--s-2);
  padding: var(--s-2) var(--s-3);
  border-left: 2px solid var(--c-line);
  display: flex;
  flex-direction: column;
  gap: var(--s-2);
}

.tool-row {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 6px;
  font-size: var(--f-xs);
  color: var(--c-text-3);
  line-height: 1.5;
}

.tool-state {
  color: var(--c-text-3);
  flex-shrink: 0;
}

.tool-name {
  font-weight: 600;
  color: var(--c-text-2);
  flex-shrink: 0;
}

.tool-args {
  font-family: var(--f-mono, monospace);
  word-break: break-all;
  opacity: 0.85;
}

.tool-result {
  flex-basis: 100%;
  white-space: pre-wrap;
  word-break: break-word;
  opacity: 0.8;
}

/* ---------- 图片 ---------- */
.msg-images {
  display: flex;
  gap: var(--s-2);
  flex-wrap: wrap;
  margin-bottom: 2px;
}

/* AI 生成的图：跟在正文下面，不并排 */
.msg-generated {
  display: flex;
  flex-direction: column;
  gap: var(--s-3);
}

/* ---------- 错误 ---------- */
.msg-error {
  font-size: var(--f-sm);
  color: var(--c-danger);
  background: var(--c-danger-soft);
  border-radius: var(--r-sm);
  padding: 5px 10px;
}
</style>

