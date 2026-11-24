"""智能出行的 Agent 图：START → agent ⇄ tools → END。

一张图，一个循环，一条条件边：

    START → agent
              │
     ┌────────┴────────┐
     │                 │
  要调工具          不调工具
     │                 │
   tools               END
     │
     └──→ 回到 agent

没有分类器，没有子图，没有固定流程。"该干什么"完全由 agent 每圈的判断决定。

为什么要带检查点：
    ask_user 工具会 interrupt()，那一刻图是"挂在半路"的。
    没有检查点就没法恢复——状态存不下来，恢复时等于从头再来。
    所以这张图必须带 checkpointer，并且每次调用都要带 thread_id。

为什么要编译两张：
    恢复的那一次调用**不能**再把 ask_user 给模型。
    否则它刚问完用户、拿到回答，可能又觉得"这事还得问"，再问一遍、再停住，
    用户会陷进不停的提问里。
    所以：
        agent_graph          = 工具里有 ask_user（正常开始一轮用它）
        agent_graph_resuming = 工具里没有 ask_user（恢复时用它）
    两张图结构完全一样，只有工具集不同。
"""

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode

from modules.trip.checkpoints import get_checkpointer
from modules.trip.node import make_agent_node
from modules.trip.state import TripState
from modules.trip.tools import TRIP_TOOLS, make_ask_user_tool


def route_after_agent(state: TripState) -> str:
    """agent 刚说完话：要调工具就绕一圈，否则结束。"""
    last = state["messages"][-1]

    if getattr(last, "tool_calls", None):
        return "tools"

    return END


def build_graph(tools, bind_tools_for_model=None):
    """用给定的一套工具组装图。

    tools：ToolNode 能执行的工具全集。必须包含状态里可能出现过的所有 tool_call
           对应的工具——包括 ask_user。否则恢复时那条"用户回答了"的 ToolMessage
           找不到接收者，会直接报 "not a valid tool"。
    bind_tools_for_model：实际绑给模型、让它能主动调的工具。
           不传就等同 tools。恢复时要传一个不含 ask_user 的列表，
           这样模型看不到它就不会再问，但工具节点仍然认得这条调用。
    """
    model_tools = tools if bind_tools_for_model is None else bind_tools_for_model

    graph = StateGraph(TripState)

    graph.add_node("agent", make_agent_node(model_tools))
    graph.add_node("tools", ToolNode(tools, handle_tool_errors=True))

    graph.add_edge(START, "agent")
    graph.add_conditional_edges("agent", route_after_agent, {
        "tools": "tools",
        END: END,
    })
    graph.add_edge("tools", "agent")

    return graph


def _default_checkpointer():
    """默认用路线/攻略一直在用的那个 saver。

    它已经在 databases/checkpoints/ 下，文件打不开会退回内存，够用。
    单独写一层是为了将来换存储只改这里。
    """
    try:
        return get_checkpointer()
    except Exception as e:
        print(f"[出行] 检查点不可用，暂停功能关闭：{e}")
        return MemorySaver()


def build_all(checkpointer=None):
    """编译两张图，返回（正常图, 恢复图）。

    两张图的 ToolNode 都是全集（含 ask_user），
    区别只在**模型能看到哪些工具**：
        正常图：模型能看到 ask_user，可以主动停下来问
        恢复图：模型看不到 ask_user，只能接着干活，不会又问一遍
    """
    saver = checkpointer or _default_checkpointer()

    full_tools = TRIP_TOOLS + [make_ask_user_tool()]

    with_ask = build_graph(full_tools, bind_tools_for_model=full_tools).compile(checkpointer=saver)
    without_ask = build_graph(full_tools, bind_tools_for_model=TRIP_TOOLS).compile(checkpointer=saver)

    return with_ask, without_ask


agent_graph, agent_graph_resuming = build_all()
