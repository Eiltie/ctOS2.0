"""角色扮演的对话出口：把角色提示词、历史消息和这句话交给模型，逐块吐出来。

联网的处理（见 fresh_info.py）：
    用户这句话如果需要外部信息，先偷偷查一下，把结果塞进角色上下文。
    角色不知道有"查"这个动作，它只是"恰好知道"。
    这件事在开始吐字之前做完 —— 查的时间就是用户多等的那几秒。
"""

from langchain_core.messages import HumanMessage, SystemMessage

from common.llm import get_llm
from databases.modules.db_roleplay import get_role_mood
from modules.chat.roleplay.fresh_info import build_context_block, decide, fetch
from modules.chat.roleplay.mood import build_mood_text
from modules.chat.roleplay.prompts import build_role_prompt

# 角色扮演要活泼一点，和闲聊一样
ROLE_TEMPERATURE = 0.8


async def role_play_stream(role, history, query, memory="", tenant_id=None):
    """流式产出角色的回复。

    history 是 LangChain 的消息列表，query 是用户刚说的一句话，
    memory 是这个角色记住的事（可以没有）。

    tenant_id 传了才去取「此刻的心情」。没传就按没有心情处理 ——
    命令行调试和测试用得到这种情况。
    """
    system_prompt = build_role_prompt(role, memory)

    # 心情决定它这会儿配不配合。放在最前面，比什么都影响语气
    mood_text = _mood_text(role, tenant_id)
    if mood_text:
        system_prompt = f"{system_prompt}\n\n{mood_text}"

    # 判断要不要查外部信息。大部分时候这一步是空的（粗筛就挡掉了）
    context = _fresh_context(query, role)
    if context:
        system_prompt = f"{system_prompt}\n\n{context}"

    messages = [SystemMessage(content=system_prompt)]
    messages.extend(history)
    messages.append(HumanMessage(content=query))

    llm = get_llm(temperature=ROLE_TEMPERATURE)

    async for chunk in llm.astream(messages):
        if chunk.content:
            yield chunk.content


def _mood_text(role, tenant_id):
    """取角色此刻的心情拼成提示词片段；取不到返回空字符串。"""
    if tenant_id is None:
        return ""

    try:
        mood = get_role_mood(tenant_id, role.get("id"))
        return build_mood_text(mood)
    except Exception as e:
        print(f"[角色心情] 读取失败：{e}")
        return ""


def _fresh_context(query, role):
    """需要的话查一下外部信息，返回要塞进提示词的片段；不需要返回空字符串。

    任何一步失败都返回空字符串 —— 联网是加分项，
    不能因为查不到就让角色答不上话来。
    """
    try:
        plan = decide(query, role)
        if not plan:
            return ""

        # 能查到，但这个角色不该知道（比如古代角色问股市）
        if not plan["should_know"]:
            return ""

        facts = fetch(plan["query"])
        if not facts:
            return ""

        return build_context_block(facts)
    except Exception as e:
        print(f"[角色联网] 出错了，按没有外部信息处理：{e}")
        return ""
