"""数据库维护：看账号、清测试账号、翻看具体聊天。

用法：
    python -X utf8 -m databases.tools.accounts                    看所有账号
    python -X utf8 -m databases.tools.accounts clean              删临时/测试账号（先列清单，要输入 yes 确认）
    python -X utf8 -m databases.tools.accounts clean -y           同上，不问直接删
    python -X utf8 -m databases.tools.accounts clean keep 3,5     清理时跳过清单第 3、5 项

    python -X utf8 -m databases.tools.accounts chats              看最近的聊天会话
    python -X utf8 -m databases.tools.accounts chat 12            看某个会话的完整对话
    python -X utf8 -m databases.tools.accounts trips             看最近的出行会话
    python -X utf8 -m databases.tools.accounts trip 8             看某个出行会话的完整内容
    python -X utf8 -m databases.tools.accounts search 端口        在所有消息里搜关键词
    python -X utf8 -m databases.tools.accounts stats             各表行数

什么算临时/测试账号：
    邮箱是 trial_xxx@ctos-trial.local   → 点一下"试用"就建的访客
    邮箱以 @test.local 结尾             → 压测或调试留下的
    邮箱以 @example.com 结尾            → 手工测试常用
    其余的一律当真实账号，clean 不会碰。

为什么删账号要删一堆表：
    所有业务表都挂在 tenants.id 上。只删 tenants 会被外键挡住，
    所以按依赖顺序先把业务数据清掉，再删 users 和 tenants。
    整个删除在一个事务里，失败就整体回滚。
"""

import sys

from databases.conn import query, query_one, transaction

# ---------------------------------------------------------------- 判定

# (前缀, 后缀, 说明)。前缀为空表示不看前缀
TEST_PATTERNS = (
    ("trial_", "@ctos-trial.local", "访客账号"),
    ("", "@test.local", "测试账号"),
    ("", "@example.com", "示例账号"),
)

# 删租户时要先清的业务表（都直接挂 tenant_id）
TENANT_TABLES = (
    "message_images",
    "messages",
    "sessions",
    "role_play_memories",
    "role_play_roles",
    "role_play_sessions",
    "trip_ai_outputs",
    "trip_chats",
    "trip_sessions",
    "trip_user_inputs",
)


def classify(email):
    """这个邮箱是临时/测试账号吗？是就返回原因，不是返回空字符串。"""
    email = (email or "").lower()

    for prefix, suffix, reason in TEST_PATTERNS:
        if suffix and email.endswith(suffix) and email.startswith(prefix):
            return reason

    return ""


# ---------------------------------------------------------------- 小工具

def line():
    print("-" * 84)


def fmt_time(value):
    """时间字段转成好读的样子；空值给个占位。"""
    if not value:
        return "-"

    return value.strftime("%Y-%m-%d %H:%M")


def clip(text, limit=70):
    """压成一行，太长就截断。"""
    text = " ".join(str(text or "").split())

    return text if len(text) <= limit else text[:limit] + "…"


# ---------------------------------------------------------------- 账号

def list_accounts():
    """所有账号，带每个租户名下的数据量。"""
    return query("""
        SELECT t.id AS tenant_id, t.created_at AS tenant_created,
               u.email, u.display_name,
               (SELECT COUNT(*) FROM sessions        WHERE tenant_id = t.id) AS chats,
               (SELECT COUNT(*) FROM trip_chats      WHERE tenant_id = t.id) AS trips,
               (SELECT COUNT(*) FROM role_play_roles WHERE tenant_id = t.id) AS roles
        FROM tenants t
        LEFT JOIN users u ON u.tenant_id = t.id
        ORDER BY t.id
    """)


def show_accounts():
    """打印账号清单。"""
    rows = list_accounts()

    if not rows:
        print("一个账号都没有。")
        return

    print(f"共 {len(rows)} 个账号\n")
    print(f"{'#':>3}  {'类型':<8} {'邮箱':<36} {'名字':<10} {'对话':>4} {'出行':>4} {'角色':>4}")
    line()

    for index, row in enumerate(rows, 1):
        kind = classify(row["email"]) or "真实"
        email = row["email"] or "（无用户记录）"
        print(f"{index:>3}  {kind:<8} {email:<36} {row['display_name'] or '':<10} "
              f"{row['chats']:>4} {row['trips']:>4} {row['roles']:>4}")

    test_count = sum(1 for row in rows if classify(row["email"]))
    print()
    print(f"其中临时/测试账号 {test_count} 个，真实账号 {len(rows) - test_count} 个。")


def delete_tenant(tenant_id):
    """删一个租户和它名下所有数据。返回删掉的业务记录数。

    整体一个事务：中间任何一步失败都回滚，
    不会留下"业务数据删了但 tenant 还在"的半截状态。
    """
    removed = 0

    with transaction() as cur:
        for table in TENANT_TABLES:
            cur.execute(f"DELETE FROM {table} WHERE tenant_id = %s", (tenant_id,))
            removed += cur.rowcount

        cur.execute("DELETE FROM users WHERE tenant_id = %s", (tenant_id,))
        cur.execute("DELETE FROM tenants WHERE id = %s", (tenant_id,))

    return removed


def clean(skip=frozenset(), assume_yes=False):
    """删临时和测试账号。skip 是要跳过的清单序号（从 1 开始）。"""
    rows = list_accounts()

    targets = [
        (index, row)
        for index, row in enumerate(rows, 1)
        if classify(row["email"]) and index not in skip
    ]

    if not targets:
        print("没有要清理的临时/测试账号。")
        return

    print(f"将要删除 {len(targets)} 个账号：\n")
    for index, row in targets:
        print(f"  [{index}] {row['email']:<36} {classify(row['email'])}  "
              f"（对话 {row['chats']} / 出行 {row['trips']} / 角色 {row['roles']}）")

    print()

    if not assume_yes:
        answer = input("确认删除？输入 yes 继续，其他任何输入都取消：").strip().lower()
        if answer != "yes":
            print("已取消，什么都没删。")
            return

    total = 0
    for index, row in targets:
        removed = delete_tenant(row["tenant_id"])
        total += removed
        print(f"  删除 [{index}] {row['email']}（tenant {row['tenant_id']}，连带 {removed} 条记录）")

    print()
    print(f"完成：删了 {len(targets)} 个账号，{total} 条业务记录。")


# ---------------------------------------------------------------- 看聊天

def show_chats(limit=20):
    """最近的聊天会话。"""
    rows = query(
        "SELECT s.id, s.title, s.tenant_id, s.updated_at, "
        "       COALESCE(u.email, '（无用户）') AS email, "
        "       (SELECT COUNT(*) FROM messages WHERE session_id = s.id) AS n "
        "FROM sessions s LEFT JOIN users u ON u.tenant_id = s.tenant_id "
        "ORDER BY s.updated_at DESC NULLS LAST LIMIT %s",
        (limit,),
    )

    if not rows:
        print("还没有聊天会话。")
        return

    line()
    print(f"最近 {len(rows)} 个聊天会话")
    line()

    for row in rows:
        print(f"  [{row['id']:>4}] {clip(row['title'], 30):<32} "
              f"{row['email'][:28]:<30} {row['n']:>3} 条  {fmt_time(row['updated_at'])}")


def show_chat(session_id):
    """某个会话的完整对话。"""
    session_row = query_one(
        "SELECT s.id, s.title, s.tenant_id, s.created_at, s.updated_at, "
        "       COALESCE(u.email, '（无用户）') AS email "
        "FROM sessions s LEFT JOIN users u ON u.tenant_id = s.tenant_id "
        "WHERE s.id = %s",
        (session_id,),
    )

    if not session_row:
        print(f"找不到会话 {session_id}")
        return

    line()
    print(f"会话 {session_row['id']}：{session_row['title']}")
    print(f"用户 {session_row['email']}    "
          f"创建 {fmt_time(session_row['created_at'])}    更新 {fmt_time(session_row['updated_at'])}")
    line()

    messages = query(
        "SELECT role, content, created_at FROM messages "
        "WHERE session_id = %s ORDER BY id",
        (session_id,),
    )

    if not messages:
        print("（这个会话还没有消息）")
        return

    for message in messages:
        speaker = "用户" if message["role"] == "user" else "AI"
        print(f"\n[{speaker}] {fmt_time(message['created_at'])}")
        print(f"  {message['content']}")


def show_trips(limit=20):
    """最近的出行会话。"""
    rows = query(
        "SELECT c.id, c.title, c.tenant_id, c.updated_at, "
        "       COALESCE(u.email, '（无用户）') AS email, "
        "       (SELECT COUNT(*) FROM trip_sessions WHERE chat_id = c.id) AS n "
        "FROM trip_chats c LEFT JOIN users u ON u.tenant_id = c.tenant_id "
        "ORDER BY c.updated_at DESC NULLS LAST LIMIT %s",
        (limit,),
    )

    if not rows:
        print("还没有出行会话。")
        return

    line()
    print(f"最近 {len(rows)} 个出行会话")
    line()

    for row in rows:
        print(f"  [{row['id']:>4}] {clip(row['title'], 30):<32} "
              f"{row['email'][:28]:<30} {row['n']:>3} 轮  {fmt_time(row['updated_at'])}")


def show_trip(chat_id):
    """某个出行会话的完整内容。"""
    chat_row = query_one(
        "SELECT c.id, c.title, c.tenant_id, c.updated_at, "
        "       COALESCE(u.email, '（无用户）') AS email "
        "FROM trip_chats c LEFT JOIN users u ON u.tenant_id = c.tenant_id "
        "WHERE c.id = %s",
        (chat_id,),
    )

    if not chat_row:
        print(f"找不到出行会话 {chat_id}")
        return

    line()
    print(f"出行会话 {chat_row['id']}：{chat_row['title']}")
    print(f"用户 {chat_row['email']}    更新 {fmt_time(chat_row['updated_at'])}")
    line()

    turns = query(
        "SELECT id, turn_kind, destination, days, start_date, created_at "
        "FROM trip_sessions WHERE chat_id = %s ORDER BY id",
        (chat_id,),
    )

    if not turns:
        print("（这个会话还没有轮次）")
        return

    for turn in turns:
        print(f"\n--- 第 {turn['id']} 轮 · {turn['turn_kind']} · {fmt_time(turn['created_at'])} ---")
        if turn["destination"]:
            print(f"目的地：{turn['destination']}    天数：{turn['days']}    出发：{turn['start_date']}")

        user_row = query_one(
            "SELECT content FROM trip_user_inputs WHERE trip_id = %s ORDER BY id LIMIT 1",
            (turn["id"],),
        )
        if user_row:
            print(f"\n[用户] {user_row['content']}")

        # 新架构把整段回答存在 chat_reply 里；老数据是四段分开的
        ai_row = query_one(
            "SELECT chat_reply, weather, spots, itinerary, advice "
            "FROM trip_ai_outputs WHERE trip_id = %s ORDER BY id DESC LIMIT 1",
            (turn["id"],),
        )
        if ai_row:
            if ai_row["chat_reply"]:
                print(f"\n[AI]\n{ai_row['chat_reply']}")
            for key, label in (("weather", "天气"), ("spots", "景点"),
                               ("itinerary", "行程"), ("advice", "建议")):
                if ai_row.get(key):
                    print(f"\n【{label}】\n{ai_row[key][:300]}…")


def search_messages(keyword):
    """在所有聊天消息里搜关键词。"""
    rows = query(
        "SELECT m.session_id, m.role, m.content, s.title "
        "FROM messages m JOIN sessions s ON s.id = m.session_id "
        "WHERE m.content ILIKE %s ORDER BY m.session_id, m.id",
        (f"%{keyword}%",),
    )

    line()
    print(f"搜索「{keyword}」")
    line()

    if not rows:
        print("没找到。")
        return

    print(f"找到 {len(rows)} 条：\n")
    for row in rows:
        speaker = "用户" if row["role"] == "user" else "AI"
        print(f"  [会话{row['session_id']}] {clip(row['title'], 16)}")
        print(f"    [{speaker}] {clip(row['content'])}\n")


def show_stats():
    """各表行数。"""
    line()
    print("各表行数")
    line()

    for table in ("tenants", "users", "sessions", "messages", "message_images",
                  "trip_chats", "trip_sessions", "trip_ai_outputs",
                  "role_play_roles", "role_play_sessions", "feedback"):
        row = query_one(f"SELECT COUNT(*) AS n FROM {table}")
        print(f"  {table:22} {row['n'] if row else 0:>6}")


# ---------------------------------------------------------------- 入口

USAGE = """用法：
  python -X utf8 -m databases.tools.accounts                 看所有账号
  python -X utf8 -m databases.tools.accounts clean [-y]      删临时/测试账号
  python -X utf8 -m databases.tools.accounts clean keep 3,5  清理时跳过第 3、5 项
  python -X utf8 -m databases.tools.accounts chats           最近的聊天会话
  python -X utf8 -m databases.tools.accounts chat 12         看会话 12 的完整对话
  python -X utf8 -m databases.tools.accounts trips           最近的出行会话
  python -X utf8 -m databases.tools.accounts trip 8          看出行会话 8 的完整内容
  python -X utf8 -m databases.tools.accounts search 端口     在所有消息里搜关键词
  python -X utf8 -m databases.tools.accounts stats           各表行数"""


def main():
    args = sys.argv[1:]

    if not args or args[0] in ("list", "ls", "accounts"):
        show_accounts()
        return 0

    command = args[0]

    if command == "clean":
        skip = set()

        if "keep" in args:
            position = args.index("keep")
            values = args[position + 1] if position + 1 < len(args) else ""
            for item in values.replace(" ", "").split(","):
                if item.isdigit():
                    skip.add(int(item))

        clean(skip=skip, assume_yes=("-y" in args or "--yes" in args))
        return 0

    if command == "chats":
        show_chats()
        return 0

    if command == "chat":
        if len(args) < 2 or not args[1].isdigit():
            print("用法：chat <会话ID>")
            return 1
        show_chat(int(args[1]))
        return 0

    if command == "trips":
        show_trips()
        return 0

    if command == "trip":
        if len(args) < 2 or not args[1].isdigit():
            print("用法：trip <出行会话ID>")
            return 1
        show_trip(int(args[1]))
        return 0

    if command == "search":
        if len(args) < 2:
            print("用法：search <关键词>")
            return 1
        search_messages(" ".join(args[1:]))
        return 0

    if command == "stats":
        show_stats()
        return 0

    print(USAGE)
    return 1


if __name__ == "__main__":
    sys.exit(main())
