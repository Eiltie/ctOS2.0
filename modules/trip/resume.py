"""恢复被 ask_user 停住的那一轮：用户回答了，接着往下跑。

和 run_trip_service 的关系：
    run_trip_service 是"开始一轮"，这条是"接着上一轮"。
    两者跑的是同一张图（结构一模一样），区别只有两点：
        1. 恢复用的是 agent_graph_resuming，工具里没有 ask_user
        2. 恢复时带 thread_id，图从上次停的地方继续，而不是重新开始
"""

from langchain_core.messages import AIMessageChunk, ToolMessage
from langgraph.types import Command

from modules.trip.create_graph import agent_graph_resuming
from modules.trip.agent import (
    TOOL_PROGRESS_TEXT,
    TOOL_RESULT_HIDDEN,
    save_turn,
    tool_preview,
)
from modules.trip.session import extract_interrupt, forget_interrupt, take_interrupt
from modules.trip.sse import sse


def resume_service(thread_id, answer, chat_id=None, tenant_id=None):
    """把用户的回答喂回去，接着跑完这一轮。同步生成器。

    answer 是一段文字：可以是用户点的那一项，也可以是用户自己打的字。
    """
    if not thread_id:
        yield sse({"kind": "ERROR", "message": "没有 thread_id，找不到要接着跑的会话。"})
        return

    # 恢复时把答案包成 interrupt() 的返回值
    resume_value = {"answer": str(answer or "").strip()}

    full_text = []
    asked_again = None

    try:
        for mode, payload in agent_graph_resuming.stream(
            Command(resume=resume_value),
            {"configurable": {"thread_id": thread_id}},
            stream_mode=["updates", "messages"],
        ):
            if mode == "messages":
                chunk, meta = payload

                if not isinstance(chunk, AIMessageChunk):
                    continue
                if getattr(chunk, "tool_call_chunks", None):
                    continue
                if not chunk.content:
                    continue

                full_text.append(chunk.content)
                yield sse({"kind": "TOKEN", "text": chunk.content})
                continue

            # 恢复的图里没有 ask_user，正常不会再中断；
            # 万一还有（比如别的地方用了 interrupt），照样报出去
            interrupt_info = extract_interrupt(payload)

            if interrupt_info is not None:
                asked_again = interrupt_info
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
        yield sse({"kind": "ERROR", "message": f"接着跑的时候出错了：{e}"})
        return

    if asked_again is not None:
        return

    forget_interrupt(thread_id)

    text = "".join(full_text).strip() or "接着跑完了，不过没有生成内容，可以再说一次。"

    saved_chat_id = save_turn(answer, text, chat_id, tenant_id)

    yield sse({"kind": "DONE", "text": text, "chat_id": saved_chat_id, "thread_id": thread_id})


def pending_question(thread_id):
    """这次暂停问的是什么。前端刷新后重新打开卡片时用。"""
    return take_interrupt(thread_id)
