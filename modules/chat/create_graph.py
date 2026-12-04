"""闲聊｜图组装

做什么：把 agent 节点连成一张图。
被谁用：modules/chat/stream.py 在 import 时调 create_graph()。

图有两种形态，取决于有没有工具：

    没工具（第一阶段）           有工具（挂了生图之后）
    START → agent → END        START → agent ⇄ tools → END

为什么要有"没工具"那种：
    改造成 agent 循环时先不挂任何工具，用来验证「换了结构但行为没变」。
    出问题时能确定是循环写错了，而不是工具调用写错了。
"""

from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode

from modules.chat.node import make_agent_node
from modules.chat.state import AgentState


def route_after_agent(state: AgentState) -> str:
    """agent 刚说完话：要调工具就绕一圈，否则结束。"""
    last = state["messages"][-1]

    if getattr(last, "tool_calls", None):
        return "tools"

    return END


def create_graph(tools=(), summary=""):
    """组装并编译对话图。

    tools：交给模型绑定的工具。传空（默认）就是纯聊天，图退化成一条直线。
    summary：这个会话的早期对话摘要，进系统提示词。没有就传空。
    """
    tools = list(tools)

    graph = StateGraph(AgentState)
    graph.add_node("agent", make_agent_node(tools, summary=summary))
    graph.add_edge(START, "agent")

    # 没有工具就不长 tools 节点，图退化成 START → agent → END
    if tools:
        graph.add_node("tools", ToolNode(tools, handle_tool_errors=True))
        graph.add_conditional_edges("agent", route_after_agent, {
            "tools": "tools",
            END: END,
        })
        graph.add_edge("tools", "agent")
    else:
        graph.add_edge("agent", END)

    return graph.compile()
