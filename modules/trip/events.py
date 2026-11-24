"""把 Agent 图跑出来的流，翻译成前端认识的事件。

为什么单独抽出来：
    "开始一轮"和"恢复一轮"跑的是同一张图、同一套事件，
    只是入口不同（一个是新状态，一个是 Command(resume=...)）。
    这段翻译以前在 agent.py 和 resume.py 里各写了一遍，改一处要记得改两处。
    抽到这里之后两边都只调 translate_stream()。

只做"图 → 事件"的翻译，不碰存库，也不决定什么时候开始/结束。
"""

from langchain_core.messages import AIMessageChunk, ToolMessage

from modules.trip.session import extract_interrupt
from modules.trip.sse import sse

# 工具返回给前端展示的字符上限，防止一个长搜索结果把消息撑爆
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


def tool_preview(text):
    """把一个工具结果压成前端能展示的一小段。"""
    text = " ".join(str(text or "").split())

    if len(text) <= TOOL_OUTPUT_PREVIEW:
        return text

    return text[:TOOL_OUTPUT_PREVIEW] + "…"


def translate_stream(chunks, thread_id, state):
    """把一个图的 stream 翻译成 SSE 字符串。

    chunks：graph.stream(..., stream_mode=["updates", "messages"]) 的输出
    thread_id：这一轮的线程号，ASK 事件要带
    state：调用方给的 dict，跑完会被填上：
        text    模型这一轮说的正文（拼好的），还没跑完就是空
        asked   停在等人回答时的中断内容；没停是 None

    出错不在这里捕获，交给调用方处理——它才知道该说什么文案。
    """
    parts = []

    for mode, payload in chunks:
        if mode == "messages":
            chunk, _meta = payload

            # 只要模型写出来的正文；工具调用时产生的那部分不算正文
            if not isinstance(chunk, AIMessageChunk):
                continue
            if getattr(chunk, "tool_call_chunks", None):
                continue
            if not chunk.content:
                continue

            parts.append(chunk.content)
            yield sse({"kind": "TOKEN", "text": chunk.content})
            continue

        # 图停在半路等人回答
        interrupt_info = extract_interrupt(payload)

        if interrupt_info is not None:
            state["asked"] = interrupt_info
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

    state["text"] = "".join(parts).strip()
