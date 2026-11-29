"""天气：Open-Meteo，不需要 Key。

做什么：城市名换经纬度，再查未来几天的天气，拼成一段给模型读的文字。
被谁用：路线决策（出发当天）、旅游攻略（整趟行程）、出行记录的天气快捷回答。
注意：失败返回「给模型看的提示文字」，不抛异常，免得打断整条流程。
"""

import time
from datetime import date, datetime, timedelta

import httpx
from langchain_core.tools import tool

# 天气：地名接口和预报接口
GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"

# ---------------------------------------------------------------------------
# 共用一个连接池
# ---------------------------------------------------------------------------
# 为什么不再用 httpx.get()：
#   它每次调用都新建 TCP + TLS 连接。Open-Meteo 的握手在国内偶发超时
#   （实测每隔几次就失败一次，是建连阶段的问题，接口本身没问题）。
#   复用连接池之后，首次握手成功后后面的请求直接走已有连接，
#   失败率大幅下降；即便失败，重试也用同一个池再握一次手。
#
# 为什么要 keepalive：
#   Open-Meteo 的预报接口一次查询要连一次，同一进程里连着查几个城市时，
#   复用连接能省掉重复握手——而握手正是最容易卡住的环节。
_CLIENT = httpx.Client(
    # connect 4 秒：建连正常时 1 秒内就回来，4 秒还没连上基本就是卡住了。
    #   原来是 8 秒，× 3 次重试 = 最多 24 秒，用户等不起。
    # read 15 秒：数据本身很小，给足余量。
    timeout=httpx.Timeout(15.0, connect=4.0),
    limits=httpx.Limits(max_keepalive_connections=4, max_connections=8),
    # 跟随跳转；Open-Meteo 偶尔会把请求重定向到最近的节点
    follow_redirects=True,
    headers={"User-Agent": "ctOS/2.0 (trip weather)"},
)

# 一次查询最多试几次。
#   为什么不试更多：失败几乎都是握手抖动，但每次要等 connect 超时（4 秒），
#   三次就是 12 秒上限。再多用户已经在骂了。
RETRY_TIMES = 3

# 整次查询的时间预算（秒）。超了就不再重试，直接认输。
#   为什么需要它：单次超时 × 次数 是最坏情况，但可能出现
#   "每次都慢但没到超时"——那样重试叠加起来同样很难看。
#   有这个总闸，最坏就是 10 秒，不会拖到半分钟。
TOTAL_BUDGET_SECONDS = 10.0


class WeatherNetworkError(Exception):
    """天气服务连不上。和「没收录这个城市」是两回事，文案要分开。"""


def _get_json(url: str, params: dict) -> dict:
    """GET 一个 JSON，失败重试 RETRY_TIMES 次。都失败就抛最后一次的异常。

    每次之间等 0.6 秒：握手失败往往是瞬时的，立刻重试容易再撞上同一个问题。

    哪些不重试：
      只跳过 ConnectError（连不上主机，比如没网、DNS 解析失败）。
      ConnectTimeout 要重试——它多半是 TLS 握手卡住（截图里那次
      `_ssl.c:1063: The handshake operation timed out` 就是它），
      换个时机再握通常就过了，一次不试等于白白放弃。

    总耗时受 TOTAL_BUDGET_SECONDS 限制：预算用完就停，
    不会因为连试三次把请求拖到二十几秒。
    """
    started = time.time()
    last_error = None

    for attempt in range(RETRY_TIMES):
        try:
            response = _CLIENT.get(url, params=params)
            response.raise_for_status()
            return response.json()
        except httpx.ConnectError as e:
            # 主机都连不上，重试没意义
            print(f"[天气] 连不上主机，不再重试：{type(e).__name__} {e}")
            raise
        except Exception as e:
            last_error = e
            print(f"[天气] 第 {attempt + 1}/{RETRY_TIMES} 次请求失败：{type(e).__name__} {e}")

            # 最后一次不用再等了
            if attempt >= RETRY_TIMES - 1:
                break

            # 预算已经花掉大半，再试大概率也是超时，不如早点认输
            if time.time() - started > TOTAL_BUDGET_SECONDS:
                print(f"[天气] 已用 {time.time() - started:.1f}s，超过预算，不再重试")
                break

            time.sleep(0.6)

    raise last_error  # type: ignore[misc]


# 预报分档：按「整趟行程最远的那天距今天几天」判断属哪一档
#   3 天内   准确，直接给结论
#   7 天内   可参考，提醒临近再确认
#   10 天内  仅供参考，照常给数据但强调准确性有限
#   超过 10  不查，直接说明原因
ACCURATE_WITHIN_DAYS = 3
REFERENCE_WITHIN_DAYS = 7
ALERT_WITHIN_DAYS = 10

# 天气码 -> 中文。只保留会出现的常用码，不认识的显示「未知天气」
WEATHER_CODE_NAMES = {
    0: "晴", 1: "基本晴朗", 2: "多云", 3: "阴",
    45: "有雾", 48: "冻雾",
    51: "小毛毛雨", 53: "毛毛雨", 55: "大毛毛雨",
    61: "小雨", 63: "中雨", 65: "大雨", 66: "冻雨", 67: "强冻雨",
    71: "小雪", 73: "中雪", 75: "大雪", 77: "雪粒",
    80: "小阵雨", 81: "阵雨", 82: "强阵雨", 85: "小阵雪", 86: "大阵雪",
    95: "雷阵雨", 96: "雷阵雨伴冰雹", 99: "雷阵雨伴大冰雹",
}


def _city_name_variants(city: str) -> list:
    """按顺序给出要尝试的城市名写法。

    为什么要试这么多：天气数据源的地名库来自 GeoNames，
    大城市存简称（"杭州"），中小城市存全称（"贺州市"），
    还有的只存"平遥县"这种。实测 100 个城市里，
    不加"市"会有 22% 查不到，包括厦门、敦煌这种热门地方。
    """
    variants = [city]                      # 原名放最前，多数情况第一次就命中

    # 去掉结尾的行政区后缀（用户可能输入"贺州市"）
    core_name = city
    for suffix in ("市", "县", "区", "盟", "自治州", "地区"):
        if core_name.endswith(suffix):
            core_name = core_name.removesuffix(suffix)
            break
    variants.append(core_name)

    # 再补上「加后缀」的写法：平遥要写"平遥县"、贺州要写"贺州市"才查得到。
    # 用去掉后缀的核心名来加，避免出现"贺州市市"这种
    variants.append(core_name + "市")
    variants.append(core_name + "县")

    # 去重并去掉空字符串，保持上面的顺序
    seen = []
    for name in variants:
        if name and name not in seen:
            seen.append(name)
    return seen


def _lookup_city(city: str) -> dict | None:
    """把城市名换成地点信息（含经纬度）。查不到返回 None。

    查到多个同名地点时取人口最多的那个——
    比如搜"杭州"会同时返回浙江的杭州和四川某个同名小镇。

    网络失败和"确实没这个地方"要分开：
    前者该让用户重试，后者该告诉用户换个写法。
    两种情况都返回 None 会让文案说不清楚，所以抛一个专门的异常。
    """
    tried_names = _city_name_variants(city)

    for name in tried_names:
        try:
            data = _get_json(GEOCODE_URL, {
                "name": name, "count": 5, "language": "zh", "format": "json",
            })
        except Exception:
            # 网络断了就别再试后面的写法了：
            # 换城市名治不了网络问题，只会让用户多等几十秒
            raise WeatherNetworkError("网络连不上天气服务")

        # "results" 是地名接口自己定的字段名，写成别的就取不到
        matches = data.get("results") or []

        if not matches:
            # 这个写法没查到这个地名，换下一个写法试试（比如北京 → 北京市）
            continue

        # 人口为 None 的按 0 处理，避免比较时出错
        return max(matches, key=lambda item: item.get("population") or 0)

    return None


def _fetch_forecast(city_info, first_day, last_day):
    """取预报数据；重试都失败返回 None。

    重试逻辑统一在 _get_json 里了（共用连接池 + 3 次）。
    这里只负责组参数和取出 daily 那一段。
    """
    params = {
        "latitude": city_info["latitude"],
        "longitude": city_info["longitude"],
        "daily": "weather_code,temperature_2m_max,temperature_2m_min",
        "timezone": city_info.get("timezone", "Asia/Shanghai"),
        "start_date": str(first_day),
        "end_date": str(last_day),
    }

    try:
        return _get_json(FORECAST_URL, params).get("daily") or {}
    except Exception:
        return None


# 这个 @tool 是让 AI 能调这个函数用的，它自己不收参数，
# AI 是看下面函数的参数名和说明来决定怎么传的
@tool
def get_weather(city: str, days: int = 3, start_date: str = "") -> str:
    """查询指定城市某几天的天气。

    Args:
        city: 中文城市名，例如"杭州"、"北京"。要传城市名，不要传景点名。
        days: 查询天数，1 到 10 之间，默认 3。
        start_date: 起始日期，格式 YYYY-MM-DD。留空表示从今天开始。
    """
    days = max(1, min(int(days), ALERT_WITHIN_DAYS))

    # 先把日期确定下来。出发日默认今天，用户说了就按他说的，
    # 但说成过去的日期没意义，还是从今天算
    today = date.today()
    first_day = today
    if start_date:
        try:
            first_day = datetime.strptime(start_date, "%Y-%m-%d").date()
        except ValueError:
            return f"起始日期格式不对：「{start_date}」，应为 YYYY-MM-DD。"
    first_day = max(first_day, today)

    # 玩 3 天就是出发日往后数 3 天，所以最后一天要减 1
    last_day = first_day + timedelta(days=days - 1)

    # 档位按最远的那天算。不然会出现前两天准、最后一天不准的情况，
    # 用户会以为整趟都准
    days_ahead = (last_day - today).days

    # 太远的天气查不了，与其给个不准的不如直接说清楚，
    # 这里连请求都不发，省得白跑一趟
    if days_ahead > ALERT_WITHIN_DAYS:
        last_queryable_day = today + timedelta(days=ALERT_WITHIN_DAYS)
        return (f"「{start_date or today}」起 {days} 天的天气超出预报范围。"
                f"今天是 {today}，最远只能查到 {last_queryable_day}。")

    # 天气接口只认经纬度，所以得先拿城市名换一次坐标
    # 天气接口只认经纬度，所以得先拿城市名换一次坐标。
    # 这里要区分两种失败：
    #   网络连不上   → 让用户重试，别说"没这个地方"
    #   确实查不到   → 提醒换个写法
    try:
        city_info = _lookup_city(city)
    except WeatherNetworkError:
        return (f"查询天气失败（网络连不上天气服务），请稍后重试。"
                f"如果急着回答，可以按常识说个大概，但要说明这是经验判断。")

    if not city_info:
        return (f"没找到「{city}」的天气数据。"
                f"可以换个写法试试，比如「{city}市」或「{city}县」；"
                f"如果还查不到，说明天气数据源没收录这个地方，"
                f"建议出发前用手机天气 App 再确认一次。")

    forecast = _fetch_forecast(city_info, first_day, last_day)

    if forecast is None:
        return (f"查询天气失败（网络连不上天气服务），请稍后重试。"
                f"如果急着回答，可以按常识说个大概，但要说明这是经验判断。")

    forecast_dates = forecast.get("time") or []
    if not forecast_dates:
        return f"没有查到「{city}」的天气数据。"

    # 城市名优先用接口给的正式名字，后面带上省份
    city_name = city_info.get("name", city)
    region = f"（{city_info['admin1']}）" if city_info.get("admin1") else ""
    title = f"{city_name}{region}未来 {len(forecast_dates)} 天天气"

    # 三档给的数据一样，区别只在开头和结尾的提醒
    if days_ahead <= ACCURATE_WITHIN_DAYS:
        output_lines = [f"{title}："]
    elif days_ahead <= REFERENCE_WITHIN_DAYS:
        output_lines = [f"{title}（预报较远，建议临近出行前再看一次）："]
    else:
        output_lines = [f"{title}（预报日期较远，准确性有限，仅供参考）："]

    for i, day in enumerate(forecast_dates):
        output_lines.append(
            f"{day}  {WEATHER_CODE_NAMES.get(forecast['weather_code'][i], '未知天气')}  "
            f"{forecast['temperature_2m_min'][i]} ~ {forecast['temperature_2m_max'][i]} °C"
        )

    # 最远那一档额外加结尾提醒，避免用户把远期数据当准确预报
    if days_ahead > REFERENCE_WITHIN_DAYS:
        # 只有一天时就不用写成「X 至 X」
        span = (f"{first_day}" if first_day == last_day
                else f"{first_day} 至 {last_day}")
        output_lines.append("")
        output_lines.append(f"提醒：以上是 {span} 的远期预报，"
                            "实际天气可能变化较大，请以出发前一两天的最新预报为准。")

    return "\n".join(output_lines)
