"""角色的当下心情：决定它这会儿配不配合。

## 为什么需要这个

前面几步给了角色能力（记得住、查得到），但**能力不等于人会耍性子**。
一个随时都愿意好好说话的角色，再准也是助手的底子。

真人是有状态的：
    心情好的时候什么都愿意说，甚至主动聊；
    烦躁的时候问十句回一句，回了也不耐烦。

有了心情，「知道但不好好说」才有依据 ——
不是随机糊弄，而是**他这会儿就这态度**。

## 为什么用一句人话，不用数值

和记忆那边同一个理由：模型拿到 `耐心: 30` 不知道该怎么说话，
拿到「我正烦着呢」能直接演出来。

## 心情怎么变

聊几轮抽一次：让模型看最近的对话，判断角色现在什么状态。
抽得不能太频（每轮都抽太贵），也不能太稀（心情感知不到变化）。
"""

import random

from common.llm import get_llm
from databases.modules.db_roleplay import (
    get_role_mood,
    get_session_messages_for_role,
    save_role_mood,
)

# 抽心情用的温度。要有点随机性，别每次都是同一个心情
MOOD_TEMPERATURE = 0.6

# 心情最多多少字。要能塞进提示词，又不至于喧宾夺主
MOOD_LIMIT = 60

# 每聊几轮重新抽一次心情
MOOD_REFRESH_ROUNDS = 3


# 给角色的「可参考的心情池」。
#
# 为什么要给池子而不是让它自由发挥：
#   自由发挥容易每次都是"平静"或"有点好奇"，没法形成有起伏的状态。
#   给个池子它才敢选"烦"、"没劲"、"急躁"这些真正影响说话的状态。
MOOD_OPTIONS = [
    "心里正烦，不想多说话",
    "没什么精神，懒得应付",
    "心情不错，愿意多说两句",
    "有点不耐烦，被问烦了",
    "兴致来了，想聊点自己的事",
    "心不在焉，正想着别的事",
    "有点戒备，不太信任眼前这人",
    "觉得对方有点意思，愿意逗一逗",
    "累了，想赶紧结束这场对话",
    "被戳到了什么，有点上头",
]


MOOD_PROMPT = """你在判断：此刻这个角色是什么心情。

角色：{role_name}
角色性格：{personality}

最近这段对话：
{lines}

从下面这些里选一个最贴合的（也可以自己写一个更贴的，一两句话）：

{options}

要求：
- **结合刚才聊的内容判断**。对方要是刚说了冒犯的话，心情就该是差的；
  要是聊到了角色在意的事，心情可以是好的或者上头的。
- 写得像人话，别写成分析报告。例："正烦着呢，不想搭理他"。
- 不超过 30 字。
- 只输出这一句，不要解释、不要编号。"""


def _format_lines(rows, limit=10):
    lines = []
    for row in rows[-limit:]:
        who = "用户" if row["role"] == "user" else "角色"
        content = " ".join((row["content"] or "").split())[:80]
        lines.append(f"{who}：{content}")
    return "\n".join(lines)


def refresh_mood(tenant_id, role_id, role_name, session_id):
    """重新判断角色此刻的心情；失败只打印，不影响聊天。"""
    try:
        rows = get_session_messages_for_role(session_id, tenant_id, limit=12)
        if not rows:
            return

        old = get_role_mood(tenant_id, role_id)

        prompt = (MOOD_PROMPT
                  .replace("{role_name}", role_name)
                  .replace("{personality}", "（没有设定）")
                  .replace("{lines}", _format_lines(rows))
                  .replace("{options}", "\n".join(f"- {m}" for m in MOOD_OPTIONS)))

        result = get_llm(temperature=MOOD_TEMPERATURE).invoke(prompt)
        mood = " ".join((result.content or "").split()).strip("「」\"'。 ")

        if not mood or len(mood) < 2:
            return

        # 和上次一样就不写库，省一次 UPDATE
        if mood != old:
            save_role_mood(tenant_id, role_id, mood[:MOOD_LIMIT])

    except Exception as e:
        print(f"[角色心情] 更新失败（不影响聊天）：{e}")


def build_mood_text(mood: str) -> str:
    """把心情拼进提示词的片段；没有心情返回空字符串。"""
    mood = (mood or "").strip()
    if not mood:
        return ""

    return (
        f"【你现在的心情】{mood}\n"
        "这个心情会直接影响你怎么说话：烦的时候可能不想好好答，"
        "高兴的时候愿意多说。**不用刻意表现出来**，让它自然地影响语气和长短就行。"
    )


def pick_mood(role_name: str, personality: str = "") -> str:
    """抽一个初始心情（第一次聊时用，还没有历史可参考）。"""
    # 大部分时候平静，偶尔带点情绪——人不会一上来就很激动
    if random.random() < 0.5:
        return ""

    return random.choice(MOOD_OPTIONS)
