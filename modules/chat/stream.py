"""对话模块的对外出口，吐 SSE 事件流。

发出去的事件（和智能出行同一套）：
    SESSION   这一轮用的会话 id（新会话就是刚建的那个）
    SAY       一句进度说明 / 心跳
    TOOL      模型要调工具了
    TOOL_OK   工具回来了
    TOKEN     模型说的正文，逐字推
    DONE      这一轮结束，带完整正文
    ERROR     出错

为什么从纯文本改成 SSE：
    纯文本没有事件类型，生图那十几秒里前端什么都收不到，用户看到的是一个卡住的界面。
    改成事件之后，「正在画……」有地方放，图片也变成结构化数据（不用再往文字里贴 [IMAGE:id]）。

为什么是同步生成器：
    图执行和生图工具都是同步的，交给 api 层用工作线程跑（见 modules/chat/sse.py）。
"""

import re

from langchain_core.messages import AIMessageChunk, ToolMessage

from modules.chat.create_graph import create_graph
from modules.chat.memory import load_summary
from modules.chat.sse import sse
from modules.chat.tools import chat_tools

# 图片标记：生图工具成功后在结果里带 [IMAGE:id]，这里抠出来发 IMAGE 事件
_IMAGE_MARK_RE = re.compile(r"\[IMAGE:(\d+)\]")

# 工具名 → 给用户看的进度话。不在表里的工具用默认的「正在 xxx…」
TOOL_PROGRESS_TEXT = {
    "generate_image": "正在画图…",
    "web_search": "正在查…",
}

# 工具结果给前端展示的字符上限
TOOL_OUTPUT_PREVIEW = 300


def _preview(text) -> str:
    """把工具结果压成前端能展示的一小段。"""
    text = " ".join(str(text or "").split())
    return text if len(text) <= TOOL_OUTPUT_PREVIEW else text[:TOOL_OUTPUT_PREVIEW] + "…"


def run_graph(query, tenant_id=None, session_id=None):
    """跑对话图，逐条 yield SSE。同步生成器，由 api 层放进工作线程。

    query：消息列表（history + 这一轮的用户消息）。

    tenant_id / session_id：生图时要用。
      tenant_id 决定图存到哪个租户目录、登记在哪条记录上。
      session_id 用来取这个会话的早期摘要（聊长了之后模型靠它记着前面）。
    """
    # 这一轮的会话 id 先告诉前端，新会话时前端靠它拿到 id
    yield sse({"kind": "SESSION", "session_id": session_id})

    # 这个会话更早聊过的事（压缩成了摘要）。没有就是空字符串
    summary = load_summary(session_id, tenant_id) if session_id else ""

    # 生图工具要把 tenant_id 闭进去（图必须存进当前租户），所以工具集按请求造
    graph = create_graph(chat_tools(tenant_id), summary=summary)

    parts = []
    seen_images = set()
    failed = False

    try:
        chunks = graph.stream(
            {"messages": query, "round_count": 0},
            stream_mode=["updates", "messages"],
        )

        for mode, payload in chunks:
            if mode == "messages":
                chunk, _meta = payload

                # 工具结果不是正文 —— 里面的内容模型看过就够了，不能吐给用户
                if isinstance(chunk, ToolMessage):
                    for image_id in _IMAGE_MARK_RE.findall(chunk.content or ""):
                        number = int(image_id)
                        if number not in seen_images:
                            seen_images.add(number)
                            yield sse({"kind": "IMAGE", "image_id": number})
                    continue

                if not isinstance(chunk, AIMessageChunk):
                    continue

                # 只要模型写出来的正文；工具调用时产生的那部分不算正文
                if getattr(chunk, "tool_call_chunks", None):
                    continue
                if not chunk.content:
                    continue

                parts.append(chunk.content)
                yield sse({"kind": "TOKEN", "text": chunk.content})
                continue

            # updates：工具要调了 / 调完了
            for node_name, update in (payload or {}).items():
                if not isinstance(update, dict):
                    continue

                if node_name == "agent":
                    for message in update.get("messages") or []:
                        for call in getattr(message, "tool_calls", None) or []:
                            name = call.get("name") or ""
                            yield sse({
                                "kind": "TOOL",
                                "name": name,
                                "args": _preview(call.get("args")),
                                "text": TOOL_PROGRESS_TEXT.get(name, f"正在{name}…"),
                            })
                    continue

                if node_name == "tools":
                    for message in update.get("messages") or []:
                        if not isinstance(message, ToolMessage):
                            continue
                        name = message.name or ""
                        # 生图的结果里是 [IMAGE:id]，不值得给用户看，只发 IMAGE 事件
                        raw = message.content or ""
                        result = "" if _IMAGE_MARK_RE.search(raw) else _preview(raw)
                        yield sse({"kind": "TOOL_OK", "name": name, "result": result})

    except Exception as e:
        failed = True
        print(f"[对话] 这一轮没跑通：{e}")
        yield sse({"kind": "ERROR", "message": f"这次没跑通：{e}"})

    if failed:
        return

    yield sse({"kind": "DONE", "text": "".join(parts).strip()})
