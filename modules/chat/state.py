"""闲聊｜图的状态定义

做什么：声明图里流转的两个字段。
被谁用：modules/chat/create_graph.py 和 node.py。

messages     这条对话的全部消息（用 add_messages 累加，不是覆盖）
round_count  这一轮转了几圈（每次调工具算一圈）。到了上限就不再给工具

为什么加 round_count：
    变成 agent 循环之后，模型可能反复调同一个工具（查同一个东西、画同一张图）。
    没有上限就是无限循环，用户永远等不到回答。
    modules/trip/state.py 用的是同一种写法。
"""

from typing import TypedDict, Annotated, NotRequired

from langgraph.graph.message import add_messages

# agent 最多转几圈。闲聊用工具的场景比出行简单，4 圈足够；
# 超过说明模型在反复做同一件事，该收手了。
MAX_ROUNDS = 4


def add_rounds(left: int, right) -> int:
    """累加转圈数。节点返回整数或单元素列表都接受。"""
    if isinstance(right, (list, tuple)):
        right = sum(int(item) for item in right)

    return int(left or 0) + int(right or 0)


class AgentState(TypedDict):
    # 完整对话。用户的话、模型的话、工具调用的结果都在这里
    messages: Annotated[list, add_messages]

    # 这一轮转了几圈（每次调工具算一圈）。到了上限就不再给工具
    round_count: Annotated[NotRequired[int], add_rounds]
