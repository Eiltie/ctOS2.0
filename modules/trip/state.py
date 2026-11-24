"""出行 Agent 的状态。

只有两样东西：
    messages     这一轮对话的消息（含工具的调用和结果）
    round_count  这一轮已经转了几圈，防止工具反复失败时无限循环

为什么不放"目的地/天数/天气"这些字段：
    模型需要的一切都在 messages 里——它自己说过的话、工具返回的结果，
    都在窗口里看得见。再抽一份结构化字段出来，就多了一份要维护、
    又容易和 messages 对不上的副本。

哪天发现"模型总是忘了前面查过什么"，再回来加字段，别提前加。
"""

import operator
from typing import Annotated, NotRequired, TypedDict

from langgraph.graph.message import add_messages


def add_rounds(left: int, right) -> int:
    """累加转圈数。节点返回整数或单元素列表都接受。"""
    if isinstance(right, (list, tuple)):
        right = sum(int(item) for item in right)

    return int(left or 0) + int(right or 0)


class TripState(TypedDict):
    # 完整对话。用户的话、模型的话、工具调用的结果都在这里
    messages: Annotated[list, add_messages]

    # 这一轮转了几圈（每次调工具算一圈）。到了上限就不再给工具
    round_count: Annotated[NotRequired[int], add_rounds]
