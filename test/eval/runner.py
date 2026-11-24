"""跑一道客服题：给问题，拿回答案和中间过程。

为什么不用 HTTP 接口：
    HTTP 那一层只有 SSE 文本，拿不到 hits、not_found、走了哪个节点。
    测评要看的是"它检索到了什么、走的哪条分支"，这些只有直接跑图才看得到。
"""

from langchain_core.messages import AIMessageChunk

from modules.customer.create_graph import INITIAL_STATE, build_graph

# 图只编译一次，跟线上一样
_graph = build_graph()

# 逐字推送的上限，跟 stream.py 保持一致
MAX_TOKENS = 20000


def run_case(query, history=None):
    """跑一道题，返回一个 dict：

        answer      最终回答全文
        branch      走到了哪个终点（greet / refuse / generate）
        hits        检索到的片段（每块带 title / score）
        not_found   是不是因为检索为空而拒答
        search_query  改写后的检索语句
        in_scope    改写节点的范围判断
        error       出错信息；没出错是空字符串
    """
    state = {
        **INITIAL_STATE,
        "user_query": query,
        "history": history or [],
    }

    result = {
        "answer": "",
        "branch": "",
        "hits": [],
        "not_found": False,
        "search_query": "",
        "in_scope": True,
        "error": "",
    }

    try:
        for mode, payload in _graph.stream(state, stream_mode=["updates", "messages"]):
            if mode == "messages":
                continue

            for node_name, update in payload.items():
                if not isinstance(update, dict):
                    continue

                # 终点节点各自填了 answer，用节点名当"走了哪条分支"
                if node_name in ("generate", "refuse", "greet"):
                    result["branch"] = node_name

                if "answer" in update:
                    result["answer"] = update["answer"] or ""

                if "hits" in update:
                    result["hits"] = update["hits"] or []

                if "not_found" in update:
                    result["not_found"] = bool(update["not_found"])

                if "search_query" in update:
                    result["search_query"] = update["search_query"] or ""

                if "in_scope" in update:
                    result["in_scope"] = bool(update["in_scope"])

    except Exception as e:
        result["error"] = f"{type(e).__name__}: {e}"

    return result
