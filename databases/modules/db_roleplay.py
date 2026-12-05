"""角色扮演的表：会话对应哪个角色，以及每个角色的记忆。

两张表：
    role_play_sessions  这个聊天会话是哪个角色
    role_play_memories   这个角色记住了什么（按租户 + 角色存一份）

注意：预设角色不存这里，直接写在 modules/chat/roleplay/presets.py。
"""

from databases.conn import execute, query, query_one, transaction

# role_play_* 三张表的建表语句在 databases/schema.sql


def link_role_session(session_id, tenant_id, role_id):
    """把一个聊天会话和角色绑在一起；重复绑定时覆盖成新的角色。"""
    execute(
        "INSERT INTO role_play_sessions (session_id, tenant_id, role_id) "
        "VALUES (%s, %s, %s) "
        "ON CONFLICT (session_id) DO UPDATE SET role_id = EXCLUDED.role_id",
        (session_id, tenant_id, role_id),
    )


def get_role_id(session_id, tenant_id):
    """查这个会话是哪个角色；普通聊天返回 None。"""
    row = query_one(
        "SELECT role_id FROM role_play_sessions "
        "WHERE session_id = %s AND tenant_id = %s",
        (session_id, tenant_id),
    )
    return row["role_id"] if row else None


def is_my_session(session_id, tenant_id):
    """确认这个会话属于当前租户，防止拿别人的会话 id 来用。"""
    row = query_one(
        "SELECT id FROM sessions WHERE id = %s AND tenant_id = %s",
        (session_id, tenant_id),
    )
    return row is not None


# 自定义角色的 id 统一长这样：custom_12
CUSTOM_ROLE_PREFIX = "custom_"


def custom_row_to_role(row):
    """把数据库里的一行自定义角色，转成和预设角色一样的结构。"""
    return {
        "id": f"{CUSTOM_ROLE_PREFIX}{row['id']}",
        "name": row["name"],
        "group": "我的角色",
        "emoji": row["emoji"],
        "tagline": row["tagline"],
        "age": row["age"],
        "gender": row["gender"],
        "personality": row["personality"],
        "deeds": row["deeds"],
        "background": row["background"],
        "extra": row["extra"],
        "speaking": row["speaking"],
        "boundaries": row["boundaries"],
        "opening": row["opening"],
        "source": row["source"],
    }


def create_custom_role(tenant_id, name, emoji, tagline, age, gender,
                       personality, deeds, background, extra,
                       speaking, boundaries, opening, source="custom"):
    """新建一个自定义角色，返回数据库里的数字 id。"""
    with transaction() as cur:
        cur.execute(
            "INSERT INTO role_play_roles "
            "(tenant_id, name, emoji, tagline, age, gender, personality, "
            "deeds, background, extra, speaking, boundaries, opening, source) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
            "RETURNING id",
            (tenant_id, name, emoji, tagline, age, gender, personality,
             deeds, background, extra, speaking, boundaries, opening, source),
        )
        row = cur.fetchone()
        return row["id"]


def list_custom_roles(tenant_id):
    """列出这个租户自己写的角色，老的排前面。"""
    rows = query(
        "SELECT id, name, emoji, tagline, age, gender, personality, "
        "deeds, background, extra, speaking, boundaries, opening, source "
        "FROM role_play_roles WHERE tenant_id = %s ORDER BY id",
        (tenant_id,),
    )
    return [custom_row_to_role(row) for row in rows]


def get_custom_role(tenant_id, role_id):
    """按 custom_12 这样的 id 找自定义角色，找不到返回 None。"""
    if not role_id or not role_id.startswith(CUSTOM_ROLE_PREFIX):
        return None

    try:
        role_number = int(role_id[len(CUSTOM_ROLE_PREFIX):])
    except ValueError:
        return None

    row = query_one(
        "SELECT id, name, emoji, tagline, age, gender, personality, "
        "deeds, background, extra, speaking, boundaries, opening, source "
        "FROM role_play_roles WHERE id = %s AND tenant_id = %s",
        (role_number, tenant_id),
    )
    return custom_row_to_role(row) if row else None


def delete_custom_role(tenant_id, role_id):
    """删除一个自定义角色，连同它的聊天记录和记忆一起删掉。"""
    role = get_custom_role(tenant_id, role_id)
    if role is None:
        return False

    role_number = int(role_id[len(CUSTOM_ROLE_PREFIX):])

    with transaction() as cur:
        # 先删掉这个角色的所有聊天；messages 和 role_play_sessions
        # 都有 ON DELETE CASCADE，会跟着一起清掉
        cur.execute(
            "SELECT session_id FROM role_play_sessions "
            "WHERE tenant_id = %s AND role_id = %s",
            (tenant_id, role_id),
        )
        session_ids = [row["session_id"] for row in cur.fetchall()]

        if session_ids:
            cur.execute(
                "DELETE FROM sessions WHERE tenant_id = %s AND id = ANY(%s)",
                (tenant_id, session_ids),
            )

        cur.execute(
            "DELETE FROM role_play_memories WHERE tenant_id = %s AND role_id = %s",
            (tenant_id, role_id),
        )
        cur.execute(
            "DELETE FROM role_play_roles WHERE tenant_id = %s AND id = %s",
            (tenant_id, role_number),
        )

    return True


def all_role_session_ids(tenant_id):
    """这个租户下，哪些会话是角色会话。返回 {会话id: 角色id}。"""
    rows = query(
        "SELECT session_id, role_id FROM role_play_sessions WHERE tenant_id = %s",
        (tenant_id,),
    )
    return {row["session_id"]: row["role_id"] for row in rows}


def get_role_mood(tenant_id, role_id):
    """取这个角色此刻的心情；没有返回空字符串。"""
    row = query_one(
        "SELECT mood FROM role_play_memories WHERE tenant_id = %s AND role_id = %s",
        (tenant_id, role_id),
    )
    return (row.get("mood") or "") if row else ""


def save_role_mood(tenant_id, role_id, mood):
    """写入角色此刻的心情。"""
    execute(
        "INSERT INTO role_play_memories (tenant_id, role_id, mood) "
        "VALUES (%s, %s, %s) "
        "ON CONFLICT (tenant_id, role_id) DO UPDATE SET "
        "mood = EXCLUDED.mood, updated_at = CURRENT_TIMESTAMP",
        (tenant_id, role_id, mood or ""),
    )


def get_memory(tenant_id, role_id):
    """取这个角色的记忆摘要；没有就返回空字符串。

    这一段是早期版本的 200 字摘要，现在仍然写、仍然读得到（兼容老数据），
    但角色说话主要靠下面三个状态字段。
    """
    row = query_one(
        "SELECT summary FROM role_play_memories "
        "WHERE tenant_id = %s AND role_id = %s",
        (tenant_id, role_id),
    )
    return row["summary"] if row else ""


def get_role_state(tenant_id, role_id):
    """取这个角色对用户的状态：看法 / 记得的事 / 答应过的事。

    返回 dict，三个键都在（没有就是空字符串）。
    """
    row = query_one(
        "SELECT state_perception, state_events, state_promises "
        "FROM role_play_memories WHERE tenant_id = %s AND role_id = %s",
        (tenant_id, role_id),
    )
    if not row:
        return {"perception": "", "events": "", "promises": ""}

    return {
        "perception": row.get("state_perception") or "",
        "events": row.get("state_events") or "",
        "promises": row.get("state_promises") or "",
    }


def save_role_state(tenant_id, role_id, perception="", events="", promises="", summary=None):
    """写入角色状态。

    summary 传 None 表示「不动老摘要」，传字符串表示顺带更新它。
    """
    if summary is None:
        execute(
            "INSERT INTO role_play_memories "
            "(tenant_id, role_id, state_perception, state_events, state_promises) "
            "VALUES (%s, %s, %s, %s, %s) "
            "ON CONFLICT (tenant_id, role_id) DO UPDATE SET "
            "state_perception = EXCLUDED.state_perception, "
            "state_events = EXCLUDED.state_events, "
            "state_promises = EXCLUDED.state_promises, "
            "updated_at = CURRENT_TIMESTAMP",
            (tenant_id, role_id, perception, events, promises),
        )
    else:
        execute(
            "INSERT INTO role_play_memories "
            "(tenant_id, role_id, state_perception, state_events, state_promises, summary) "
            "VALUES (%s, %s, %s, %s, %s, %s) "
            "ON CONFLICT (tenant_id, role_id) DO UPDATE SET "
            "state_perception = EXCLUDED.state_perception, "
            "state_events = EXCLUDED.state_events, "
            "state_promises = EXCLUDED.state_promises, "
            "summary = EXCLUDED.summary, "
            "updated_at = CURRENT_TIMESTAMP",
            (tenant_id, role_id, perception, events, promises, summary),
        )


def get_session_memory(session_id, tenant_id):
    """取某个角色会话的记忆（这次聊到哪了）；没有返回空字符串。"""
    row = query_one(
        "SELECT state_events FROM role_play_session_memories "
        "WHERE session_id = %s AND tenant_id = %s",
        (session_id, tenant_id),
    )
    return (row.get("state_events") or "") if row else ""


def save_session_memory(session_id, tenant_id, state_events):
    """写入某个角色会话的记忆。"""
    execute(
        "INSERT INTO role_play_session_memories (session_id, tenant_id, state_events) "
        "VALUES (%s, %s, %s) "
        "ON CONFLICT (session_id) DO UPDATE SET "
        "state_events = EXCLUDED.state_events, updated_at = CURRENT_TIMESTAMP",
        (session_id, tenant_id, state_events or ""),
    )


def get_session_messages_for_role(session_id, tenant_id, limit=12):
    """取某个会话最近几条消息，用来整理会话记忆。"""
    rows = query(
        "SELECT role, content FROM messages "
        "WHERE session_id = %s AND tenant_id = %s "
        "ORDER BY id DESC LIMIT %s",
        (session_id, tenant_id, limit),
    )
    return list(reversed(rows))


def save_memory(tenant_id, role_id, summary):
    """写入记忆摘要，并把“已经聊了几轮”清零。"""
    execute(
        "INSERT INTO role_play_memories (tenant_id, role_id, summary, rounds) "
        "VALUES (%s, %s, %s, 0) "
        "ON CONFLICT (tenant_id, role_id) DO UPDATE SET "
        "summary = EXCLUDED.summary, rounds = 0, updated_at = CURRENT_TIMESTAMP",
        (tenant_id, role_id, summary),
    )


def clear_memory(tenant_id, role_id):
    """把这个角色的记忆全部删掉（包括状态和所有会话记忆）。"""
    execute(
        "DELETE FROM role_play_memories WHERE tenant_id = %s AND role_id = %s",
        (tenant_id, role_id),
    )
    # 会话记忆按「这个角色开过的会话」清
    execute(
        "DELETE FROM role_play_session_memories "
        "WHERE tenant_id = %s AND session_id IN "
        "(SELECT session_id FROM role_play_sessions "
        " WHERE tenant_id = %s AND role_id = %s)",
        (tenant_id, tenant_id, role_id),
    )


def add_one_round(tenant_id, role_id, every=6):
    """记一轮对话，返回“是不是该总结了”。

    每聊一轮加一；到 6 轮返回 True，并清零重新数。
    """
    with transaction() as cur:
        cur.execute(
            "SELECT rounds FROM role_play_memories "
            "WHERE tenant_id = %s AND role_id = %s FOR UPDATE",
            (tenant_id, role_id),
        )
        row = cur.fetchone()
        old_rounds = row["rounds"] if row else 0
        new_rounds = old_rounds + 1
        should_summarize = new_rounds >= every
        next_rounds = 0 if should_summarize else new_rounds

        if row:
            cur.execute(
                "UPDATE role_play_memories SET rounds = %s, updated_at = CURRENT_TIMESTAMP "
                "WHERE tenant_id = %s AND role_id = %s",
                (next_rounds, tenant_id, role_id),
            )
        else:
            cur.execute(
                "INSERT INTO role_play_memories (tenant_id, role_id, rounds) "
                "VALUES (%s, %s, %s)",
                (tenant_id, role_id, next_rounds),
            )

        return should_summarize


def get_role_messages(tenant_id, role_id, limit=12):
    """取这个角色最近几条消息（所有会话合在一起）。

    用来整理**角色级**记忆：他对用户的整体看法是跨会话累积的，
    "他上次跟我说了什么"本来就该是整体的感觉。
    单个会话"这次聊到哪了"另外用 get_session_messages_for_role 取。
    """
    rows = query(
        "SELECT m.role, m.content FROM messages m "
        "JOIN role_play_sessions r ON r.session_id = m.session_id "
        "WHERE m.tenant_id = %s AND r.role_id = %s "
        "ORDER BY m.id DESC LIMIT %s",
        (tenant_id, role_id, limit),
    )
    return list(reversed(rows))
