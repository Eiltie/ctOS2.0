"""高德地图：把地名换成坐标，查两个地方之间的路线。

只负责查数据、整理成给模型看的文字。哪里值得推荐、怎么说给用户，
是 Agent 自己的事，这里不调模型。查不到返回说明文字，不抛异常。

对外只暴露一个东西：get_directions（@tool）。
"""

import os

import httpx
from langchain_core.tools import tool

# 只为了触发 .env 加载（common.llm 在 import 时会读一次配置）。
# 下面 AMAP_KEY 在模块顶层读取，必须保证在这之前 .env 已经加载好。
import common.llm  # noqa: F401

# 高德地图的 Key 和接口地址
AMAP_KEY = os.getenv("AMAP_KEY")

AMAP_GEOCODE_URL = "https://restapi.amap.com/v3/geocode/geo"

# 兴趣点搜索。地理编码查不到"景区本体"时用它兜底：
# 高德的地理编码库里，有些名字只收录了它的附属点（比如"青秀山"只有"青秀山(地铁站)"），
# 真景区得用 POI 搜索才找得到。
AMAP_PLACE_URL = "https://restapi.amap.com/v3/place/text"

# v3 的路线接口（只给 get_directions 用）
AMAP_DIRECTION_URL = {
    "driving": "https://restapi.amap.com/v3/direction/driving",
    "walking": "https://restapi.amap.com/v3/direction/walking",
}


# ---------- 基础：取值和换算

def _text(value):
    """高德有的字段会返回空列表，统一转成字符串，后面拼字符串才不会出错。"""
    if isinstance(value, str):
        return value
    return ""








def _get_json(url, params):
    """请求高德接口，失败时打印原因并返回空字典。"""
    try:
        response = httpx.get(url, params=params, timeout=20)
        return response.json()
    except Exception as e:
        print(f"[路线] 请求高德失败：{e}")
        return {}


# ---------- 地名 -> 坐标

def _city_matches(result_city, wanted_city):
    """判断高德返回的城市是不是用户说的那个城市。"""
    if not wanted_city:
        return True

    result_name = result_city.replace("市", "")
    wanted_name = wanted_city.replace("市", "")
    if not result_name:
        return True

    return wanted_name in result_name or result_name in wanted_name


def drop_city_prefix(place_name, city):
    """去掉地名前面的城市，例如「北京故宫」→「故宫」。"""
    if not place_name:
        return ""

    city_name = (city or "").replace("市", "").strip()
    if not city_name:
        return ""

    for prefix in (city_name + "市", city_name):
        if place_name.startswith(prefix) and len(place_name) > len(prefix):
            return place_name[len(prefix):].strip()

    return ""


def _address_is_specific(address):
    """地址是否已经具体到"区/路/门牌"这一级。

    为什么要看地址而不只看 level：
      高德对很多具体的地方（园区、商圈、楼宇）根本不返回 level，
      比如"南山科技园"地址是"广东省深圳市南山区科技园"、level 却是空。
      以前把"没有 level"当成"认不准"，结果查得准的地方也一直被追问。
    """
    if not address:
        return False

    # 停在省/市级（没有"区/县/路/街/号/村"这类更细的标识）才算笼统
    specific_marks = ("区", "县", "路", "街", "道", "号", "村", "镇", "园", "大厦",
                      "广场", "中心", "公园", "机场", "车站", "站")
    return any(mark in address for mark in specific_marks)


def _to_place(name, place, wanted_city):
    """把高德返回的一条结果整理成地点字典。"""
    location = _text(place.get("location"))
    level = _text(place.get("level"))
    result_city = _text(place.get("city"))
    address = _text(place.get("formatted_address")) or _text(place.get("district"))

    # 判"太笼统"的标准，按可信度从高到低：
    #   1. level 明确是村庄/城市/省份/国家 → 笼统
    #   2. level 是"门牌号/兴趣点/单元/楼"这类 → 具体
    #   3. 没有 level（高德对很多园区、商圈就是不给）→ 看地址够不够具体
    if level in ("村庄", "城市", "省份", "国家", "省", "市"):
        too_vague = True
    elif level in ("门牌号", "兴趣点", "单元", "楼", "公交站", "地铁站", "商厦", "楼宇"):
        too_vague = False
    else:
        too_vague = not _address_is_specific(address)

    return {
        "name": name,
        "address": address,
        "location": location,
        "city": result_city,
        "province": _text(place.get("province")),
        "adcode": _text(place.get("adcode")),
        "level": level,
        "too_vague": too_vague,
        "different_city": bool(wanted_city and not _city_matches(result_city, wanted_city)),
    }


def _name_matches(place_name, address):
    """用户说的名字，在高德返回的地址里找得到吗？

    为什么要这个检查：
        高德的模糊匹配很激进。用户说"不存在的地方xyz"，它不会说没找到，
        而是返回一个真实存在的乡镇（比如"上林县西燕镇"），
        然后算出 132 公里的路线——看起来有模有样，其实完全是错的地方。

        判据：用户输入里的**汉字**，至少有一个出现在地址里。
        整串都是字母数字（比如"xyz"）时，只能靠地址里有没有原串来判断。

    例子：
        "青秀山"  → "...青秀区青秀山(地铁站)"    有"青秀山" → 匹配
        "南宁动物园" → "...西乡塘区南宁动物园"     有"南宁动物园" → 匹配
        "不存在的地方xyz" → "...上林县西燕镇"     一个汉字都对不上 → 不匹配
    """
    if not place_name:
        return False

    address = address or ""

    if place_name in address:
        return True

    # 逐字检查：用户输入里的汉字，有没有在地址里出现过
    chinese = [ch for ch in place_name if "\u4e00" <= ch <= "\u9fff"]

    if not chinese:
        # 全是字母数字，只能靠整串匹配，前面已经试过了
        return False

    # 至少要有三分之一的字对得上，才算"说的是同一个地方附近"
    hit = sum(1 for ch in chinese if ch in address)

    return hit >= max(1, len(chinese) / 3)


def _place_score(place_name, place):
    """给一个候选地点打分，分高的优先。

    为什么需要这个：
        高德对"青秀山"会同时返回"青秀山"和"青秀山(地铁站)"，
        而且地铁站常常排在前面。取第一个就会出现
        "从南宁东站到青秀山"算出 19 分钟——那是到地铁站的时间，
        用户要的是景区。

    打分规则（分高的赢）：
        - 级别是站点类（地铁站、公交站）扣分——用户说"青秀山"指的是景区
        - 地址里带括号后缀（"XX(地铁站)"）扣分
        - 正式地址以用户输入开头，加分
    """
    score = 0

    formatted = (_text(place.get("formatted_address"))
                 or _text(place.get("district"))
                 or "")
    level = _text(place.get("level"))

    # 高德对"青秀山(地铁站)"给的 level 是"公交地铁站点"，不是"地铁站"
    if "地铁" in level or "公交" in level or "站" in level:
        score -= 4

    if "(" in formatted or "（" in formatted:
        score -= 2

    if place_name and formatted.startswith(place_name):
        score += 1

    return score


def _looks_like_attachment(address):
    """这个地理编码结果是不是"某东西的附属点"（地铁站、停车场、某号门）。

    高德给的地址像下面这样就是：
        广西壮族自治区南宁市青秀区青秀山(地铁站)
        广东省深圳市南山区深圳湾公园(2号门)
    """
    address = address or ""
    return "(" in address or "（" in address


def search_place_poi(place_name, city=""):
    """用兴趣点搜索找一个真实地点，返回地点字典；查不到返回 None。

    和 find_place 的区别：find_place 走地理编码，快速但有时只给附属点；
    这里走 POI 搜索，能拿到景区、公园、动物园这类主体。
    """
    if not place_name or not AMAP_KEY:
        return None

    response = _get_json(AMAP_PLACE_URL, {
        "keywords": place_name,
        "city": city or "",
        "citylimit": "true" if city else "false",
        "offset": 10,
        "page": 1,
        "key": AMAP_KEY,
    })

    if response.get("status") != "1":
        return None

    for poi in response.get("pois") or []:
        location = _text(poi.get("location"))
        if not location:
            continue

        name = _text(poi.get("name"))
        district = _text(poi.get("adname"))
        address = _text(poi.get("address")) or district
        full = f"{_text(poi.get('cityname'))}{district}{address}"

        # 名字带括号的（"青秀山地铁站"这种）跳过，要的是本体
        if "站" in name and place_name not in name:
            continue

        # 和地理编码那边一个道理：搜出来的东西名字对不上就别用
        if not _name_matches(place_name, full):
            continue

        return {
            "name": place_name,
            "address": full,
            "location": location,
            "city": _text(poi.get("cityname")),
            "province": _text(poi.get("pname")),
            "adcode": _text(poi.get("adcode")),
            "level": _text(poi.get("typecode")),
            "too_vague": False,
            "different_city": bool(city and not _city_matches(
                _text(poi.get("cityname")) or district, city)),
        }

    return None




def find_place(place_name, city="", allow_nationwide=False):
    """把地名换成经纬度和地址；查不到返回 None。

    参数说明：
        city             用户说的城市，用来防止同名地点跑到别的城市
        allow_nationwide 查不到时要不要全国范围再找一次。
                         起点可以打开（可能从外地过来），终点不要打开，
                         否则"平湖秋月"这种名字会被匹配到外省。
    """
    if not place_name:
        return None

    if not AMAP_KEY:
        print("[路线] 没有配置 AMAP_KEY，查不了地点")
        return None

    city_list = [city] if city else [""]
    if city and allow_nationwide:
        city_list.append("")

    for try_city in city_list:
        response = _get_json(AMAP_GEOCODE_URL, {
            "address": place_name,
            "city": try_city,
            "key": AMAP_KEY,
        })

        if response.get("status") != "1":
            continue

        places = response.get("geocodes") or []

        # 先把这一批都整理出来，再按分数挑最好的那个，
        # 不要拿到第一个就返回（第一个常常是地铁站这类附属点）
        candidates = []
        for place in places:
            location = _text(place.get("location"))
            if not location:
                continue

            result = _to_place(place_name, place, city)

            # 带城市查的那一轮，城市对不上就跳过；
            # 全国兜底那一轮（try_city 为空）才允许跨城
            if city and try_city and result["different_city"]:
                continue

            # 名字对不上就丢掉：高德会把乱码名模糊匹配到某个真实的乡镇，
            # 算出来的路线完全是另一个地方，比"查不到"更糟
            if not _name_matches(place_name, result.get("address")):
                continue

            result["_score"] = _place_score(place_name, place)
            candidates.append(result)

        if not candidates:
            continue

        # 分高的优先；同分保持高德原来的顺序
        candidates.sort(key=lambda item: item["_score"], reverse=True)
        result = candidates[0]
        result.pop("_score", None)

        # 只匹配到附属点（"青秀山"匹配成"青秀山(地铁站)"）时，
        # 用 POI 搜索再找一次本体。用户说去青秀山是去景区，不是去地铁站。
        if _looks_like_attachment(result.get("address")):
            poi = search_place_poi(place_name, try_city)
            if poi is not None:
                poi["asked_name"] = place_name
                return poi

        # 「北京故宫」高德会解析成整个北京市，太笼统。
        # 去掉城市前缀再查一次，拿更具体的地点。
        if result["too_vague"]:
            shorter = drop_city_prefix(place_name, city)
            if shorter and shorter != place_name:
                better = find_place(shorter, city, allow_nationwide=False)
                if better is not None and not better["too_vague"]:
                    better["asked_name"] = place_name
                    return better

        return result

    return None








# ---------- 给模型用的单段路线工具（返回文字）

def _geocode(address: str, city: str) -> tuple[str, str]:
    """地名转经纬度，返回（经纬度, 完整地址）；查不到抛 ValueError。

    走 find_place，不走裸的地理编码接口：
    find_place 会在一堆候选里挑最像本体的那个，
    还能在只匹配到附属点（"青秀山(地铁站)"）时用 POI 搜索找回景区。
    """
    found = find_place(address, city)

    if found is None:
        raise ValueError(
            f"查询「{address}」没能拿到结果。"
            f"请先换个更具体的名字重试一次；如果还是同样的错误，"
            f"说明地图服务暂时不可用，不要再试了，直接按常识估算并标注（估算）。"
        )

    return found["location"], found.get("address") or ""


# @tool 同上。mode 默认开车，不传就是驾车
@tool
def get_directions(origin: str, destination: str, city: str, mode: str = "driving") -> str:
    """查询两个地点之间的路线、距离和耗时。

    Args:
        origin: 起点地名，尽量具体，例如"西湖断桥"、"灵隐寺"。
        destination: 终点地名，例如"河坊街"。
        city: 所在城市，例如"杭州"。用来限定同名地点。
        mode: 出行方式，driving 表示驾车/打车（默认），walking 表示步行。
    """
    if not AMAP_KEY:
        return "没有配置 AMAP_KEY，请检查项目根目录的 .env 文件。"

    if mode not in AMAP_DIRECTION_URL:
        # 不支持的方式回退驾车，别让流程中断
        mode = "driving"

    try:
        o, o_addr = _geocode(origin, city)
        d, d_addr = _geocode(destination, city)

        # 起终点这里要传经纬度，不能传地名。三个参数都得给
        r = httpx.get(AMAP_DIRECTION_URL[mode], timeout=15, params={
            "origin": o, "destination": d, "key": AMAP_KEY,
        }).json()
        if r.get("status") != "1":
            return (f"这一段路线没算出来（{r.get('info')}）。"
                    f"别重试了，按常识估算这一段并标注（估算）。")

        paths = (r.get("route") or {}).get("paths") or []
        if not paths:
            return (f"没有查到「{origin}」到「{destination}」的路线，"
                    f"请按常识估算这一段并标注（估算）。")

        path = paths[0]
    except ValueError as e:
        return str(e)
    except Exception as e:
        return (f"这个查询没成功（{e}）。可以换个名字再试一次；"
                f"再失败就按常识估算并标注（估算）。")

    distance_km = int(path["distance"]) / 1000
    minutes = int(path["duration"]) // 60
    label = "驾车/打车" if mode == "driving" else "步行"

    # 带上起终点匹配到的真实地址，路线 Agent 靠它判断高德有没有认错地方
    return (f"【路线】{origin} → {destination}（{label}）\n"
            f"起点匹配：{o_addr}\n"
            f"终点匹配：{d_addr}\n"
            f"距离：{distance_km:.1f} 公里\n"
            f"耗时：约 {minutes} 分钟")
