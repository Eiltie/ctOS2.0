"""出行的终端入口：跑这个文件就能在终端看出行 Agent 怎么干活。

    python -X utf8 -m cli.trip

能看到的东西：
    [正在查天气…]  模型自己决定调工具了
    [结果] 工具查回来什么
    （然后它自己写话）

输出没有固定结构——它想说什么就说什么。
输入 exit 退出。
"""

import asyncio
import json

from modules.trip.stream import trip_stream
from modules.trip.resume import resume_service
from modules.trip.sse import stream_from_thread

# 数据库里默认租户的 id
TENANT_ID = 435


async def main():
    print("智能出行（输入 exit 退出）")

    # 关键：模型自己说过的话也要留在历史里。
    # 只存用户的话，它就看不出上一轮自己推荐过什么，
    # 用户说"回头我准备一下"它就接不上。
    history: list[tuple[str, str]] = []

    while True:
        try:
            query = input("\n你：").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n再见！")
            break
        if query.lower() in ("exit", "quit", "q", "退出"):
            print("再见！")
            break
        if not query:
            continue

        print()
        reply, thread_id = await _run(
            trip_stream(query, history, tenant_id=TENANT_ID)
        )

        history.append(("user", query))
        if reply:
            history.append(("ai", reply))

        # 停在等人回答了：在终端里模拟一次"点卡片"
        if thread_id:
            answer = _ask_in_terminal()

            if answer is None:
                print("\n（这次先不回答，跳过）\n")
                continue

            print()
            reply, _ = await _run(_resume_events(thread_id, answer))

            if reply:
                history.append(("ai", reply))


async def _resume_events(thread_id, answer):
    """把恢复流程包成和 trip_stream 一样的事件流。"""
    async for event in stream_from_thread(
        resume_service(thread_id, answer, tenant_id=TENANT_ID)
    ):
        yield event


async def _run(events):
    """跑完一段事件流，返回（最终正文, 如果停住了就是线程号）。"""
    reply = ""
    thread_id = ""

    try:
        async for chunk in events:
            text, asked = _show(chunk)

            if text is not None:
                reply = text
            if asked:
                thread_id = asked
    except Exception as e:
        print(f"\n（这次没跑通：{e}）")

    return reply, thread_id


def _ask_in_terminal():
    """终端里模拟卡片：让用户选一项，或者自己打字。

    返回用户给的答案；直接回车表示不回答，返回 None。
    """
    print("\n  ┌─ 需要你拍板 ─────────────────────────")
    print("  │ 直接回车跳过")
    print("  └──────────────────────────────────────")

    try:
        answer = input("  你的回答（或直接回复）：").strip()
    except (EOFError, KeyboardInterrupt):
        return None

    return answer or None


def _show(chunk):
    """把一条 SSE 事件打印成人看得懂的样子。

    返回 (正文, 线程号)：
        正文是 DONE 事件里的最终文本，没有就是 None
        线程号是 ASK 事件里的，没停住就是空字符串
    """
    try:
        event = json.loads(chunk.removeprefix("data: ").strip())
    except Exception:
        return None, ""

    kind = event.get("kind")

    if kind == "TOKEN":
        # 逐字吐的内容，不换行
        print(event.get("text", ""), end="", flush=True)

    elif kind == "DONE":
        # 这一轮说完了，补一个换行分开
        print("\n")
        return event.get("text", ""), ""

    elif kind == "SAY":
        print(f"  {event.get('text', '')}")

    elif kind == "TOOL":
        print(f"  · {event.get('text', '')}")

    elif kind == "TOOL_OK":
        # 工具查回来的东西，截短一点，否则一屏放不下。
        # 成品类工具（比如攻略）后端不发结果，这里就只报一句"好了"
        result = " ".join(str(event.get("result", "")).split())
        if result:
            print(f"    ↳ {result[:160]}{'…' if len(result) > 160 else ''}")
        else:
            print("    ↳ 好了")

    elif kind == "ASK":
        question = event.get("question", "")
        options = event.get("options") or []

        print(f"\n  ⏸ 需要你拍板：{question}")

        for index, option in enumerate(options, 1):
            print(f"     {index}. {option}")

        return None, event.get("thread_id", "")

    elif kind == "ERROR":
        print(f"  （出错了：{event.get('message', '')}）")

    else:
        print(f"  [{kind}]")

    return None, ""


if __name__ == "__main__":
    asyncio.run(main())
