"""出行 Agent 的会话上下文：让"暂停等人拍板"这件事能被认出来、能接着跑。

为什么需要这一层：
    一旦 agent 图带上检查点，它就是"有身份"的——同一个线程号才能接着上次的状态跑。
    而 `interrupt()` 停住之后，图并没有"结束"，它停在半路等一个回答。
    恢复时必须用同一个线程号，把答案喂进去。

这里管三件事：
    1. 给每一轮对话生成线程号，并且能在恢复接口里认出它是谁的
    2. 把"是不是停在等人回答"从 stream 的 chunk 里识别出来
    3. 记住最近一次暂停的具体内容（问题、选项），给恢复接口和前端用

线程号为什么要带租户：
    恢复接口是公开的，如果只认线程号，别人猜到一个号就能接着别人的会话跑。
    带上租户 id 之后，校验一次就挡住了。
"""

import uuid

# 最多记多少条暂停现场。用户打断了不回答的话，那条记录不会有人来清，
# 加个上限防止长跑之后越积越多。超出就丢最旧的——丢掉的那条只是
# 前端刷新后恢复不了卡片，用户重新问一遍即可，不影响正常流程。
MAX_PENDING = 200

# 暂停现场里存最近一次中断的内容，键是线程号。
# 进程重启就丢——但检查点文件还在，用户重新点一次选择就够了。
_pending: dict[str, dict] = {}


def new_thread_id(tenant_id=None) -> str:
    """给这一轮对话生成线程号，租户 id 编进去用于恢复时的校验。"""
    return f"trip-{tenant_id or 0}-{uuid.uuid4().hex}"


def tenant_of_thread(thread_id: str) -> str:
    """从线程号里取出租户 id；格式不对返回空字符串。"""
    parts = (thread_id or "").split("-")

    if len(parts) < 3 or parts[0] != "trip":
        return ""

    return parts[1]


def remember_interrupt(thread_id: str, payload: dict) -> None:
    """记下这次暂停问的是什么，恢复时要用。"""
    if len(_pending) >= MAX_PENDING:
        # dict 保持插入顺序，pop 第一个就是最旧的
        _pending.pop(next(iter(_pending)), None)

    _pending[thread_id] = payload or {}


def take_interrupt(thread_id: str) -> dict:
    """取出这次暂停的内容（不删）。没记录返回空字典。"""
    return _pending.get(thread_id) or {}


def forget_interrupt(thread_id: str) -> None:
    """这一轮跑完了，把暂停记录清掉。"""
    _pending.pop(thread_id, None)


def extract_interrupt(chunk) -> dict | None:
    """从 stream 的一个 chunk 里取出中断信息；不是中断返回 None。

    LangGraph 暂停时，`updates` 模式里会单独出现一条：
        {"__interrupt__": (Interrupt(value=..., id=...),)}
    value 就是我们传给 interrupt() 的东西——在 ask_user 里，
    那个值是一份 {question, options} 的字典。

    注意它不是元组：updates 模式每个 payload 就是那个 dict 本身，
    只有 messages 模式才是 (chunk, meta) 元组。
    """
    if not isinstance(chunk, dict):
        return None

    interrupts = chunk.get("__interrupt__")

    if not interrupts:
        return None

    # 一般只有一个；有多个时，后面那些等这次恢复后再出现
    first = interrupts[0]
    value = getattr(first, "value", None)

    return value if isinstance(value, dict) else {"question": str(value or "")}
