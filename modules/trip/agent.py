"""智能出行的执行层：把一句话喂给 Agent 图，边跑边吐 SSE。

这一层只做三件事：
    1. 装消息、给这一轮一个线程号（暂停恢复靠它认人）
    2. 借 events.translate_stream 把图的事件翻译成前端认识的格式
    3. 说完了就存库

没有分派逻辑。"该干什么"全在图里。
"""

from langchain_core.messages import AIMessage, HumanMessage

from databases.modules.db_trip import save_trip_turn
from modules.trip.create_graph import agent_graph
from modules.trip.events import translate_stream
from modules.trip.session import (
    forget_interrupt,
    new_thread_id,
    remember_interrupt,
)
from modules.trip.sse import sse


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
        TOOL      模型要调工具了
        TOOL_OK   工具回来了
        TOKEN     模型说的正文，逐字推
        ASK       图停在等人回答了，前端该弹卡片
        DONE      这一轮结束，带完整正文和 thread_id
        ERROR     出错
    """
    messages = build_messages(query, history, user_content)

    # 这一轮的线程号。中途要停下来问人时，恢复接口靠它找回现场
    thread_id = new_thread_id(tenant_id)

    chunks = agent_graph.stream(
        {"messages": messages, "round_count": 0},
        {"configurable": {"thread_id": thread_id}},
        stream_mode=["updates", "messages"],
    )

    state = {"text": "", "asked": None}

    try:
        yield from translate_stream(chunks, thread_id, state)
    except Exception as e:
        forget_interrupt(thread_id)
        yield sse({"kind": "ERROR", "message": f"这次没跑通：{e}"})
        return

    if state["asked"] is not None:
        # 停在等人回答：这一轮没有"说完"，不发 DONE。
        # 前端看到 ASK 就弹卡片，用户答完打恢复接口接着跑。
        remember_interrupt(thread_id, state["asked"])
        return

    forget_interrupt(thread_id)

    text = state["text"] or "这句我没处理明白。你可以说得具体一点，比如想去哪、要查什么。"

    saved_chat_id = save_turn(query, text, chat_id, tenant_id)

    yield sse({"kind": "DONE", "text": text, "chat_id": saved_chat_id, "thread_id": thread_id})
