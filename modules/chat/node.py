"""闲聊｜Agent 节点

做什么：每一圈看完整对话，决定是直接说话，还是调一个工具。
被谁用：modules/chat/create_graph.py 注册为 agent 节点。

和出行（modules/trip/node.py）是同一套写法，区别只有提示词和温度。

工具集是构建时传进来的，不是写死在这里：
    create_graph(tools) 传什么，这个节点就绑什么。
    传空列表时完全不调 bind_tools —— 行为和不做 agent 化时一模一样。
"""

from datetime import date

from langchain_core.messages import SystemMessage

from common.llm import get_llm
from modules.chat.prompts import ctOS_chat_prompts
from modules.chat.state import MAX_ROUNDS, AgentState

# 模型温度。
#
# 为什么从 0.7 降到 0.4：
#   绑了工具之后，模型要产出结构化参数（generate_image 的 prompt）。
#   0.7 下同一个意图会抽出三种说法，甚至把整段对话塞进 prompt。
#   0.4 和出行一样稳；闲聊的活泼感主要靠提示词和上下文撑着，不靠温度。
TEMPERATURE = 0.4


def _today_text() -> str:
    """今天的日期和星期。每一圈重新取，跨零点的会话也不会用旧的。

    为什么要给模型日期：
        它训练数据有截止时间，不给日期就会把"现在"当成训练时的那一刻。
        用户问"今天几号""最近有什么新闻"，没日期它会答成去年的。
    """
    today = date.today()
    return f"{today}（星期{'一二三四五六日'[today.weekday()]}）"


def make_agent_node(tools, summary=""):
    """造一个 agent 节点，绑定给定的工具集。

    summary：这个会话的早期对话摘要（没有就是空字符串）。
             它进系统提示词，让模型知道「更早聊过什么」——
             否则聊长了以后，模型对前面那段完全失忆。
    """

    def agent_node(state: AgentState) -> dict:
        """这一圈做什么：直接说，还是调工具。"""
        messages = state["messages"]
        rounds = state.get("round_count") or 0

        # 系统提示词每圈都放在最前面，不进历史
        prompt = ctOS_chat_prompts.replace("{today}", _today_text())
        if summary:
            prompt += (
                "\n\n# 这个会话更早聊过的事\n"
                f"{summary}\n"
                "上面这些是之前聊的，你现在看不到原文了。用户提起的时候，"
                "按这个来回应；这里没写到、你又确实不知道的细节，就直说让他再说一次，不要编。"
            )

        call_messages = [SystemMessage(content=prompt)] + list(messages)

        llm = get_llm(temperature=TEMPERATURE)

        # 转够了就不给工具，逼它用手上已有的信息说话。
        # tools 为空时这一步直接跳过 —— 就是纯聊天，和 agent 化之前一致。
        if rounds < MAX_ROUNDS and tools:
            llm = llm.bind_tools(tools)

        reply = llm.invoke(call_messages)

        return {
            "messages": [reply],
            "round_count": [1 if getattr(reply, "tool_calls", None) else 0],
        }

    return agent_node
