"""对话模块的 SSE 打包，以及「同步代码放进工作线程」的小工具。

和 modules/trip/sse.py 形状一样，差别只有心跳文案：
    出行是「仍在处理中，请稍等…」，对话这里用更轻的一句。

为什么不共用 trip 那份：
    出行那份同时还在给 trip 的多个流程用，动它会牵连出行。
    等以后统一 SSE 时再合并（客服那份也一起）。
"""

import asyncio
import json
import threading


def sse(event: dict) -> str:
    """把事件打包成一条 SSE 消息（末尾空行即结束）。"""
    # ensure_ascii=False：中文原样输出，不要转成 \u4f60 这种
    return "data: " + json.dumps(event, ensure_ascii=False) + "\n\n"


def sse_headers() -> dict:
    """SSE 统一响应头。"""
    return {
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no",
    }


# 多久没东西发就往出推一句心跳。
# 生图通常十几秒，这段时间如果不发任何事件，中间的代理 / 浏览器
# 可能认为连接死了；有心跳至少能看出「还在跑」。
HEARTBEAT_SECONDS = 8

HEARTBEAT_TEXT = "还在想，马上就好…"


async def stream_from_thread(worker_generator, heartbeat_seconds=HEARTBEAT_SECONDS):
    """把一个同步生成器放到工作线程里跑，边跑边把 SSE 字符串取回来。"""
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue = asyncio.Queue()
    done = object()

    def worker():
        try:
            for item in worker_generator:
                loop.call_soon_threadsafe(queue.put_nowait, item)
        except Exception as e:
            loop.call_soon_threadsafe(queue.put_nowait, ("error", e))
        finally:
            loop.call_soon_threadsafe(queue.put_nowait, done)

    threading.Thread(target=worker, daemon=True).start()

    while True:
        try:
            item = await asyncio.wait_for(queue.get(), timeout=heartbeat_seconds)
        except asyncio.TimeoutError:
            yield sse({"kind": "SAY", "text": HEARTBEAT_TEXT})
            continue

        if item is done:
            break
        if isinstance(item, tuple) and item and item[0] == "error":
            yield sse({"kind": "ERROR", "message": f"这次没跑通：{item[1]}"})
            continue
        yield item
