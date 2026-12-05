"""角色联网：判断这句话要不要外部信息，要的话查回来。

## 为什么是"后台注入"而不是"角色自己调工具"

让角色自己调工具，模型一旦开始盘算"我该不该搜"，就已经出戏了——
林黛玉在搜百度，那不是角色扮演。

所以这里做的是：
    用户说话 → 后台判断要不要查 → 查 → 把结果**悄悄塞进**角色的上下文
    → 角色用自己的口吻说出来

角色全程不知道"查"这个动作存在。它只是"恰好知道"。

## 两级判断

第一级（便宜）：这句里有没有可能需要外部信息的信号。
    没有就直接跳过，一次模型都不调。

第二级（一次模型调用）：既要判断"该不该查"，也要判断"该查什么"，
    还要判断"这个角色该不该知道"。
    三件事合成一次，避免来回好几次。

## 知识边界：这条最容易被忽略

不是"能查就查"。角色有知识边界：

    导游角色问"今天故宫开门吗"   → 该知道
    林黛玉问"今天股市怎么样"     → 查了也不该让她知道

一个不知道自己在说什么的角色，比"不知道"更失真。
所以判断结果里带一个 should_know，false 就不注入。
"""

import json

from common.llm import get_llm
from tools.search import web_search

# 判断用什么温度：要稳，不要发挥
DECIDE_TEMPERATURE = 0.1

# 查回来的资料给角色看多少字。太长会盖过角色自己的话
CONTEXT_LIMIT = 700

# 第一级粗筛：句子里有这些信号才值得再问一次模型。
#
# 为什么要粗筛：闲聊里绝大多数话都不需要查（"你好""我好累""哈哈"），
# 每句都问一次模型，延迟翻倍还费钱。
# 这里漏判的代价是"该查的没查"（角色显得不知道），
# 多判的代价是"多一次模型调用"（慢几百毫秒）。所以宁可多判。
_FRESH_HINTS = (
    # 时间
    "今天", "现在", "最近", "这几天", "本周", "这周", "本月", "今年",
    "昨天", "明天", "刚才", "刚刚", "当前", "目前",
    # 会变的东西
    "天气", "气温", "下雨", "下雪", "多少度",
    "新闻", "热搜", "消息", "发布", "出了",
    "价格", "多少钱", "涨", "跌", "股价", "汇率", "行情",
    "比分", "赛果", "赛况",
    "开门", "营业", "开放时间", "门票", "预约",
    "比分", "人口", "统计", "排名",
    # 明确要求查
    "查一下", "查查", "搜一下", "搜搜", "帮我查", "你知道吗",
)


DECIDE_PROMPT = """你在判断：用户问的这句话，要不要联网查一下外部信息，再让角色回答。

角色是：{role_name}
角色设定：{role_desc}

用户这句话：{query}

## 先判断「该不该查」

该查：用户问的是**具体的事实**，而且这个事实**会变**或者**角色不可能知道**：
- 今天的天气、气温
- 最近的新闻、发生了什么事
- 现在多少钱、现在什么价
- 某个地方今天开不开门、要不要预约
- 实时数据：比分、汇率、股价
- 明确的"帮我查一下"

不该查：用户说的这些，**靠角色自己的设定和常识就能答**：
- 情绪、闲聊、吐槽（"我好累""今天真烦"）
- 观点、判断（"你觉得我该去吗"）
- 角色的过往、性格、看法（"你当年怎么怎么样"）
- 创作（"给我讲个故事""想个名字"）
- 常识（"天为什么是蓝的"）
- 寒暄（"你好""在吗""谢谢"）

**拿不准的时候选 false。** 不查最多是角色不知道，查错了会让角色突然变成一本百科。

## 再判断「这个角色该不该知道」

角色有知识边界。有些事查得到，但**不应该让这个角色知道**——
硬塞给它，它就会一本正经地聊一个它根本不该懂的东西，比不知道更失真。

举例：
- 角色是古代人/虚构人物，问现代科技、金融、时事 → 不该知道
- 角色是导游、记者、店主这类现代职业，问实时信息 → 该知道
- 角色会不会用手机、关心不关心这些事，看设定

判断标准：**这件事，这个角色在它的世界里会知道吗？**

## 输出

只输出一行 JSON，不要别的：

{{"search": true 或 false, "query": "搜索关键词", "should_know": true 或 false}}

- search 为 false 时，query 和 should_know 都填 false / 空串
- query 写成一串关键词，不要写成整句话
  例：「北京 今天 天气」「2026年 游戏 销量 排行」
- should_know 为 false 表示：能查到，但别让这个角色知道"""


def looks_like_needs_fresh_info(text: str) -> bool:
    """第一级粗筛：句子里有没有可能需要外部信息的信号。

    只做「值得再问一次模型」的初筛，宁可多判。
    """
    content = (text or "").strip()
    if len(content) < 2:
        return False

    return any(hint in content for hint in _FRESH_HINTS)


def _role_desc(role) -> str:
    """把角色设定压成一句，给判断用。"""
    parts = [
        (role.get("personality") or "").strip(),
        (role.get("background") or "").strip(),
        (role.get("deeds") or "").strip(),
    ]
    desc = "；".join(p for p in parts if p)
    return desc[:200] or "（没有详细设定）"


def decide(query: str, role) -> dict | None:
    """判断要不要查、查什么、角色该不该知道。

    返回：
        None                            不用查
        {"query": ..., "should_know": ...}  要查

    失败按「不用查」处理：联网是锦上添花，不能因为判断失败拖慢或打断对话。
    """
    if not looks_like_needs_fresh_info(query):
        return None

    prompt = (DECIDE_PROMPT
              .replace("{role_name}", role.get("name", "这个角色"))
              .replace("{role_desc}", _role_desc(role))
              .replace("{query}", query))

    try:
        raw = get_llm(temperature=DECIDE_TEMPERATURE).invoke(prompt)
        text = (raw.content or "").strip()
    except Exception as e:
        print(f"[角色联网] 判断失败，按不查处理：{e}")
        return None

    data = _parse_json(text)
    if data is None or not data.get("search"):
        return None

    search_query = str(data.get("query") or "").strip()
    if not search_query:
        return None

    return {
        "query": search_query,
        "should_know": bool(data.get("should_know", True)),
    }


def _parse_json(text: str) -> dict | None:
    """从模型输出里抠出 JSON；前后有多余的话也能处理。"""
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        return None

    try:
        data = json.loads(text[start:end + 1])
    except json.JSONDecodeError:
        return None

    return data if isinstance(data, dict) else None


def fetch(query: str) -> str:
    """查一下，返回给角色看的资料；查不到返回空字符串。

    为什么要处理成「资料」而不是原样给搜索结果：
        搜索结果带标题、来源 URL、"来源：xxx" 这些给模型看细节的东西，
        角色不该看见这些——它看到就不知道该怎么用自己的话说。
    """
    try:
        raw = web_search.invoke({"query": query, "count": 3})
    except Exception as e:
        print(f"[角色联网] 搜索失败：{e}")
        return ""

    text = (raw or "").strip()

    # 搜不到时 web_search 返回的是一句提示，不是资料
    if not text or "没搜到" in text or "没有找到" in text or "没有任何结果" in text:
        return ""

    # 去掉来源那行：角色不该看见 URL
    lines = [line for line in text.splitlines() if not line.startswith("来源：")]

    return "\n".join(lines)[:CONTEXT_LIMIT]


def build_context_block(facts: str) -> str:
    """把查到的资料包成给角色看的一段话。

    写得像「你知道的事」，不像「查到的资料」——
    角色读到"根据搜索"就会开始复述，不能让它那么想。
    """
    return (
        "（下面这些是你知道的、关于外面世界的情况，"
        "用你平时说话的方式讲出来就行，不用提这些是从哪来的）\n"
        f"{facts}"
    )
