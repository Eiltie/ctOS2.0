"""对话记忆：聊得太长时，把早期对话压成一段摘要。

为什么需要：
    闲聊按字数取历史（见 sessions.py 的 HISTORY_CHAR_BUDGET）。
    超过预算的那部分以前是直接丢掉 —— 聊到几十轮，最前面说过的事就彻底没了。
    压缩之后，丢掉的只是「原文」，内容变成一段摘要留在提示词里。

和角色扮演的 memory.py 的区别：
    那边按「角色」存，所有会话共用一份（换会话还记着）；
    这边按「会话」存，每个会话各记各的 —— 聊天里没有"人设"要延续，
    记忆就该跟着会话走，换个会话就是新的开始。

什么时候压：
    历史里（summary_covers_id 之后的部分）攒够了 COMPRESS_TRIGGER 条，压一次。
    不是每轮都压，那样多花的模型调用和延迟不划算。
"""

from common.llm import get_llm
from databases.modules.db_chat import (
    get_messages_after,
    get_session_memory,
    save_session_memory,
)

# 攒够多少条就该压缩一次。
#
# 取 20 条（10 轮对话）：太少会频繁调模型，太多则第一次压缩前
# 早期内容已经被字数预算挤掉了。
COMPRESS_TRIGGER = 20

# 压缩后摘要的字数上限。太长了反而占预算，也就失去「压缩」的意义
SUMMARY_LIMIT = 600

# 压缩要稳，不要发挥
SUMMARY_TEMPERATURE = 0.3

# 喂给压缩模型的原文，最多带多少字。
# 摘要本身很短，原文太长就是浪费 token —— 取最近这部分的尾部就够。
SOURCE_CHAR_LIMIT = 12000


SUMMARY_PROMPT = """你在帮一个聊天助手整理"这个会话之前聊过什么"。

把下面的旧摘要和最近对话，合并成一段新的摘要。

只保留这几类东西：
- 用户说过的、后面可能还用的信息（名字、职业、正在做的事、偏好、明确的要求）
- 用户提过的具体问题，以及当时给出的结论（比如"问过杭州天气，说周末去"）
- 还没解决、可能还要继续的事

不要写：
- 客套话、语气词、"用户表示满意"这类没信息量的话
- 你自己编的内容
- 密码、身份证号、银行卡号这类敏感信息，一个字都不要留
- **不要罗列聊过的话题**。写"用户问过 X、Y、Z"是废话，要写的是问出了什么结论、
  或者留下了什么还没解决的。纯粹的寒暄和寒暄式的问答一律不要。

宁可写短。一段真正有信息的话，比一段罗列所有话题的长话有用得多。

用第三人称写（"用户……"），一段话，不超过 {limit} 字。
不要加标题、不要分点、不要解释你在做什么。

好摘要的例子（照这个密度写）：
  用户叫张伟，产品经理，在准备考 PMP，关心报名时间（提前两个月）和费用（几千块）。
  他提过想换工作，但还没决定去向，说等考完再考虑。

差摘要的例子（这些都不要）：
  用户先问了 PMP 的事，然后问了天气，又说今天很累，助手都做了回答。
  —— 罗列话题、没有结论、不知道下次还能用什么。

【旧摘要】
{old_summary}

【最近对话】
{lines}

只输出新的摘要。"""


def _format_lines(rows):
    """把消息列表拼成「用户：…… / 助手：……」的文本。"""
    lines = []
    for row in rows:
        who = "用户" if row["role"] == "user" else "助手"
        content = " ".join((row["content"] or "").split())
        lines.append(f"{who}：{content}")
    return "\n".join(lines)


def _clip_tail(text, limit):
    """超长时保留结尾。

    取结尾而不是开头：近期对话比很久以前的话更可能还要用。
    """
    if len(text) <= limit:
        return text
    return "……" + text[-limit:]


def should_compress(session_id, tenant_id, trigger=COMPRESS_TRIGGER):
    """这个会话攒够了没，够就该压一次了；读失败返回 False（不影响正常聊天）。"""
    try:
        memory = get_session_memory(session_id, tenant_id=tenant_id)
        covered = int(memory.get("summary_covers_id") or 0)
        rows = get_messages_after(
            session_id, covered, limit=trigger, tenant_id=tenant_id
        )
        return len(rows) >= trigger
    except Exception as e:
        print(f"[对话记忆] 检查是否需要压缩失败（不影响聊天）：{e}")
        return False


def compress(session_id, tenant_id):
    """把这个会话攒下的对话压进摘要；失败只打印，不影响聊天。

    返回新的摘要（成功）或空字符串（没什么可压 / 失败）。
    """
    try:
        memory = get_session_memory(session_id, tenant_id=tenant_id)
        old_summary = (memory.get("summary") or "").strip()
        covered = int(memory.get("summary_covers_id") or 0)

        rows = get_messages_after(session_id, covered, limit=COMPRESS_TRIGGER, tenant_id=tenant_id)
        if not rows:
            return ""

        lines = _clip_tail(_format_lines(rows), SOURCE_CHAR_LIMIT)

        prompt = (SUMMARY_PROMPT
                  .replace("{limit}", str(SUMMARY_LIMIT))
                  .replace("{old_summary}", old_summary or "（还没有旧摘要）")
                  .replace("{lines}", lines))

        result = get_llm(temperature=SUMMARY_TEMPERATURE).invoke(prompt)
        summary = (result.content or "").strip()[:SUMMARY_LIMIT]

        if not summary:
            print("[对话记忆] 模型没写出摘要，这次跳过")
            return ""

        # 摘要覆盖到这一批的最后一条，下次从这里往后接着读
        new_covers = int(rows[-1]["id"])
        save_session_memory(session_id, summary, new_covers, tenant_id=tenant_id)

        return summary

    except Exception as e:
        print(f"[对话记忆] 压缩失败（不影响聊天）：{e}")
        return ""


def load_summary(session_id, tenant_id):
    """取这个会话的摘要；没有或读失败返回空字符串。"""
    if session_id is None:
        return ""

    try:
        memory = get_session_memory(session_id, tenant_id=tenant_id)
        return (memory.get("summary") or "").strip()
    except Exception as e:
        print(f"[对话记忆] 读取摘要失败：{e}")
        return ""
