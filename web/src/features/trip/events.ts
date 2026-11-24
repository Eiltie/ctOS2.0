/**
 * 出行事件处理器 —— 把 Agent 的 SSE 事件翻译成界面状态。
 *
 * ============================================================================
 * 和旧版最大的区别
 * ============================================================================
 * 旧版是按「固定流程」设计的：一场对话里每一轮可能是 CHAT / ROUTE / TRAVEL
 * 三种形态之一，各带四段卡片（需求确认/对比/推荐/提醒，或天气/景点/行程/建议）。
 *
 * 现在是 Agent 循环，没有固定形态：
 *   - 每一轮就是一段自然语言的回答
 *   - 它可能调了几次工具，那些调用折叠在回答下面，可以展开看
 *   - 它可能在半路停下来问你一个问题（ASK）
 *
 * 所以界面上一轮只有三样东西：
 *   1. 回答正文（流式）
 *   2. 工具调用痕迹（折叠，可选展开）
 *   3. 如果需要，一张「等你拍板」的卡片
 *
 * ============================================================================
 * 为什么还留历史回放
 * ============================================================================
 * 历史记录里存的是 {title, chat_reply, ...}，老数据是四段式的。
 * 这里把它统一还原成「一段正文」，新老数据都能显示。
 */

import type { TripAiOutput, TripEvent } from '@/shared/types/api'

/** 一条工具调用 */
export interface ToolTrace {
  /** 递增 id，给列表做 key */
  uid: number
  /** 工具名 */
  name: string
  /** 参数摘要 */
  args: string
  /** 给用户看的进度话：正在查天气… */
  text: string
  /** 结果摘要；还在跑就是空 */
  result: string
  /** 跑完了 */
  done: boolean
}

/** 等用户拍板 */
export interface PendingAsk {
  threadId: string
  question: string
  options: string[]
}

/** 界面上的一轮 */
export interface TripTurn {
  /** 前端 id */
  uid: number
  /** 用户的提问 */
  query: string
  /** 这一轮带的图片（id） */
  images: number[]
  /** 回答正文 */
  reply: string
  /** 工具调用痕迹 */
  tools: ToolTrace[]
  /** 当前在做什么（SAY 的 text / 工具进度话） */
  phase: string
  /** 停下来等人拍板 */
  pending: PendingAsk | null
  /** 这一轮的 thread_id（DONE 事件里带回来） */
  threadId: string
  /** 正在流式接收 */
  streaming: boolean
  /** 已落库的会话 id */
  savedChatId: number | null
  /** 错误 */
  error: string
}

let uidSeed = 0
const nextUid = () => ++uidSeed

/** 新建一轮 */
export function createTurn(query: string, imageIds: number[] = []): TripTurn {
  return {
    uid: nextUid(),
    query,
    images: [...imageIds],
    reply: '',
    tools: [],
    phase: '收到，正在理解你的需求…',
    pending: null,
    threadId: '',
    streaming: true,
    savedChatId: null,
    error: '',
  }
}

/**
 * 把一轮从「历史记录」还原成界面状态。
 *
 * 新数据只有一个 chat_reply（就是回答正文）。
 * 老数据是四段式的，把有内容的段按顺序拼起来显示，
 * 这样以前的记录打开也不会是一片空白。
 */
export function turnFromHistory(input: {
  query: string
  aiOutput: TripAiOutput
}): TripTurn {
  const { query, aiOutput } = input

  const turn = createTurn(query)
  turn.streaming = false
  turn.phase = ''

  const record = aiOutput as unknown as Record<string, string>

  // 新数据：chat_reply
  if (record.chat_reply) {
    turn.reply = record.chat_reply
    return turn
  }

  // 老数据：四段拼起来
  const legacyKeys = [
    'weather',
    'spots',
    'route_need',
    'itinerary',
    'route_compare',
    'advice',
    'route_decision',
    'route_tips',
  ]

  const parts = legacyKeys
    .map((key) => (record[key] || '').trim())
    .filter(Boolean)

  turn.reply = parts.join('\n\n')
  return turn
}

/**
 * 事件处理器的核心。
 *
 * 用法：
 *   const applier = createEventApplier(turn)
 *   applier.apply(event)     每次收到事件调一次
 *   applier.finish()         流结束时调一次
 *
 * 每次开始一段流（新的一轮、或者恢复）就新建一个。
 */
export function createEventApplier(turn: TripTurn) {
  function apply(event: TripEvent) {
    switch (event.kind) {
      // ---------------- 进度说明 ----------------
      case 'SAY':
        // 心跳（后端每 8 秒发一次「仍在处理中」）也走这里。
        // 有等待卡片时不要覆盖它，否则用户会以为卡片没了。
        if (!turn.pending) turn.phase = event.text
        break

      // ---------------- 工具调用 ----------------
      case 'TOOL':
        turn.tools.push({
          uid: nextUid(),
          name: event.name,
          args: event.args,
          text: event.text,
          result: '',
          done: false,
        })
        // 卡片还开着的时候不抢它的位置
        if (!turn.pending) turn.phase = event.text
        break

      case 'TOOL_OK': {
        // 找到最近一条同名、还没跑完的调用，把结果填上
        for (let i = turn.tools.length - 1; i >= 0; i -= 1) {
          const tool = turn.tools[i]
          if (!tool || tool.name !== event.name || tool.done) continue
          tool.result = event.result
          tool.done = true
          break
        }
        break
      }

      // ---------------- 正文 ----------------
      case 'TOKEN':
        turn.reply += event.text
        break

      case 'DONE':
        turn.reply = event.text
        turn.threadId = event.thread_id || ''
        turn.phase = ''
        if (typeof event.chat_id === 'number' && event.chat_id !== null) {
          turn.savedChatId = event.chat_id
        }
        break

      // ---------------- 停下来等人 ----------------
      case 'ASK':
        turn.pending = {
          threadId: event.thread_id,
          question: event.question,
          options: event.options ?? [],
        }
        turn.threadId = event.thread_id
        turn.phase = ''
        break

      case 'ERROR':
        turn.error = event.message
        break
    }
  }

  /** 流结束时收尾 */
  function finish() {
    turn.streaming = false
    turn.phase = ''

    // 还没跑完的工具标记一下，别让它们一直转
    for (const tool of turn.tools) {
      tool.done = true
    }

    // 没有内容、没有等待卡片、也没有错误 → 给个提示，避免空白
    if (!turn.reply && !turn.pending && !turn.error) {
      turn.error = '这次没有收到内容，换个说法再试'
    }
  }

  return { apply, finish }
}
