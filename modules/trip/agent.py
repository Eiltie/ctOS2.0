"""智能出行的执行层：把一句话喂给 Agent 图，边跑边吐 SSE。

这一层只做三件事：
    1. 装消息、给这一轮一个线程号（暂停恢复靠它认人）
    2. 把图跑出来的东西翻译成前端认识的事件
    3. 认出"图停在等人回答"这件事，把它报给前端

没有分派逻辑。"该干什么"全在图里。
"""

from datetime import date

from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage, ToolMessage

from databases.modules.db_trip import save_trip_turn
from modules.trip.create_graph import agent_graph
from modules.trip.session import (
    extract_interrupt,
    forget_interrupt,
    new_thread_id,
    remember_interrupt,
)
from modules.trip.sse import sse

# 单个工具返回给前端展示的字符上限，防止一个长搜索结果把消息撑爆
TOOL_OUTPUT_PREVIEW = 400

# make_guide 返回的就是成品攻略，不该整段塞进"工具结果"，
# 否则用户会看到攻略两遍（一遍在工具结果里，一遍在正文里）
TOOL_RESULT_HIDDEN = {"make_guide"}

# 工具名 -> 给用户看的进度话。不在表里的工具就不发进度
TOOL_PROGRESS_TEXT = {
    "search_spots": "正在搜景点…",
    "get_weather_data": "正在查天气…",
    "get_directions": "正在查路线…",
    "make_guide": "正在排攻略…",
}


def build_messages(query, history, user_content=None):
    """把历史对话和这一轮的用户消息装成图能吃的格式。

    history 支持两种写法：
        纯字符串        当作用户说过的话（旧接口，兼容用）
        (角色, 文字)    角色是 "user" 或 "ai"，能保留模型自己说过的话
    第二种是为了让模型看得到上一轮自己推荐过什么——
    用户说"回头我准备一下"时，它才知道"回头"指的是哪一趟。
    """
    messages = []

    for item in history or []:
        if isinstance(item, (list, tuple)) and len(item) == 2:
            role, text = item
            if not text:
                continue
            messages.append(AIMessage(content=str(text)) if role == "ai"
                            else HumanMessage(content=str(text)))
        elif item:
            messages.append(HumanMessage(content=str(item)))

    messages.append(HumanMessage(content=user_content if user_content is not None else query))

    return messages


def tool_preview(text):
    """把一个工具结果压成前端能展示的一小段。"""
    text = " ".join(str(text or "").split())

    if len(text) <= TOOL_OUTPUT_PREVIEW:
        return text

    return text[:TOOL_OUTPUT_PREVIEW] + "…"


def save_turn(query, text, chat_id, tenant_id):
    """存一轮，失败只打印——存库不该拖垮已经生成的结果。

    新架构下没有四段了，整段回答存在 chat_reply 里，
    历史回放时直接当正文显示。
    """
    if not text:
        return chat_id

    try:
        return save_trip_turn(
            query, {"chat_reply": text}, "CHAT",
            chat_id=chat_id, tenant_id=tenant_id,
        )
    except Exception as e:
        print(f"[数据库] 出行记录写入失败（不影响本次结果）：{e}")
        return chat_id


def run_trip_service(query, history, chat_id=None, tenant_id=None, user_content=None):
    """跑这一轮，逐条 yield SSE。同步生成器，由 stream.py 包起来放进工作线程。

    发出去的事件：
        TOOL      模型要调工具了（name + 参数摘要 + 进度话）
        TOOL_OK   工具回来了（结果摘要）
        TOKEN     模型说的正文，逐字推
        ASK       图停在等人回答了（question + options），前端该弹卡片
        DONE      这一轮结束，带完整正文和 thread_id
        ERROR     出错
    """
    messages = build_messages(query, history, user_content)

    # 这一轮的线程号。做攻略时如果要暂停，恢复接口靠它找回现场
    thread_id = new_thread_id(tenant_id)

    full_text = []
    asked = None

    try:
        for mode, payload in agent_graph.stream(
            {"messages": messages, "round_count": 0},
            {"configurable": {"thread_id": thread_id}},
            stream_mode=["updates", "messages"],
        ):
            if mode == "messages":
                chunk, meta = payload

                # 只要模型写出来的正文；工具调用时产生的那部分不算正文
                if not isinstance(chunk, AIMessageChunk):
                    continue
                if getattr(chunk, "tool_call_chunks", None):
                    continue
                if not chunk.content:
                    continue

                full_text.append(chunk.content)
                yield sse({"kind": "TOKEN", "text": chunk.content})
                continue

            # 图停在半路等人回答
            interrupt_info = extract_interrupt(payload)

            if interrupt_info is not None:
                asked = interrupt_info
                remember_interrupt(thread_id, interrupt_info)
                yield sse({
                    "kind": "ASK",
                    "thread_id": thread_id,
                    "question": interrupt_info.get("question", ""),
                    "options": interrupt_info.get("options") or [],
                })
                continue

            for node_name, update in payload.items():
                if node_name == "__interrupt__":
                    # 中断已经在上面的 extract_interrupt 里处理过了
                    continue

                if not isinstance(update, dict):
                    continue

                if node_name == "agent":
                    for message in update.get("messages") or []:
                        for call in getattr(message, "tool_calls", None) or []:
                            name = call.get("name") or ""
                            yield sse({
                                "kind": "TOOL",
                                "name": name,
                                "args": tool_preview(call.get("args")),
                                "text": TOOL_PROGRESS_TEXT.get(name, f"正在{name}…"),
                            })
                    continue

                if node_name == "tools":
                    for message in update.get("messages") or []:
                        if not isinstance(message, ToolMessage):
                            continue
                        name = message.name or ""
                        yield sse({
                            "kind": "TOOL_OK",
                            "name": name,
                            "result": "" if name in TOOL_RESULT_HIDDEN
                                      else tool_preview(message.content),
                        })

    except Exception as e:
        forget_interrupt(thread_id)
        yield sse({"kind": "ERROR", "message": f"这次没跑通：{e}"})
        return

    text = "".join(full_text).strip()

    if asked is not None:
        # 停在等人回答，这一轮没有"说完"，不发 DONE。
        # 前端看到 ASK 就该弹卡片，等用户选完之后打恢复接口。
        return

    forget_interrupt(thread_id)

    if not text:
        text = "这句我没处理明白。你可以说得具体一点，比如想去哪、要查什么。"

    saved_chat_id = save_turn(query, text, chat_id, tenant_id)

    yield sse({"kind": "DONE", "text": text, "chat_id": saved_chat_id, "thread_id": thread_id})
