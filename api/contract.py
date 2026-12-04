"""接口契约：后端声明「前端能依赖什么」，通过 GET /contract 暴露。

前后端是靠字符串字段名耦合的（m.content、ev.kind 这些），没有地方声明过。
后端改了字段名，前端要跑到那一步才崩；新增的 SSE 事件前端会静默丢掉。
把约定写成数据放这里，前端就能在构建时校验。

改接口时同步改这个文件，改了这里才算改完。

它只是声明，不是校验器——不检查代码是不是真这么实现，那是测试的事。
它的价值在于有个唯一的地方写明约定。

（这份文件曾经在本机磁盘上缺失、只存在于容器镜像里，导致 /contract 一直 500。
 现在的版本是按当时运行的那份补回来的，标了 [已修正] 的地方和真实代码对齐过。）
"""

# 前端调用、后端提供的全部接口
# 字段名要和代码里的实际实现一致，改代码时必须同步改这里
API = {
    # ---------- 认证 ----------
    "POST /auth/trial": {
        "desc": "创建一个访客账号，页面首次打开时自动调",
        "response": ["token", "user", "is_trial"],
    },
    "POST /auth/login": {
        "desc": "登录",
        "request": ["email", "password"],
        "response": ["token", "user"],
    },
    "POST /auth/register": {
        "desc": "注册",
        "request": ["email", "password", "display_name"],
        "response": ["token", "user"],
    },
    "GET /auth/me": {
        "desc": "查当前登录用户",
        # [已修正] 原声明里有 is_trial，但 api/routes/auth.py 的 me() 只返回这三项。
        #         访客身份靠 user.email 的 @ctos-trial.local 后缀判断。
        "response": ["id", "email", "display_name"],
    },

    # ---------- 闲聊 ----------
    "POST /chat": {
        "desc": "闲聊 / 角色扮演，SSE 事件流",
        "request": ["messages", "session_id", "role_id", "image_ids"],
        # 会话 id 在新会话的第一条 SESSION 事件里；响应头 X-Session-Id 仍然保留一份
        "response_headers": ["X-Session-Id"],
        "content_type": "text/event-stream",
        "notes": "传了 role_id 走角色扮演分支（不带工具，纯文本流）",
    },

    # ---------- 会话 ----------
    "GET /sessions": {
        "desc": "会话列表",
        "response_item": ["id", "title", "created_at", "updated_at", "role_id"],
    },
    "GET /sessions/{id}/messages": {
        "desc": "某个会话的全部消息",
        "response_item": ["role", "content", "images"],
        # role 只能是这两个值
        "enums": {"role": ["user", "assistant"]},
        # images 是图片 id 的数组，取图走 GET /chat/attachment/{image_id}
        "notes": "images 里只有 id，像素内容要另取",
    },
    "DELETE /sessions/{id}": {
        "desc": "删会话",
        "response": ["deleted"],
    },
    "GET /sessions/{id}/memory": {
        "desc": "看这个会话记住了什么（早期对话压缩成的摘要）",
        # summary 为空表示还没压缩过，不是错误
        "response": ["session_id", "summary", "covers_id"],
        "notes": "covers_id 是摘要覆盖到第几条消息，0 表示还没压缩过",
    },
    "DELETE /sessions/{id}/memory": {
        "desc": "清掉这个会话的记忆（消息记录不受影响）",
        "response": ["cleared"],
    },
    "POST /sessions/delete-batch": {
        "desc": "批量删会话",
        "request": ["ids"],
        # deleted 是实际删掉的数量（别人的 / 已删除的不算）
        "response": ["deleted"],
    },

    # ---------- 图片附件 ----------
    "POST /chat/attachment": {
        "desc": "上传图片，返回 image_id",
        "request": ["file(multipart)"],
        "response": ["image_id", "mime", "bytes", "url"],
        # 上限：8 MiB，一次最多 3 张，支持 jpeg/png/gif/webp
    },
    "GET /chat/attachment/{image_id}": {
        "desc": "取图片（需要带 token）",
        "content_type": "image/*",
    },

    # ---------- 角色扮演 ----------
    "GET /roleplay/roles": {
        "desc": "角色列表（预设 + 我的）",
        "response": ["roles"],
        "response_item": ["id", "name", "group", "emoji", "tagline", "opening", "source"],
    },
    "GET /roleplay/roles/{role_id}": {
        "desc": "角色完整档案",
        "response": ["role"],
    },
    "POST /roleplay/roles": {
        "desc": "创建自定义角色",
        "request": [
            "name", "age", "gender", "personality", "deeds",
            "background", "extra", "emoji", "tagline", "speaking", "source",
        ],
        "response": ["role"],
    },
    "DELETE /roleplay/roles/{role_id}": {
        "desc": "删除自定义角色（连同它的聊天和记忆）",
    },
    "POST /roleplay/roles/search": {
        "desc": "AI 帮我查：联网搜资料生成角色草稿（不存库）",
        "request": ["query"],
        "response": ["role", "note"],
    },
    "POST /roleplay/start": {
        "desc": "开始角色聊天",
        "request": ["role_id"],
        "response": ["session_id", "opening", "memory", "role"],
    },
    "GET /roleplay/session/{session_id}": {
        "desc": "查某个会话是哪个角色",
        # [已修正] 原声明漏了 session_id；api/routes/roleplay.py 三个分支都返回它。
        #         role 为 null 表示这是普通闲聊，不是错误。
        "response": ["session_id", "role", "memory"],
    },
    "GET /roleplay/memory/{role_id}": {
        "desc": "查角色记忆",
        "response": ["role_id", "memory"],
    },
    "POST /roleplay/memory/clear": {
        "desc": "清空角色记忆",
        "request": ["role_id"],
    },

    # ---------- 智能出行 ----------
    "POST /trip/chat": {
        "desc": "智能出行唯一入口，SSE 事件流",
        "request": ["query", "history", "chat_id", "image_ids"],
        "content_type": "text/event-stream",
    },
    # Agent 停在 ask_user 等人回答，用户给了答案，接着往下跑。
    # 这是"接着跑一段流"，事件格式和 /trip/chat 完全一致。
    "POST /trip/resume": {
        "desc": "Agent 停下来提问后，带着用户的回答继续",
        "request": ["thread_id", "answer", "chat_id"],
        "content_type": "text/event-stream",
    },
    # 前端刷新后重开提问卡片用：这个线程当时问的是什么。
    "GET /trip/pending/{thread_id}": {
        "desc": "取出这次暂停问的问题和选项",
        "response": ["question", "options"],
    },
    "GET /trip/ping": {
        "desc": "出行模块存活检测（不需要登录）",
        "response": ["ok", "module"],
    },
    "GET /trip/list": {
        "desc": "出行记录列表",
        # [已修正] 原声明漏了 turn_count（db_trip.list_trips 有返回），
        #         前端要用它显示「几轮」。
        "response_item": [
            "id", "title", "created_at", "updated_at", "turn_count", "last_kind",
        ],
        "notes": "last_kind 只代表最后一轮，不代表整个会话",
    },
    "GET /trip/{trip_id}": {
        "desc": "出行记录详情",
        # [已修正] 原声明写的是 {"record": ...}，但 db_trip.get_trip 直接返回
        #         会话本身的字段，外面没有 record 包一层。
        "response": ["id", "title", "created_at", "updated_at", "turns"],
    },
    "DELETE /trip/{trip_id}": {
        "desc": "删一条出行记录",
        "response": ["deleted"],
    },
    "POST /trip/delete-batch": {
        "desc": "批量删出行记录",
        "request": ["ids"],
        "response": ["deleted"],
    },

    # ---------- 客服 ----------
    "POST /customer/chat": {
        "desc": "智能客服，SSE 事件流",
        "request": ["query", "history"],
        "content_type": "text/event-stream",
    },
    "GET /customer/ping": {
        "desc": "客服模块存活检测（不需要登录）",
        "response": ["ok", "module"],
    },

    # ---------- 其他 ----------
    "GET /notice": {
        "desc": "更新公告",
        "response": ["notice"],
    },
    "POST /feedback": {
        "desc": "提交反馈",
        # 可选的 page / rating / content / contact
        "request": ["page", "rating", "content"],
        "response": ["ok"],
    },
    "POST /presence/ping": {
        "desc": "在线心跳",
        "response": ["ok", "updated"],
    },
    "GET /presence/online": {
        "desc": "在线人数",
        "response": ["online", "window_minutes"],
    },
    "GET /health": {
        "desc": "存活检查",
        "response": ["ok", "database", "user"],
    },
}

# SSE 事件类型。
# 前端没处理到的 kind 会被静默忽略——这里列全，前端对不上的要报警告。
#
# 这里只列**现在真的会发出去**的。旧架构（调度器 + 路线/攻略子图）
# 留下过 START 带 mode、STEP 进度条、CHAT、SAVED、IMAGE、
# ASK_PLACE、ASK_SPOTS 这些，那些模块已经删了，事件也不会再发，
# 留着只会让人以为系统还在用那套流程。
SSE_KINDS = {
    # ---------- 对话 ----------
    "SESSION": "这一轮用的会话 id（/chat 的第一条事件）",
    "IMAGE": "生成了一张图，带 image_id（/chat 生图工具产出）",

    # ---------- 智能出行 ----------
    "SAY": "一句进度说明 / 心跳（纯文本，不产生正文）",
    "TOOL": "开始调一个工具，带 name / args / text",
    "TOOL_OK": "工具跑完了，带 name / result（成品类工具 result 为空的）",
    "TOKEN": "正文逐字推送",
    "DONE": "这一轮说完了，带完整 text / thread_id / chat_id",
    "ASK": "Agent 停下来等人回答，带 thread_id / question / options",

    # ---------- 客服 ----------
    "START": "开始（客服流程用）",

    # ---------- 通用 ----------
    "ERROR": "出错，带 message",
}

# 出行里 TOKEN/DONE 的 key。
#
# 现在是 Agent 循环，一轮只有一段正文，不再分「路线四段/攻略四段」，
# 所以这里是空的。保留这个键是为了 /contract 的返回结构不变，
# 前端和脚本不用改。以后真要分段，再往这里加。
SECTION_KEYS = {}

# 每一轮的类型（trip_sessions.turn_kind）。
#
# 三个值都是**写库时合法的**（见 db_trip.ALLOWED_TURN_KINDS），
# 前端回放历史记录时要能认得。
# 新数据只会写 CHAT；ROUTE / TRAVEL 是旧架构留下的，库里还有老记录。
TURN_KINDS = {
    "CHAT": "直接回答",
    "ROUTE": "旧架构：调了路线子图（仅历史数据）",
    "TRAVEL": "旧架构：调了攻略子图（仅历史数据）",
}

# 反馈里允许的值（databases/modules/db_feedback.py 的 VALID_*）
FEEDBACK_RATINGS = ["很满意", "满意", "一般", "不太满意"]
FEEDBACK_PAGES = ["chat", "trip", "customer", "login", ""]

# /chat 返回的图片里，images 数组中每一项的字段
# （目前前端只用到 id）
IMAGE_FIELDS = ["id", "rel_path", "mime", "byte_size"]

# 契约版本：字段或事件有任何变化就改这个日期。
# 前端 check-api-contract 会打印出来，方便确认两边对着的是同一版。
#   2026-12-04 对话加了会话记忆：sessions 表加 summary / summary_covers_id，
#               新增 GET/DELETE /sessions/{id}/memory。
#   2026-11-30 对话改成 Agent + SSE：/chat 从 text/plain 变成 text/event-stream，
#               新增 SESSION / IMAGE 两个事件，删掉正文里的 [IMAGE:id] 标记。
CONTRACT_VERSION = "2026-12-04"


def contract():
    """给 /contract 接口用：整份契约。"""
    return {
        "version": CONTRACT_VERSION,
        "api": API,
        "sse_kinds": SSE_KINDS,
        "section_keys": SECTION_KEYS,
        "turn_kinds": TURN_KINDS,
        "feedback_ratings": FEEDBACK_RATINGS,
        "feedback_pages": FEEDBACK_PAGES,
        "image_fields": IMAGE_FIELDS,
    }


if __name__ == "__main__":
    # 单独跑这个文件 = 打印当前契约，方便人工核对
    import json

    print(json.dumps(contract(), ensure_ascii=False, indent=2))
