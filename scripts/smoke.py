"""精简前后的冒烟检查：确认没删坏东西。

跑法：
    venv\\Scripts\\python.exe -X utf8 -m scripts.smoke

它做三件事：
    1. 把每个模块 import 一遍，看有没有断引用
    2. 把 API 路由表列出来，看接口有没有少
    3. 不联网地检查几个纯函数的结果（地点打分、SSE 打包、工具清单）

不检查模型输出（那要看运气），只检查"结构还在不在"。
改动前后各跑一次，diff 一下就够了。
"""

import importlib
import sys

# 需要能起来的模块。删东西之后这个清单要跟着更新
MODULES = [
    "api.main",
    "api.deps",
    "api.security",
    "api.routes.trip",
    "api.routes.chat",
    "api.routes.guide",
    "api.routes.roleplay",
    "api.routes.customer",
    "api.routes.sessions",
    "api.routes.system",
    "api.routes.auth",
    "api.routes.trial",
    "api.routes.feedback",
    "api.routes.presence",
    "common.llm",
    "common.main",
    "modules.chat.stream",
    "modules.chat.sessions",
    "modules.chat.attachments",
    "modules.chat.roleplay.stream",
    "modules.trip.stream",
    "modules.trip.agent",
    "modules.trip.resume",
    "modules.trip.session",
    "modules.trip.tools",
    "modules.trip.create_graph",
    "modules.trip.node",
    "modules.trip.prompts",
    "modules.trip.state",
    "modules.trip.amap",
    "modules.trip.weather",
    "modules.trip.sse",
    "modules.trip.checkpoints",
    "modules.customer.stream",
    "databases.conn",
    "databases.modules.db_trip",
    "databases.modules.db_chat",
    "databases.modules.db_roleplay",
    "databases.modules.db_auth",
    "databases.modules.db_feedback",
    "tools.search",
    "tools.imagesproduct",
]

# 这些是已经没人调用的旧实现，允许不存在
OPTIONAL_MODULES = [
    "modules.trip.route.stream",
    "modules.trip.guide.stream",
    "cli.route",
    "cli.guide",
]


def check_imports():
    print("== 模块导入 ==")
    failed = 0

    for name in MODULES:
        try:
            importlib.import_module(name)
            print(f"  ok   {name}")
        except Exception as e:
            failed += 1
            print(f"  FAIL {name}: {type(e).__name__}: {e}")

    print("  -- 可选（没人用的旧实现）")
    for name in OPTIONAL_MODULES:
        try:
            importlib.import_module(name)
            print(f"  ok   {name}")
        except Exception as e:
            print(f"  缺失 {name}: {type(e).__name__}")

    return failed


def check_routes():
    print("\n== API 路由 ==")

    from api.main import app

    # 用 openapi() 拿，不看 app.routes：
    # 新版 FastAPI 把 include_router 的注册包成 _IncludedRouter，
    # 直接遍历 app.routes 拿不到子路由的 path / methods。
    paths = app.openapi().get("paths") or {}

    routes = sorted(
        f"{method.upper():6s} {path}"
        for path, ops in paths.items()
        for method in ops
    )

    for line in routes:
        print(f"  {line}")

    return len(routes)


def check_pure():
    """不联网的纯函数检查。"""
    print("\n== 纯函数 ==")

    failures = 0

    try:
        from modules.trip.sse import sse

        out = sse({"kind": "TOKEN", "text": "中文"})
        assert out.startswith("data: "), out
        assert "中文" in out, out
        print("  ok   sse 打包（中文不转义）")
    except Exception as e:
        failures += 1
        print(f"  FAIL sse: {e}")

    try:
        from modules.trip.amap import _place_score

        # 地铁站应该比景区扣分多
        station = _place_score("青秀山", {"level": "公交地铁站点",
                                          "formatted_address": "青秀区青秀山(地铁站)"})
        scenic = _place_score("青秀山", {"level": "兴趣点",
                                         "formatted_address": "青秀区凤岭南路6-6号"})
        assert scenic > station, f"景区 {scenic} 应该高于地铁站 {station}"
        print(f"  ok   地点打分（景区 {scenic} > 地铁站 {station}）")
    except Exception as e:
        failures += 1
        print(f"  FAIL 地点打分: {e}")

    try:
        from modules.trip.tools import TRIP_TOOLS

        names = [tool.name for tool in TRIP_TOOLS]
        expected = ["search_spots", "get_weather_data", "get_directions", "make_guide"]
        assert names == expected, f"{names} != {expected}"
        print(f"  ok   工具清单 {names}")
    except Exception as e:
        failures += 1
        print(f"  FAIL 工具清单: {e}")

    try:
        from modules.trip.session import new_thread_id, tenant_of_thread

        tid = new_thread_id(435)
        assert tenant_of_thread(tid) == "435", tid
        print(f"  ok   线程号租户解析（{tid[:20]}…）")
    except Exception as e:
        failures += 1
        print(f"  FAIL 线程号: {e}")

    try:
        from modules.trip.amap import _name_matches

        # 高德会把乱码名模糊匹配到真实乡镇，必须挡住
        assert _name_matches("青秀山", "青秀区青秀山(地铁站)") is True
        assert _name_matches("南宁动物园", "西乡塘区南宁动物园") is True
        assert _name_matches("不存在的地方xyz", "上林县西燕镇") is False
        assert _name_matches("大雁塔", "上林县西燕镇") is False
        print("  ok   地名匹配（乱码名不会被模糊匹配到别处）")
    except Exception as e:
        failures += 1
        print(f"  FAIL 地名匹配: {e}")

    try:
        from modules.trip.agent import build_messages

        msgs = build_messages("这一句", [["user", "上一句"], ["ai", "我回过的话"]])
        kinds = [m.type for m in msgs]
        assert kinds == ["human", "ai", "human"], kinds
        print(f"  ok   历史消息装填 {kinds}")
    except Exception as e:
        failures += 1
        print(f"  FAIL 历史消息: {e}")

    return failures


def main():
    failed_imports = check_imports()
    route_count = check_routes()
    failed_pure = check_pure()

    print("\n== 汇总 ==")
    print(f"  导入失败: {failed_imports}")
    print(f"  路由数量: {route_count}")
    print(f"  纯函数失败: {failed_pure}")

    return 1 if (failed_imports or failed_pure) else 0


if __name__ == "__main__":
    sys.exit(main())
