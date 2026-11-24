"""智能出行的工具集：Agent 手上真正能用的东西。

四个工具，全是只读（除了 make_guide 会花一次模型调用）：
    search_spots      搜景点
    get_weather_data  查天气
    get_directions    查两地的路线
    make_guide        拿已知的景点和天气排出一份攻略

设计上的一条规矩：**工具返回给模型看的永远是文字**，不返回结构体。
因为模型只会读文字，而结构体的格式化是工具自己该干的活。

另一条：**哪些数据必须由调用方传入，就写在参数里**。
比如 make_guide 的 spots 和 weather 都是入参，
这样模型必须显式引用它已经查到的数据，编不出没查过的景点。
"""

from datetime import date, timedelta

from langchain_core.tools import tool

from common.llm import get_llm
from tools.search import web_search
from modules.trip.weather import get_weather
from modules.trip.amap import get_directions as _amap_directions

# 搜索景点时一次返回几个。太多用户看不过来，也挤占上下文
SPOTS_SEARCH_COUNT = 6

# make_guide 里排行程用的温度。要稳，不要发挥
GUIDE_TEMPERATURE = 0.3


def _today_text() -> str:
    """今天的日期和星期，给排行程用。"""
    today = date.today()
    return f"{today}（星期{'一二三四五六日'[today.weekday()]}）"


@tool
def search_spots(city: str, preference: str = "") -> str:
    """搜索某个城市的景点推荐。

    Args:
        city: 城市名，例如"厦门""杭州"。要传城市名，不要传外省或模糊的区域名。
        preference: 额外的筛选条件，比如"适合带老人""适合带小孩""想爬山""室内的"。
                    没有特别要求就留空。
    """
    city = (city or "").strip()
    if not city:
        return "没有给出城市名。先问用户想去哪个城市。"

    query = f"{city} 景点推荐 门票 开放时间 是否需要预约 一日游"
    if preference.strip():
        query = f"{city} {preference.strip()} 景点推荐 门票 开放时间"

    raw = web_search.invoke({"query": query})

    return (f"【{city}景点搜索结果】\n{raw}\n\n"
            f"请从上面的结果里挑出 {SPOTS_SEARCH_COUNT} 个左右最合适的，"
            f"说清楚每个是什么、适合什么人去、要不要预约。")


@tool
def get_weather_data(city: str, days: int = 3, start_date: str = "") -> str:
    """查询某个城市未来几天的天气。

    Args:
        city: 城市名，例如"厦门""成都"。要传城市名，不要传景点名。
        days: 查几天，1 到 10 之间。用户说了玩几天就传几天，没说就默认 3。
        start_date: 出发日期，格式 YYYY-MM-DD。用户说了哪天出发就传，没说是空字符串。
    """
    city = (city or "").strip()
    if not city:
        return "没有给出城市名。先问用户想去哪个城市。"

    return get_weather.invoke({
        "city": city,
        "days": days,
        "start_date": start_date or "",
    })


@tool
def get_directions(origin: str, destination: str, city: str = "", mode: str = "driving") -> str:
    """查询两个地点之间的路线、距离和耗时。

    只在用户问了"从哪到哪怎么走""多远""多久"这类问题时才用。
    城际交通、航班、火车不在这个工具的范围里。

    Args:
        origin: 起点地名，尽量具体，例如"厦门北站""鼓浪屿三丘田码头"。
        destination: 终点地名，例如"中山路步行街"。
        city: 两个地点所在的城市，例如"厦门"。用来限定同名地点。
              如果是跨城，传起点所在的城市。
        mode: 出行方式。driving 表示驾车或打车（默认），walking 表示步行。
    """
    origin = (origin or "").strip()
    destination = (destination or "").strip()
    if not origin or not destination:
        return "起点和终点都要有。缺哪个问用户。"

    return _amap_directions.invoke({
        "origin": origin,
        "destination": destination,
        "city": (city or origin).strip(),
        "mode": mode if mode in ("driving", "walking") else "driving",
    })


# make_guide 内部要调一次模型，提示词单独放，不和外层混
GUIDE_PROMPT = """# 角色
你是"CTOS"的行程规划师，擅长把一份确切的景点清单排成松紧合适的逐日行程。

# 任务
根据下面的【景点清单】【天气情况】和【出行信息】，排出一份完整的旅游攻略。

# 排期规则
1. **只用【景点清单】里的景点**，一个都不许新增，也不许重新推荐一遍。
   清单里没有的地方，一律不要写进行程。
2. 天气优先：晴天多云把户外景点排在那天，下雨或高温把室内景点排在那天。
   如果天气数据里某天有雨，当天的行程要躲开纯户外的地方，并在提示里说清楚。
3. **某天天气明显不宜出行时，要在【注意事项】里明说一句**，
   比如"12月1日有中雨，户外行程基本走不了，建议往后挪一天"。
   这是提醒，不需要征求谁同意，写清楚就行。
4. 一天别塞太满：按景点的游览时长估算，一天总游览控制在 6~8 小时，
   并留出吃饭和转场时间。宁可少排一个，也不要赶。
5. 同一天尽量安排位置相近的景点，不要上午在城东、下午跑到城西。
6. 结合同行人：带老人就每天松一些、中午留休息；带小孩就把最吸引孩子的放上午。
7. 景点不够填满每一天时，允许某天写"自由活动"或"机动休息"，不要硬凑。

# 输出格式
直接写内容，不要客套话，不要解释排期思路。结构如下：

Day 1｜日期｜天气概况
  上午：景点名（约 X 小时）
  下午：景点名（约 X 小时）
  晚上：安排
  今日提示：一句话提醒（预约、带伞、避开人流等）

Day 2｜（同上，日期从出发日往后顺推）

【整体建议】
两三句：整体节奏、要提前准备什么、哪天弹性最大。

【注意事项】
分 3~5 条，用"· "开头。写预约、门票、交通卡、避坑这类真正要提前知道的。
不要写两站之间多少公里、坐几路车。

以上信息可能变动，出发前请以景区官方渠道为准。

# 出行信息
- 目的地：{destination}
- 出行天数：{days} 天
- 出发日期：{start_date}（今天是 {today}）

# 景点清单（只能用这些）
{spots}

# 天气情况
{weather}
"""


@tool
def make_guide(spots: str, days: int, destination: str = "", start_date: str = "", weather: str = "") -> str:
    """根据已经查到的景点和天气，生成一份完整的旅游攻略。

    调用前必须先拿到景点清单和天气。如果手上还没有，先用 search_spots 和
    get_weather_data 查，不要凭印象编。

    Args:
        spots: 景点清单，必须是 search_spots 搜到的那份，原样传进来，不要自己编。
        days: 出行天数。
        destination: 目的地城市。
        start_date: 出发日期 YYYY-MM-DD，不知道就留空。
        weather: 天气情况，必须是 get_weather_data 查到的内容，原样传进来。
    """
    spots = (spots or "").strip()
    if not spots:
        return "还没有景点清单。先用 search_spots 搜一下景点，拿到清单后再调这个工具。"

    if not weather.strip():
        weather = "（没有查到天气，按常规节奏排，不要编造天气）"

    start_date = (start_date or "").strip() or str(date.today())

    prompt = (GUIDE_PROMPT
              .replace("{destination}", (destination or "").strip() or "（未指明）")
              .replace("{days}", str(days))
              .replace("{start_date}", start_date)
              .replace("{today}", _today_text())
              .replace("{spots}", spots)
              .replace("{weather}", weather.strip()))

    return get_llm(temperature=GUIDE_TEMPERATURE).invoke(prompt).content.strip()


# 交给 Agent 的全部工具（普通工具，任何场景都能用）
TRIP_TOOLS = [search_spots, get_weather_data, get_directions, make_guide]


# ---------- ask_user：唯一会"停下来"的工具
#
# 它单独放、单独挂，原因有两个：
#   1. 它必须能拿到 interrupt()，而 interrupt() 只有真的在 LangGraph 图里跑才有意义
#   2. 不是每次都要给模型——恢复的时候不能再给，否则模型可能又停下来问一遍


ASK_USER_DESCRIPTION = """停下来，把决定权交给用户。

只在两种情况下用它：
1. 缺了就没法继续做（比如要排攻略但完全不知道去哪个城市）
2. 要做的事影响很大，猜错了代价高（比如改了日期导致整套行程作废、要花钱）

**不要用它来收集普通信息**。用户没说天数、没说偏好，你自己合理猜一个、
在话里说清楚就行，不要为了这个停下来。

调用时给出一句问题，以及 2~4 个可选答案。用户也可以不选，
自己打字说别的——所以选项要写得像人话，不要写成编号。"""


def make_ask_user_tool():
    """造一个 ask_user 工具。每次请求单独造，因为里面要挂 interrupt。

    返回的东西和别的工具一样是个 StructuredTool，可以直接给 bind_tools。
    """
    from langgraph.types import interrupt

    @tool("ask_user", description=ASK_USER_DESCRIPTION)
    def ask_user(question: str, options: list[str]) -> str:
        """停下来问用户一个问题。

        Args:
            question: 要问的话，一句话，说清楚为什么要问。例如
                      "11月28日南宁有雨，你原定这天去户外，要改期吗？"
            options: 供用户挑选的答案，2 到 4 个，写成可以直接选的话。
                     例如 ["推迟到11月29日", "不改，那天就在室内"]。
        """
        question = (question or "").strip()

        if not question:
            return "没有提出具体问题，这次不用问，直接继续。"

        options = [str(item).strip() for item in (options or []) if str(item).strip()]

        # interrupt() 会在这里把图挂起，value 就是外面能看到的"暂停内容"。
        # 恢复时，它的返回值就是外面传回来的那个答案。
        answer = interrupt({
            "question": question,
            "options": options,
        })

        if isinstance(answer, dict):
            answer = answer.get("answer") or answer.get("choice") or ""

        answer = str(answer or "").strip()

        if not answer:
            return "用户没有明确回答。按你觉得最合理的做法继续，并在回复里说明你选了哪个。"

        return f"用户的回答：{answer}"

    return ask_user

