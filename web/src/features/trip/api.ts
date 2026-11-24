/**
 * 智能出行的接口调用。
 *
 * 两个流式接口：
 *   POST /trip/chat            唯一入口（Agent 自己判断该干什么）
 *   POST /trip/resume          Agent 停下来等人拍板，用户答完接着跑
 *
 * 这两个接口的事件格式完全一致（都是 SSE + kind 字段）。
 */
import { http } from '@/shared/api/http'
import { streamRequest, type StreamHandlers } from '@/shared/api/stream'
import type { TripDetail, TripSummary } from '@/shared/types/api'

/** GET /trip/list —— 出行记录（和对话的会话列表是两套数据） */
export function listTrips(): Promise<TripSummary[]> {
  return http.get<TripSummary[]>('/trip/list')
}

/** GET /trip/{id} —— 一个会话的全部轮次 */
export function getTrip(tripId: number): Promise<TripDetail> {
  return http.get<TripDetail>(`/trip/${tripId}`)
}

/** DELETE /trip/{id} */
export function deleteTrip(tripId: number): Promise<{ deleted: boolean }> {
  return http.delete<{ deleted: boolean }>(`/trip/${tripId}`)
}

/**
 * POST /trip/delete-batch —— 批量删除。
 *
 * 为什么用 POST 而不是 DELETE：
 *   DELETE 带请求体不规范，后端也把批量删做成了 POST（见 api/routes/trip.py）。
 */
export function deleteTrips(ids: number[]): Promise<{ deleted: number }> {
  return http.post<{ deleted: number }>('/trip/delete-batch', { ids })
}

// ---------------------------------------------------------------- 流式

/** 发一句话给智能出行。这是唯一入口，不需要用户选「路线」还是「攻略」 */
export function askTrip(
  input: {
    query: string
    /** 历史：既可以是用户说的话，也可以是 (角色, 文字) 二元组 */
    history: (string | [string, string])[]
    chatId: number | null
    imageIds: number[]
  },
  handlers: StreamHandlers,
): () => void {
  const body: Record<string, unknown> = {
    query: input.query,
    history: input.history,
    image_ids: input.imageIds,
  }
  // 不传 = 新开一个出行会话
  if (input.chatId !== null) body.chat_id = input.chatId

  return streamRequest('/trip/chat', body, 'sse', handlers)
}

/**
 * Agent 停在 ask_user 等人回答，用户给了答案，接着跑。
 *
 * answer 可以是用户点的那一项，也可以是用户自己打的字。
 */
export function resumeTrip(
  input: { threadId: string; answer: string; chatId: number | null },
  handlers: StreamHandlers,
): () => void {
  const body: Record<string, unknown> = {
    thread_id: input.threadId,
    answer: input.answer,
  }
  if (input.chatId !== null) body.chat_id = input.chatId

  return streamRequest('/trip/resume', body, 'sse', handlers)
}
