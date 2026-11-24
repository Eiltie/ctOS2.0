/**
 * 智能出行的状态。
 *
 * 结构：
 *   左边一列出行记录（GET /trip/list，和对话的会话列表是两套数据）
 *   右边一列对话，由若干个 TripTurn 组成
 *
 * 每一轮没有固定形态——Agent 自己决定查什么、说什么。
 * 具体的翻译逻辑在 events.ts，这里只负责「发请求 → 收事件 → 更新列表」。
 */
import { computed, reactive } from 'vue'
import type { TripEvent, TripSummary } from '@/shared/types/api'
import type { StreamHandlers } from '@/shared/api/stream'
import { createImageQueue } from '@/shared/lib/imageQueue'
import { askTrip, deleteTrip as apiDeleteTrip, deleteTrips as apiDeleteTrips, getTrip, listTrips, resumeTrip } from './api'
import { createEventApplier, createTurn, turnFromHistory, type TripTurn } from './events'

interface State {
  /** 左侧的记录列表 */
  trips: TripSummary[]
  tripsLoading: boolean
  tripsError: string

  /** 右侧当前的对话 */
  currentTripId: number | null
  turns: TripTurn[]

  /** 正在跑（禁用输入） */
  running: boolean
  /** 加载历史轮次中 */
  turnsLoading: boolean
  /** 全局错误 */
  error: string
}

const state = reactive<State>({
  trips: [],
  tripsLoading: false,
  tripsError: '',

  currentTripId: null,
  turns: [],

  running: false,
  turnsLoading: false,
  error: '',
})

/**
 * 待发图片。
 *
 * 出行的识图能力和对话一样：
 *   先 POST /chat/attachment 传图拿 id，
 *   发 /trip/chat 时把 id 放进 image_ids，Agent 就能看到图并据此判断
 *   （比如用户发一张景点的照片问「这地方怎么去」）。
 */
const images = createImageQueue()

/** 当前这条流的中止函数 */
let abort: (() => void) | null = null

// ---------------------------------------------------------------- 记录列表

/**
 * 加载出行记录。
 *
 * silent：静默刷新（跑完一轮后让新记录出现在左边，但不能闪「加载中」）。
 * 这个坑在对话模块踩过一次，这里一次做好。
 */
async function loadTrips(options: { silent?: boolean } = {}) {
  if (!options.silent) {
    state.tripsLoading = true
    state.tripsError = ''
  }

  try {
    state.trips = await listTrips()
  } catch (error) {
    if (!options.silent) {
      state.tripsError = error instanceof Error ? error.message : '出行记录加载失败'
    }
  } finally {
    if (!options.silent) state.tripsLoading = false
  }
}

/** 打开一条历史记录：把每一轮还原成界面状态 */
async function openTrip(tripId: number) {
  stop()

  state.currentTripId = tripId
  state.turns = []
  state.error = ''
  state.turnsLoading = true

  try {
    const detail = await getTrip(tripId)
    state.turns = (detail.turns ?? []).map((t) =>
      reactive(
        turnFromHistory({
          query: t.user_query,
          aiOutput: t.ai_output,
        }),
      ),
    )
  } catch (error) {
    state.error = error instanceof Error ? error.message : '记录加载失败'
  } finally {
    state.turnsLoading = false
  }
}

/** 新建：清空右侧，等用户说第一句 */
function newTrip() {
  stop()
  state.currentTripId = null
  state.turns = []
  state.error = ''
  images.clear()
}

async function removeTrip(tripId: number) {
  await apiDeleteTrip(tripId)
  state.trips = state.trips.filter((t) => t.id !== tripId)
  if (state.currentTripId === tripId) newTrip()
}

async function removeTrips(ids: number[]) {
  await apiDeleteTrips(ids)
  const removed = new Set(ids)
  state.trips = state.trips.filter((t) => !removed.has(t.id))
  if (state.currentTripId !== null && removed.has(state.currentTripId)) newTrip()
}

// ---------------------------------------------------------------- 跑一轮

/**
 * 通用的「跑一次流」。
 *
 * 两个接口（chat / resume）的事件格式一致，
 * 只有请求体和「要不要新建一轮」不同，所以共用这一个函数。
 */
function runStream(start: (handlers: StreamHandlers) => () => void, turn: TripTurn) {
  state.running = true
  state.error = ''

  const applier = createEventApplier(turn)

  abort = start({
    onEvent: (event) => {
      applier.apply(event as TripEvent)

      // 后端落库后会带回 chat_id。必须同步到 currentTripId，
      // 否则下一轮会当成「新会话」，同一个会话里每句话都变成独立记录。
      if (turn.savedChatId !== null && turn.savedChatId !== state.currentTripId) {
        state.currentTripId = turn.savedChatId
      }
    },

    onDone: () => {
      applier.finish()

      if (turn.savedChatId !== null) {
        state.currentTripId = turn.savedChatId
      }

      state.running = false
      abort = null
      // 让新记录出现在左边（静默，不闪加载中）
      void loadTrips({ silent: true })
    },

    onError: (error) => {
      turn.error = error.message
      applier.finish()
      state.running = false
      abort = null
    },
  })
}

/**
 * 拼给后端的历史。
 *
 * 关键：要把**模型说过的话**也带上。
 * 只带用户的话，模型就看不出上一轮自己推荐过什么——
 * 用户说「回头我准备一下」时，它接不上那趟行程。
 *
 * 格式用 (角色, 文字) 二元组，后端 build_messages 认这个。
 */
function buildHistory(excludeLast: boolean): (string | [string, string])[] {
  const turns = excludeLast ? state.turns.slice(0, -1) : state.turns
  const history: [string, string][] = []

  for (const turn of turns) {
    if (turn.query) history.push(['user', turn.query])
    // 只有真正说完、拿到 thread_id 的那一轮才算"AI 说过"
    if (turn.reply && !turn.pending) history.push(['ai', turn.reply])
  }

  return history
}

/** 发一句话给智能出行 */
function ask(query: string) {
  const content = query.trim()
  const imageIds = [...images.ids.value]

  if (state.running) return
  // 有图可以只发图；没图必须有文字
  if (!content && imageIds.length === 0) return

  // 只发图时给个占位文字：后端 query 是必填的
  const finalQuery = content || '（发了一张图片）'

  const turn = reactive(createTurn(finalQuery, imageIds))
  state.turns.push(turn)

  images.clear()

  const history = buildHistory(true)

  runStream(
    (handlers) =>
      askTrip(
        {
          query: finalQuery,
          history,
          chatId: state.currentTripId,
          imageIds,
        },
        handlers,
      ),
    turn,
  )
}

/**
 * 用户回答了 Agent 的问题，接着跑。
 *
 * answer 可以是点的那一项，也可以是用户自己打的字。
 */
function answerQuestion(turn: TripTurn, answer: string) {
  if (!turn.pending) return

  const threadId = turn.pending.threadId || turn.threadId
  if (!threadId) return

  // 卡片收起来，把用户的选择记到这一轮里（历史回放时能看到问了什么）
  const question = turn.pending.question
  turn.pending = null
  turn.reply = `${turn.reply}\n\n（问：${question} → 答：${answer}）`.trim()

  runStream(
    (handlers) =>
      resumeTrip(
        { threadId, answer, chatId: state.currentTripId },
        handlers,
      ),
    turn,
  )
}

/** 停止：把当前这一轮的流掐掉 */
function stop() {
  abort?.()
  abort = null
  state.running = false

  const last = state.turns.at(-1)

  // 就算中断了，只要后端已经落过库，也要记住 chat_id，
  // 否则用户接着说话又会变成新记录。
  if (last?.savedChatId != null) {
    state.currentTripId = last.savedChatId
  }

  if (last?.streaming) {
    last.streaming = false
    last.phase = ''
    for (const tool of last.tools) {
      tool.done = true
    }
  }
}

// ---------------------------------------------------------------- 对外

const hasTurns = computed(() => state.turns.length > 0)

/** 当前有没有在等用户拍板（有的话输入框要提示） */
const waitingForUser = computed(() => state.turns.some((t) => t.pending !== null))

export const tripStore = {
  state,
  hasTurns,
  waitingForUser,

  /** 待发图片队列（和对话共用同一套实现） */
  imageQueue: images,

  loadTrips,
  openTrip,
  newTrip,
  removeTrip,
  removeTrips,

  ask,
  answerQuestion,
  stop,
}
