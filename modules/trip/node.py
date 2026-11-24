"""智能出行的 Agent 节点：想清楚该不该动手，动手就调工具。

这个节点每一圈做一件事：
    看完整对话（用户说的、自己说的、工具查到的）
    → 决定：直接回答，还是调一个工具
    → 调工具就返回带 tool_calls 的消息，图会把它送到 tools 节点
    → 不调工具就直接回答，图结束

工具集是构建时传进来的，不是写死在这里：
    正常开始一轮，工具里有 ask_user（模型可以停下来问用户）；
    恢复的时候，工具里没有 ask_user（它必须接着干活，不能再问）。
"""

from datetime import date

from langchain_core.messages import SystemMessage

from common.llm import get_llm
from modules.trip.prompts import build_system_prompt
from modules.trip.state import TripState

# 最多转几圈。正常对话一两圈就够，超过说明模型在反复查同一个东西
MAX_ROUNDS = 6

# 模型温度。比闲聊稳，比旧版出行（0.3）活一点
TEMPERATURE = 0.4


def _today_text() -> str:
    """今天的日期和星期。每一圈重新取，跨零点的会话也不会用旧的。"""
    today = date.today()
    return f"{today}（星期{'一二三四五六日'[today.weekday()]}）"


def make_agent_node(tools):
    """造一个 agent 节点，绑定给定的工具集。"""

    def agent_node(state: TripState) -> dict:
        """这一圈做什么：直接说，还是调工具。"""
        messages = state["messages"]
        rounds = state.get("round_count") or 0

        # 系统提示词每圈都放在最前面，不进历史
        call_messages = [SystemMessage(content=build_system_prompt(_today_text()))] + list(messages)

        llm = get_llm(temperature=TEMPERATURE)

        # 转够了就不给工具，逼它用手上已有的信息说话
        if rounds < MAX_ROUNDS and tools:
            llm = llm.bind_tools(tools)

        reply = llm.invoke(call_messages)

        return {
            "messages": [reply],
            "round_count": [1 if getattr(reply, "tool_calls", None) else 0],
        }

    return agent_node
