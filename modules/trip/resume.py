"""恢复被 ask_user 停住的那一轮：用户回答了，接着往下跑。

和 run_trip_service 的关系：
    两者跑的是同一张图，区别只有两点：
        1. 恢复用 agent_graph_resuming（工具里没有 ask_user，不会再停下来问）
        2. 恢复带 Command(resume=...)，从上次停的地方继续，而不是重新开始
"""

from langgraph.types import Command

from modules.trip.agent import save_turn
from modules.trip.create_graph import agent_graph_resuming
from modules.trip.events import translate_stream
from modules.trip.session import forget_interrupt, take_interrupt
from modules.trip.sse import sse


def resume_service(thread_id, answer, chat_id=None, tenant_id=None):
    """把用户的回答喂回去，接着跑完这一轮。同步生成器。

    answer 是一段文字：可以是用户点的那一项，也可以是用户自己打的字。
    """
    if not thread_id:
        yield sse({"kind": "ERROR", "message": "没有 thread_id，找不到要接着跑的会话。"})
        return

    # interrupt() 的返回值就是这个 dict 里的 answer
    resume_value = {"answer": str(answer or "").strip()}

    chunks = agent_graph_resuming.stream(
        Command(resume=resume_value),
        {"configurable": {"thread_id": thread_id}},
        stream_mode=["updates", "messages"],
    )

    state = {"text": "", "asked": None}

    try:
        yield from translate_stream(chunks, thread_id, state)
    except Exception as e:
        forget_interrupt(thread_id)
        yield sse({"kind": "ERROR", "message": f"接着跑的时候出错了：{e}"})
        return

    if state["asked"] is not None:
        # 恢复图里没有 ask_user，正常不会走到这；
        # 万一以后别的地方也用了 interrupt，照样停住等下一次恢复
        return

    forget_interrupt(thread_id)

    text = state["text"] or "接着跑完了，不过没有生成内容，可以再说一次。"

    saved_chat_id = save_turn(answer, text, chat_id, tenant_id)

    yield sse({"kind": "DONE", "text": text, "chat_id": saved_chat_id, "thread_id": thread_id})


def pending_question(thread_id):
    """这次暂停问的是什么。前端刷新后重新打开卡片时用。"""
    return take_interrupt(thread_id)
