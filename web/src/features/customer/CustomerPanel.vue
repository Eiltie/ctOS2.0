<script setup lang="ts">
/**
 * 智能客服浮层。
 *
 * 从右侧滑出来的一列，叠在当前页面上：
 *   · 不占路由 —— 开合不切页面，正在看的对话/出行不会被打断
 *   · 挂在壳层 —— 在任何页面都能随时打开（右下角悬浮按钮 / 顶栏右侧按钮）
 *   · 对话在内存里 —— 关了再开还是接着问（后端本来就不存会话，刷新才没）
 *
 * 和原来整页版（这个文件以前叫 CustomerView）的区别：
 *   · 没有大标题和居中的空状态 —— 390px 宽的面板放不下那套排场，
 *     引导问题直接排成一行一个
 *   · 没有轮次导航条 —— 窄面板里没地方，而且对话一般就那么几轮
 *   · 顶栏多了一个「清空」图标，因为标题区收窄后放不下文字按钮
 *
 * 数据层一点没动：还是 features/customer/store.ts 那一条消息流。
 *
 * 层级为什么从顶栏下面开始：
 *   盖住顶栏的话，用户就找不到「对话 / 出行」的切换按钮了，
 *   会被迫先关客服再切页面。
 */
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import ChatComposer from '@/shared/components/ChatComposer.vue'
import { customerPanel } from '@/shared/lib/customerPanel'
import { customerStore } from './store'
import type { CustomerMessage } from './store'

const { state } = customerStore
const { open } = customerPanel

const draft = ref('')
const feed = ref<HTMLElement | null>(null)
const composer = ref<InstanceType<typeof ChatComposer> | null>(null)

/**
 * 引导问题：点一下直接问。
 *
 * 挑的标准是「知识库（docs/corpus）里真有答案」——
 * 这里问的都是贴给用户的成品问题（要不要钱、怎么注册、记录在哪），
 * 不能出现「怎么部署到服务器」这种只有开发者才关心的，
 * 那是问到了也会被拒答的。
 */
const SUGGESTIONS = [
  '用这个网站要花钱吗？',
  '不注册也能用吗？',
  '聊天记录存在哪？',
  '画图要等多久？',
  '出行查一条路线要多久？',
  '角色扮演怎么自己写一个？',
]

const hasMessages = computed(() => state.messages.length > 0)

/** 把平铺的消息切成「轮」：一轮 = 一条 user + 紧随其后的所有 assistant */
interface CustomerTurn {
  uid: number
  messages: CustomerMessage[]
}

const customerTurns = computed<CustomerTurn[]>(() => {
  const turns: CustomerTurn[] = []

  for (const message of state.messages) {
    if (message.role === 'user' || turns.length === 0) {
      turns.push({ uid: message.uid, messages: [message] })
    } else {
      turns.at(-1)!.messages.push(message)
    }
  }

  return turns
})

function scrollToBottom(smooth = true) {
  void nextTick(() => {
    const el = feed.value
    if (!el) return
    el.scrollTo({ top: el.scrollHeight, behavior: smooth ? 'smooth' : 'auto' })
  })
}

/**
 * 一打开就滚到底、把光标放进输入框。
 * 关掉再打开是「接着问」，不是从头看一遍历史。
 */
watch(open, (value) => {
  if (!value) return
  scrollToBottom(false)
  void nextTick(() => composer.value?.focus())
})

watch(
  () => state.messages.length,
  () => {
    if (open.value) scrollToBottom()
  },
)

watch(
  () => state.messages.at(-1)?.content,
  () => {
    if (open.value && state.asking) scrollToBottom(false)
  },
)

function send(text?: string) {
  const content = text ?? draft.value
  if (!content.trim() || state.asking) return

  draft.value = ''
  customerStore.ask(content)
}

function pickSuggestion(text: string) {
  send(text)
  composer.value?.focus()
}

/**
 * Esc 关闭。
 *
 * 挂在 window 上而不是面板上：面板里的焦点可能在输入框（输入法选字时
 * 部分浏览器不冒泡 keydown），挂在 window 上最稳。
 * 只在浮层开着时才关，不影响其它弹窗的 Esc 行为。
 */
function onKeydown(event: KeyboardEvent) {
  if (event.key === 'Escape' && open.value) customerPanel.close()
}

onMounted(() => window.addEventListener('keydown', onKeydown))
onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown))
</script>

<template>
  <!-- 遮罩：点空白处关闭。它是面板的兄弟节点，排在前面，面板才盖得住 -->
  <Transition name="cp-mask">
    <div v-if="open" class="cp-mask" @click.self="customerPanel.close()" />
  </Transition>

  <Transition name="cp-panel">
    <aside v-if="open" class="cp-panel" role="dialog" aria-label="智能客服">
      <!-- 顶部：标题 + 清空 + 关闭 -->
      <header class="cp-head">
        <div class="cp-title-wrap">
          <div class="cp-title">智能客服</div>
        </div>

        <button
          v-if="hasMessages"
          type="button"
          class="cp-icon-btn"
          title="清空对话"
          aria-label="清空对话"
          @click="customerStore.clear()"
        >
          <svg
            width="16"
            height="16"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="1.9"
            stroke-linecap="round"
            stroke-linejoin="round"
            aria-hidden="true"
          >
            <path d="M4 7h16" />
            <path d="M10 11v6M14 11v6" />
            <path d="M6 7l1 13a1 1 0 0 0 1 1h8a1 1 0 0 0 1-1l1-13" />
            <path d="M9 7V4h6v3" />
          </svg>
        </button>

        <button
          type="button"
          class="cp-icon-btn"
          title="关闭"
          aria-label="关闭客服"
          @click="customerPanel.close()"
        >
          <svg
            width="17"
            height="17"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="2"
            stroke-linecap="round"
            aria-hidden="true"
          >
            <path d="M6 6l12 12M18 6L6 18" />
          </svg>
        </button>
      </header>

      <!-- 消息区 -->
      <div ref="feed" class="cp-feed">
        <!-- 空状态：一句话 + 引导问题，不做居中大标题 -->
        <div v-if="!hasMessages" class="cp-empty">
          <p class="cp-hello">有什么可以帮你的？</p>

          <div class="cp-suggestions">
            <button
              v-for="item in SUGGESTIONS"
              :key="item"
              type="button"
              class="cp-suggestion"
              @click="pickSuggestion(item)"
            >
              <span class="cp-suggestion-text">{{ item }}</span>
              <svg
                width="14"
                height="14"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="1.8"
                stroke-linecap="round"
                stroke-linejoin="round"
                aria-hidden="true"
              >
                <path d="M9 6l6 6-6 6" />
              </svg>
            </button>
          </div>
        </div>

        <!-- 消息：按轮分组 -->
        <div v-else class="cp-inner">
          <div v-for="turn in customerTurns" :key="turn.uid" class="cp-turn">
            <div
              v-for="message in turn.messages"
              :key="message.uid"
              class="cp-msg"
              :class="message.role === 'user' ? 'cp-msg--me' : 'cp-msg--ai'"
            >
              <div class="cp-avatar">{{ message.role === 'user' ? 'V' : '客' }}</div>

              <div class="cp-body">
                <!-- 还没收到第一个字 -->
                <div v-if="message.streaming && !message.content" class="cp-typing">
                  <span class="cp-phase">{{ state.phase || '正在思考…' }}</span>
                  <span class="cp-dot" />
                  <span class="cp-dot" />
                  <span class="cp-dot" />
                </div>

                <div v-else class="cp-content">
                  {{ message.content
                  }}<span v-if="message.streaming" class="cp-cursor" aria-hidden="true" />
                </div>

                <div v-if="message.error" class="cp-error">{{ message.error }}</div>
              </div>
            </div>
          </div>
        </div>
      </div>

      <!-- 输入区 -->
      <div class="cp-composer">
        <ChatComposer
          ref="composer"
          v-model="draft"
          placeholder="有什么想问的？"
          :disabled="state.asking"
          @send="send()"
          @stop="customerStore.stop()"
        />
      </div>
    </aside>
  </Transition>
</template>

<style scoped>
/* ---------- 遮罩 ---------- */
.cp-mask {
  position: fixed;
  inset: var(--h-topbar) 0 0 0;
  background: rgba(16, 24, 40, 0.06);
  z-index: calc(var(--z-modal) - 1);
}

/* ---------- 面板本体 ---------- */
.cp-panel {
  position: fixed;
  top: var(--h-topbar);
  right: 0;
  bottom: 0;
  width: 390px;
  max-width: 100vw;
  display: flex;
  flex-direction: column;
  background: var(--c-bg);
  border-left: 1px solid var(--c-line);
  box-shadow: var(--sh-pop);
  z-index: var(--z-modal);
}

/* 滑入滑出 */
.cp-panel-enter-active,
.cp-panel-leave-active {
  transition:
    transform var(--t-normal) var(--ease-soft),
    opacity var(--t-normal) var(--ease-soft);
}

.cp-panel-enter-from,
.cp-panel-leave-to {
  transform: translateX(28px);
  opacity: 0;
}

.cp-mask-enter-active,
.cp-mask-leave-active {
  transition: opacity var(--t-normal) var(--ease-soft);
}

.cp-mask-enter-from,
.cp-mask-leave-to {
  opacity: 0;
}

/* ---------- 顶部 ---------- */
.cp-head {
  height: var(--h-head);
  flex-shrink: 0;
  display: flex;
  align-items: center;
  gap: var(--s-1);
  padding: 0 var(--s-3) 0 var(--s-5);
  border-bottom: 1px solid var(--c-line);
}

.cp-title-wrap {
  flex: 1;
  min-width: 0;
}

.cp-title {
  font-size: var(--f-md);
  font-weight: 650;
}

.cp-icon-btn {
  display: grid;
  place-items: center;
  width: 30px;
  height: 30px;
  border-radius: var(--r-md);
  color: var(--c-text-2);
  transition: background var(--t-fast) var(--ease-soft);
}

.cp-icon-btn:hover {
  background: var(--c-bg-hover);
  color: var(--c-text);
}

/* ---------- 消息区 ---------- */
.cp-feed {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: var(--s-5) 0 var(--s-3);
}

.cp-inner {
  padding: 0 var(--s-5);
}

/* ---------- 空状态 ---------- */
.cp-empty {
  padding: var(--s-3) var(--s-5) 0;
}

.cp-hello {
  font-size: var(--f-lg);
  font-weight: 650;
  color: var(--c-text);
}

.cp-suggestions {
  display: flex;
  flex-direction: column;
  gap: var(--s-2);
  margin-top: var(--s-5);
}

.cp-suggestion {
  display: flex;
  align-items: center;
  gap: var(--s-2);
  width: 100%;
  padding: 9px 12px;
  border: 1px solid var(--c-line);
  border-radius: var(--r-md);
  background: var(--c-bg);
  color: var(--c-text-2);
  font-size: var(--f-base);
  text-align: left;
  transition:
    border-color var(--t-fast) var(--ease-soft),
    background var(--t-fast) var(--ease-soft),
    color var(--t-fast) var(--ease-soft);
}

.cp-suggestion:hover {
  border-color: var(--c-line-strong);
  background: var(--c-bg-soft);
  color: var(--c-text);
}

.cp-suggestion-text {
  flex: 1;
  min-width: 0;
}

.cp-suggestion svg {
  flex-shrink: 0;
  opacity: 0.5;
}

/* ---------- 消息 ---------- */
.cp-turn {
  display: block;
}

.cp-msg {
  display: flex;
  gap: var(--s-3);
  align-items: flex-start;
  margin-bottom: var(--s-6);
  animation: cp-msg-in var(--t-slow) var(--ease-out) both;
}

@keyframes cp-msg-in {
  from {
    opacity: 0;
    transform: translateY(6px);
  }
  to {
    opacity: 1;
    transform: none;
  }
}

.cp-msg--me {
  flex-direction: row-reverse;
}

.cp-avatar {
  width: 28px;
  height: 28px;
  border-radius: var(--r-pill);
  display: grid;
  place-items: center;
  font-size: var(--f-sm);
  flex-shrink: 0;
  background: var(--c-bg-hover);
  color: var(--c-text-2);
}

.cp-msg--me .cp-avatar {
  font-weight: 600;
}

.cp-body {
  display: flex;
  flex-direction: column;
  gap: var(--s-1);
  min-width: 0;
}

.cp-msg--ai .cp-body {
  flex: 1;
}

.cp-msg--me .cp-body {
  align-items: flex-end;
  max-width: 82%;
}

.cp-content {
  font-size: var(--f-base);
  line-height: var(--lh-relaxed);
  color: var(--c-text);
  white-space: pre-wrap;
  word-break: break-word;
}

/* 用户有浅底 */
.cp-msg--me .cp-content {
  background: var(--c-bubble-me);
  padding: 10px 14px;
  border-radius: var(--r-lg);
  border-top-right-radius: var(--r-sm);
}

/* 光标 */
.cp-cursor {
  display: inline-block;
  width: 2px;
  height: 1em;
  margin-left: 2px;
  vertical-align: -2px;
  background: var(--c-text-2);
  animation: cp-blink 1s step-end infinite;
}

@keyframes cp-blink {
  50% {
    opacity: 0;
  }
}

/* 「正在检索」 */
.cp-typing {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 4px 0;
}

.cp-phase {
  font-size: var(--f-sm);
  color: var(--c-text-3);
  margin-right: 2px;
}

.cp-dot {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--c-text-3);
  animation: cp-bounce 1.2s infinite;
}

.cp-dot:nth-child(3) {
  animation-delay: 0.15s;
}

.cp-dot:nth-child(4) {
  animation-delay: 0.3s;
}

@keyframes cp-bounce {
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

.cp-error {
  font-size: var(--f-sm);
  color: var(--c-danger);
  background: var(--c-danger-soft);
  border-radius: var(--r-sm);
  padding: 5px 10px;
}

/* ---------- 输入区 ---------- */
.cp-composer {
  flex-shrink: 0;
  border-top: 1px solid var(--c-line);
  padding-top: var(--s-2);
}

/* ChatComposer 默认左右各留 24px，在 390px 的面板里太宽，收窄一点 */
.cp-composer :deep(.composer) {
  padding: 4px var(--s-3) var(--s-4);
}

/* ---------- 手机上铺满 ---------- */
@media (max-width: 768px) {
  .cp-mask {
    inset: 0;
    background: rgba(16, 24, 40, 0.18);
  }

  /* 手机上没有地方再并排一列，直接整屏盖住，只让出顶栏 */
  .cp-panel {
    top: var(--m-head);
    width: 100%;
  }
}
</style>
