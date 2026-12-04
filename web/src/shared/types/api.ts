/**
 * 后端接口的类型定义 —— 全项目唯一的一份「数据长什么样」。
 *
 * 为什么单独一个文件：
 *   后端返回的字段名是字符串，前端写错一个字母，TypeScript 不会报，
 *   要等用户在浏览器里点开那一页才炸。把字段定义成类型之后：
 *     - 字段名写错 → 编译期就报错
 *     - 后端加了新字段 → 这里补一行，用到的页面立刻有提示
 *     - 后端删了字段 → 这里删掉，所有用它的地方一起报错
 *
 * 和 api/contract.py 的关系：
 *   那份 Python 文件是「声明」，这里是「消费方」。
 *   `npm run check:api` 会去比对两者是否一致；CI 里也会跑。
 *
 * 命名约定：
 *   尽量保持和后端字段**一模一样**（snake_case），不做驼峰转换。
 *   多一层转换就多一处理解偏差，出问题时还要两边对照着看。
 */

// ---------------------------------------------------------------- 认证

export interface User {
  id: number
  email: string
  display_name: string
}

export interface AuthResponse {
  token: string
  user: User
}

/** POST /auth/trial 比普通登录多一个标记，前端靠它显示「访客」字样 */
export interface TrialResponse extends AuthResponse {
  is_trial: boolean
}

// ---------------------------------------------------------------- 闲聊会话

/** GET /sessions 的一条。role_id 有值说明这是角色扮演会话 */
export interface ChatSession {
  id: number
  title: string
  created_at: string
  updated_at: string
  role_id: string | null
}

/**
 * GET /sessions/{id}/messages 的一条。
 * images 里只有图片 id，像素内容要走 GET /chat/attachment/{id}（需要带 token）。
 */
export interface ChatMessage {
  role: 'user' | 'assistant'
  content: string
  images: number[]
}

/**
 * GET /sessions/{id}/memory 的返回：这个会话记住了什么。
 *
 * 聊长了之后，早期对话会被压成一段摘要（模型自己写的，第三人称）。
 * summary 为空表示还没压缩过 —— 不是错误。
 */
export interface SessionMemory {
  session_id: number
  summary: string
  /** 摘要覆盖到第几条消息；0 表示还没压缩过 */
  covers_id: number
}

// ---------------------------------------------------------------- 图片附件

/** POST /chat/attachment 的返回 */
export interface UploadedImage {
  image_id: number
  mime: string
  bytes: number
  url: string
}

// ---------------------------------------------------------------- 角色扮演

/** 角色卡：列表里用的精简版 */
export interface RoleCard {
  id: string
  name: string
  group: string
  emoji: string
  tagline: string
  opening: string
  /** preset = 内置角色；custom / ai_search = 用户自己的 */
  source?: string
}

/** 完整档案：角色详情页用 */
export interface RoleProfile extends RoleCard {
  age: string
  gender: string
  personality: string
  deeds: string
  background: string
  extra: string
  speaking: string
}

/** POST /roleplay/roles/search 的返回：AI 查出来的草稿，还没存库 */
export interface RoleSearchResult {
  role: RoleProfile
  note: string
}

/** POST /roleplay/start 的返回 */
export interface RoleStartResult {
  session_id: number
  role: RoleCard
  opening: string
  memory: string
}

/** GET /roleplay/session/{id} 的返回。role 为 null 表示这是普通闲聊 */
export interface RoleSessionInfo {
  session_id: number
  role: RoleCard | null
  memory: string
}

// ---------------------------------------------------------------- 智能出行

/**
 * GET /trip/list 的一条。
 * last_kind 只代表**最后一轮**，不代表整个会话。
 * 新数据全是 CHAT；ROUTE / TRAVEL 只可能出现在旧架构写的历史记录里。
 */
export interface TripSummary {
  id: number
  title: string
  created_at: string
  updated_at: string
  turn_count: number
  /** 空字符串表示还没有轮次 */
  last_kind: TripTurnKind | ''
}

/**
 * 一轮的类型，对应后端的 trip_sessions.turn_kind。
 *
 * 现在只会写 CHAT。ROUTE / TRAVEL 是旧架构留下的，
 * 保留是因为老记录还在库里，打开时要能显示出来。
 */
export type TripTurnKind = 'CHAT' | 'ROUTE' | 'TRAVEL'

/**
 * 一轮里 AI 的产出。
 *
 * 新数据只填 chat_reply，其余字段是旧架构的四段式内容，
 * 为的是打开历史记录时老数据还能渲染出来（见 events.ts 的 turnFromHistory）。
 */
export interface TripAiOutput {
  chat_reply: string
  route_need: string
  route_compare: string
  route_decision: string
  route_tips: string
  weather: string
  spots: string
  itinerary: string
  advice: string
}

/** GET /trip/{id} 里 turns[] 的一项 */
export interface TripTurn {
  id: number
  title: string
  turn_kind: TripTurnKind
  destination: string
  days: number
  start_date: string
  user_query: string
  ai_output: TripAiOutput
}

/** GET /trip/{id} 的返回 */
export interface TripDetail {
  id: number
  title: string
  created_at: string
  updated_at: string
  turns: TripTurn[]
}

// ---------------------------------------------------------------- 流式事件

/**
 * 出行的事件（POST /trip/chat、POST /trip/resume）
 *
 * 现在的形态和以前完全不同：
 *   以前是「固定流程」，事件按四段（问候/对比/推荐/提醒）往下推；
 *   现在是一个 Agent 循环，它自己决定查什么、说什么，
 *   所以事件只描述「它现在在做什么」「它说了什么」。
 *
 * 一条流里会先后出现这些 kind。
 */
export type TripEvent =
  /** 进度提示 / 8 秒心跳。只显示在「正在做什么」，不产生内容 */
  | { kind: 'SAY'; text: string }
  /** 开始调一个工具。name 是工具名，args 是参数摘要，text 是给用户看的进度话 */
  | {
      kind: 'TOOL'
      name: string
      args: string
      text: string
    }
  /** 工具跑完了。result 是结果摘要（成品类工具会是空串） */
  | { kind: 'TOOL_OK'; name: string; result: string }
  /** 逐字推送。现在只有一段正文，不再分段 */
  | { kind: 'TOKEN'; text: string }
  /** 这一轮说完了。thread_id 后续恢复要用 */
  | { kind: 'DONE'; text: string; chat_id: number | null; thread_id: string }
  /**
   * Agent 停下来等人拍板。
   *
   * 这是真正的暂停：前端要把问题、选项显示成卡片，
   * 用户选了之后打 POST /trip/resume 才继续跑。
   */
  | {
      kind: 'ASK'
      thread_id: string
      question: string
      options: string[]
    }
  /** 出错了。message 是可以直接给用户看的文案 */
  | { kind: 'ERROR'; message: string }

/**
 * 下面是旧架构（调度器 + 路线/攻略子图）的遗留类型，已经删掉了：
 *   RouteOption / RouteOptionCard / RouteOptionRow  —— 路线候选卡片
 *   PlaceOption                                   —— 地点候选
 *   LegacyTripAiOutput                            —— 四段式历史数据
 *
 * 现在历史记录一律走 TripAiOutput（它的字段是全量、带默认值的），
 * events.ts 的 turnFromHistory 直接按 Record 取，不需要单独的类型。
 */

/**
 * 对话的事件（POST /chat）
 *
 * 和出行的 TripEvent 形状一样，但语义不同：出行专门办出行的事，
 * 对话是个通用入口，工具现在只有生图。
 *
 * 和旧版最大的区别：
 *   旧版是 text/plain，会话 id 在响应头 X-Session-Id 里，
 *   生成的图靠往正文尾巴贴 [IMAGE:id] 标记。现在全是事件，正文里不会再出现标记。
 */
export type ChatEvent =
  /** 这一轮用的会话 id。新会话就是刚建的那个，前端靠它更新左侧列表 */
  | { kind: 'SESSION'; session_id: number | null }
  /** 进度提示 / 8 秒心跳。只显示在「正在做什么」，不产生内容 */
  | { kind: 'SAY'; text: string }
  /** 开始调一个工具。name 是工具名，args 是参数摘要，text 是给用户看的进度话 */
  | {
      kind: 'TOOL'
      name: string
      args: string
      text: string
    }
  /** 工具跑完了。result 是结果摘要（生图这类成品工具是空串） */
  | { kind: 'TOOL_OK'; name: string; result: string }
  /** 生成了一张图。前端按 image_id 去 /chat/attachment/{id} 取 */
  | { kind: 'IMAGE'; image_id: number }
  /** 逐字推送 */
  | { kind: 'TOKEN'; text: string }
  /** 这一轮说完了，带完整正文 */
  | { kind: 'DONE'; text: string }
  /** 出错了。message 是可以直接给用户看的文案 */
  | { kind: 'ERROR'; message: string }

/** 客服的事件（POST /customer/chat） */
export type CustomerEvent =
  | { kind: 'START' }
  | { kind: 'TOKEN'; text: string }
  | { kind: 'DONE'; text: string }
  | { kind: 'ERROR'; message: string }

// ---------------------------------------------------------------- 其它

export interface Notice {
  id: string
  title: string
  date: string
  version: string
  intro: string
  items: string[]
}

export interface PresenceOnline {
  online: number
  window_minutes: number
}

export interface HealthInfo {
  ok: boolean
  database: string
  user: string
}
