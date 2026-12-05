"""角色记忆：把对话整理成「角色自己记得的事」。

和以前的区别：
    以前只压一段 200 字客观摘要（"用户喜欢猫，聊过工作"），
    模型拿到它只能"知道"，演不出来。
    现在拆成三项，都用**角色的口吻**写：
        perception  他对这个用户的看法
        events      他记得发生过的事
        promises    他答应过的事
    一句"这小子有点意思，但太怂"比"用户性格内向"有用得多——
    前者直接能当态度用，后者模型还得翻译一遍。

两层记忆：
    角色级（按角色存）    换会话还认识你，这是角色扮演该有的样子
    会话级（按会话存）    这次聊到哪了，不带到别的会话去
"""

from common.llm import get_llm
from databases.modules.db_roleplay import (
    get_role_messages,
    get_role_state,
    get_session_memory,
    get_session_messages_for_role,
    save_role_state,
    save_session_memory,
)

# 每一项最多留多少字。太长了反而会稀释，角色说话不会引用那么长的东西
FIELD_LIMIT = 150

# 整理记忆要稳，不要发挥
SUMMARY_TEMPERATURE = 0.3

# 喂给整理模型的原文上限。摘要本身很短，原文太长是浪费 token
SOURCE_CHAR_LIMIT = 8000


def format_lines(rows):
    """把消息列表拼成「用户：…… / 角色：……」的文本。"""
    lines = []
    for row in rows:
        who = "用户" if row["role"] == "user" else "角色"
        content = " ".join((row["content"] or "").split())
        lines.append(f"{who}：{content}")
    return "\n".join(lines)


def _clip_tail(text, limit):
    """超长时保留结尾。近期比很久以前更可能还要用。"""
    if len(text) <= limit:
        return text
    return "……" + text[-limit:]


def _clean(value, limit=FIELD_LIMIT):
    """去掉换行、限长。"""
    return " ".join((value or "").split())[:limit]


# 角色级：他对你什么看法、记得什么、答应过什么
ROLE_STATE_PROMPT = """你在帮一个角色整理「他对这个用户的记忆」。

用**角色本人的口吻**写，不要写成客观记录。

【现在的记忆】
看法：{perception}
记得的事：{events}
答应过的事：{promises}

【最近这段对话】
{lines}

请输出三项，每项一到两句话。在旧的基础上**更新**，不是从头重写——
旧记忆里还成立的留着，变了的地方改掉，新出现的重要信息加上。

输出格式（严格按这个，三项都要有）：

看法：
记得的事：
答应过的事：

写作要求：
- **用第一人称或角色口吻**，写"我看这小子……""说好了带他去……"，
  不要写"用户性格内向""角色表示愿意"这种第三方描述
- 「看法」写他对这个人的态度：喜欢、烦、觉得有意思、看不起、心疼……
  有倾向，不要中立
- 「记得的事」写具体发生过的事，不要写"聊过一些话题"这种空话
- 「答应过的事」只写角色真的作出的承诺，没有就写"（没有）"
- 用户的隐私信息不要记：密码、身份证、银行卡、精确住址，一个字都不要留
- 不要编造对话里没出现过的事
- 每一项不超过 60 字"""


# 会话级：这次聊到哪了
SESSION_STATE_PROMPT = """你在帮一个角色整理「这次谈话进行到哪儿了」。

【这个会话之前记的】
{events}

【最近这段对话】
{lines}

用角色口吻写一两句话，说清：这次正在聊什么、聊到哪一步了、有没有没说完的。

要求：
- 第一人称，像"刚才说到我当年那档子事，他还没接"
- 不要重复角色的设定，也不要写用户的基本信息（那些在别处存着）
- 只要一两句，不超过 40 字
- 没有可记的就输出空字符串

只输出这一两句话，不要标题、不要解释。"""


def _parse_role_state(text):
    """从模型输出里拆出三项；格式不对就整体当成「记得的事」。"""
    fields = {"perception": "", "events": "", "promises": ""}
    mapping = {"看法": "perception", "记得的事": "events", "答应过的事": "promises"}

    current = None
    buffer = []

    for line in (text or "").splitlines():
        stripped = line.strip()
        matched = False

        for label, key in mapping.items():
            if stripped.startswith(label):
                if current:
                    fields[current] = _clean(" ".join(buffer))
                current = key
                buffer = [stripped[len(label):].lstrip("：: ")]
                matched = True
                break

        if not matched and current:
            buffer.append(stripped)

    if current:
        fields[current] = _clean(" ".join(buffer))

    # 模型没按格式输出：整段当成「记得的事」，总比丢掉好
    if not any(fields.values()):
        fields["events"] = _clean(" ".join((text or "").split()))

    return fields


def refresh_role_state(tenant_id, role_id, role_name):
    """更新角色对这个用户的记忆；失败只打印，不影响聊天。"""
    try:
        rows = get_role_messages(tenant_id, role_id, limit=24)
        if not rows:
            return

        old = get_role_state(tenant_id, role_id)
        lines = _clip_tail(format_lines(rows), SOURCE_CHAR_LIMIT)

        prompt = (ROLE_STATE_PROMPT
                  .replace("{perception}", old["perception"] or "（还没有）")
                  .replace("{events}", old["events"] or "（还没有）")
                  .replace("{promises}", old["promises"] or "（还没有）")
                  .replace("{lines}", lines))

        result = get_llm(temperature=SUMMARY_TEMPERATURE).invoke(prompt)
        fields = _parse_role_state(result.content or "")

        if not any(fields.values()):
            return

        # 合并而不是覆盖：模型这次没写的项，保留旧的
        merged = {
            "perception": fields["perception"] or old["perception"],
            "events": fields["events"] or old["events"],
            "promises": fields["promises"] or old["promises"],
        }

        save_role_state(
            tenant_id, role_id,
            perception=merged["perception"],
            events=merged["events"],
            promises=merged["promises"],
        )
    except Exception as e:
        print(f"[角色记忆] 更新失败（不影响聊天）：{e}")


def refresh_session_memory(tenant_id, role_id, session_id):
    """更新这个会话「聊到哪了」；失败只打印。"""
    try:
        rows = get_session_messages_for_role(session_id, tenant_id, limit=16)
        if not rows:
            return

        old_events = get_session_memory(session_id, tenant_id)
        lines = _clip_tail(format_lines(rows), SOURCE_CHAR_LIMIT)

        prompt = (SESSION_STATE_PROMPT
                  .replace("{events}", old_events or "（还没有）")
                  .replace("{lines}", lines))

        result = get_llm(temperature=SUMMARY_TEMPERATURE).invoke(prompt)
        text = " ".join((result.content or "").split())[:80]

        if text:
            save_session_memory(session_id, tenant_id, text)
    except Exception as e:
        print(f"[角色记忆] 会话记忆更新失败（不影响聊天）：{e}")


def build_memory_text(tenant_id, role_id, session_id=None):
    """拼出要放进提示词的记忆文本。

    角色级三项 + 会话级一项。没有记忆就返回空字符串。
    """
    parts = []

    state = get_role_state(tenant_id, role_id)
    if state["perception"]:
        parts.append(f"【你对这个人的看法】{state['perception']}")
    if state["events"]:
        parts.append(f"【你记得的事】{state['events']}")
    if state["promises"]:
        parts.append(f"【你答应过的事】{state['promises']}")

    if session_id is not None:
        session_events = get_session_memory(session_id, tenant_id)
        if session_events:
            parts.append(f"【这次聊到哪了】{session_events}")

    # 换行分隔，不用分号：每项内部本来就以句号结尾，再加分号读起来是"。。；"
    return "\n".join(parts)
