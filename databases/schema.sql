-- ctOS 2.0 数据库结构
--
-- 怎么用：
--   1) 程序里建（推荐）：python -X utf8 -m databases.schema
--   2) 自己用 psql 跑：  psql -U ctos_app -d ctos2 -f databases/schema.sql
--
-- 约定：
--   · 全部是 CREATE ... IF NOT EXISTS / ADD COLUMN IF NOT EXISTS，
--     跑在已有数据的库上是安全的：已存在的表一个都不会动，数据不会丢。
--   · 顺序有讲究：tenants 是全局身份表，users / sessions / trip_* 都外键引用它，
--     必须排在最前面。
--   · 改表结构时在这里加语句，不要另写 python 的建表函数。

-- ============================================================
-- 一、全局身份
-- ============================================================

-- 租户：每个注册用户一个独立租户，是所有业务表数据隔离的根
CREATE TABLE IF NOT EXISTS tenants (
    id          INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name        TEXT        NOT NULL,
    slug        TEXT        NOT NULL UNIQUE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 默认租户：建表即能用的兜底，slug 唯一约束保证重复跑不会插第二行
INSERT INTO tenants (name, slug) VALUES ('默认租户', 'default')
ON CONFLICT (slug) DO NOTHING;

-- 账号：邮箱唯一，密码存 bcrypt 哈希
CREATE TABLE IF NOT EXISTS users (
    id             INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id      INTEGER     NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    email          TEXT        NOT NULL UNIQUE,
    password_hash  TEXT        NOT NULL,
    display_name   TEXT        NOT NULL DEFAULT '',
    created_at     TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    last_login_at  TIMESTAMPTZ
);

-- 在线统计用：老库补列
ALTER TABLE users ADD COLUMN IF NOT EXISTS last_seen_at TIMESTAMPTZ;

CREATE INDEX IF NOT EXISTS ix_users_tenant ON users (tenant_id);

-- ============================================================
-- 二、闲聊
-- ============================================================

-- 会话（闲聊和角色扮演共用这张表）
CREATE TABLE IF NOT EXISTS sessions (
    id          INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id   INTEGER     NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    title       TEXT        NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 会话记忆：聊得太长时，早期对话压成一段摘要，免得它忘事。
--
-- summary            早期对话的压缩结果，拼进系统提示词
-- summary_covers_id  摘要覆盖到哪条消息（messages.id）。
--                    读历史时只取 id 比它大的，前面的已经进摘要了。
--                    0 表示还没压缩过。
--
-- 为什么不删掉被压缩的原文：
--   用户往回翻的时候还要看得到完整记录。压缩只影响「喂给模型什么」，
--   不影响「用户看到什么」。
ALTER TABLE sessions ADD COLUMN IF NOT EXISTS summary TEXT NOT NULL DEFAULT '';
ALTER TABLE sessions ADD COLUMN IF NOT EXISTS summary_covers_id INTEGER NOT NULL DEFAULT 0;

-- 消息：删会话时级联删
CREATE TABLE IF NOT EXISTS messages (
    id          INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id   INTEGER     NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    session_id  INTEGER     NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    role        TEXT        NOT NULL,
    content     TEXT        NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 图片附件：消息正文只存纯文字，图单独记在这里
-- 为什么不塞进 messages.content：历史回放是 HumanMessage(content=正文)，
-- 正文里若混着图片块，模型会当成用户在念代码。
CREATE TABLE IF NOT EXISTS message_images (
    id          INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id   INTEGER     NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    session_id  INTEGER     REFERENCES sessions(id) ON DELETE CASCADE,
    message_id  INTEGER     REFERENCES messages(id) ON DELETE CASCADE,
    rel_path    TEXT        NOT NULL,
    mime        TEXT        NOT NULL,
    byte_size   INTEGER     NOT NULL DEFAULT 0,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS ix_sessions_tenant ON sessions (tenant_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS ix_messages_session ON messages (session_id);
CREATE INDEX IF NOT EXISTS ix_messages_tenant ON messages (tenant_id);
CREATE INDEX IF NOT EXISTS ix_message_images_message ON message_images (message_id);
CREATE INDEX IF NOT EXISTS ix_message_images_tenant ON message_images (tenant_id);

-- ============================================================
-- 三、角色扮演
-- ============================================================

-- 哪个聊天会话用的是哪个角色（预设角色写在代码里，不存表）
CREATE TABLE IF NOT EXISTS role_play_sessions (
    session_id  INTEGER     PRIMARY KEY REFERENCES sessions(id) ON DELETE CASCADE,
    tenant_id   INTEGER     NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    role_id     TEXT        NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 角色记住的事：按「租户 + 角色」存。
--
-- 早期只有 summary（一段 200 字摘要）。现在拆成三项「状态」，都是**角色口吻**，
-- 不是客观记录：
--   state_perception  他对用户的看法（"这小子有点意思，但太怂"）
--   state_events      记得发生过的、具体的事（"跟他聊过荒坂塔那次"）
--   state_promises    他答应过用户的事（"说好下次带他去夜之城"）
--
-- 为什么不用数值（好感度 72 之类）：
--   模型拿到一串数字反而不知道该怎么说话；一句人话它能直接演出来。
--   "我看这小子有点烦了" 比 "耐心: 30" 有用得多。
--
-- 为什么按角色存而不是按会话：
--   换个会话跟同一个角色聊，它应该还记得你 —— 这是角色扮演和普通聊天的区别。
--   但"这次聊到哪了"属于会话（见下面的 role_play_session_memories），
--   不该带到别的会话里去。
CREATE TABLE IF NOT EXISTS role_play_memories (
    tenant_id   INTEGER     NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    role_id     TEXT        NOT NULL,
    summary     TEXT        NOT NULL DEFAULT '',
    rounds      INTEGER     NOT NULL DEFAULT 0,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (tenant_id, role_id)
);

-- 老库补列
ALTER TABLE role_play_memories ADD COLUMN IF NOT EXISTS state_perception TEXT NOT NULL DEFAULT '';
ALTER TABLE role_play_memories ADD COLUMN IF NOT EXISTS state_events TEXT NOT NULL DEFAULT '';
ALTER TABLE role_play_memories ADD COLUMN IF NOT EXISTS state_promises TEXT NOT NULL DEFAULT '';

-- 角色此刻的心情：一句人话（"正烦着呢，不想搭理他"）。
-- 决定它这会儿配不配合 —— 有了这个，"知道但不好好说"才有依据，
-- 不是随机糊弄，而是"他这会儿就这态度"。
ALTER TABLE role_play_memories ADD COLUMN IF NOT EXISTS mood TEXT NOT NULL DEFAULT '';

-- 单个会话的记忆：这次聊到哪了。换会话就换一份，不带到别处。
CREATE TABLE IF NOT EXISTS role_play_session_memories (
    session_id   INTEGER     PRIMARY KEY REFERENCES sessions(id) ON DELETE CASCADE,
    tenant_id    INTEGER     NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    state_events TEXT        NOT NULL DEFAULT '',
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS ix_role_session_mem_tenant ON role_play_session_memories (tenant_id);

-- 用户自己写的角色
CREATE TABLE IF NOT EXISTS role_play_roles (
    id           INTEGER     GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id    INTEGER     NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    name         TEXT        NOT NULL,
    emoji        TEXT        NOT NULL DEFAULT '🙂',
    tagline      TEXT        NOT NULL DEFAULT '',
    age          TEXT        NOT NULL DEFAULT '',
    gender       TEXT        NOT NULL DEFAULT '',
    personality  TEXT        NOT NULL DEFAULT '',
    deeds        TEXT        NOT NULL DEFAULT '',
    background   TEXT        NOT NULL DEFAULT '',
    extra        TEXT        NOT NULL DEFAULT '',
    speaking     TEXT        NOT NULL DEFAULT '',
    boundaries   TEXT        NOT NULL DEFAULT '',
    opening      TEXT        NOT NULL DEFAULT '',
    source       TEXT        NOT NULL DEFAULT 'custom',
    created_at   TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 老库补列
ALTER TABLE role_play_roles ADD COLUMN IF NOT EXISTS age TEXT NOT NULL DEFAULT '';
ALTER TABLE role_play_roles ADD COLUMN IF NOT EXISTS gender TEXT NOT NULL DEFAULT '';
ALTER TABLE role_play_roles ADD COLUMN IF NOT EXISTS deeds TEXT NOT NULL DEFAULT '';
ALTER TABLE role_play_roles ADD COLUMN IF NOT EXISTS background TEXT NOT NULL DEFAULT '';
ALTER TABLE role_play_roles ADD COLUMN IF NOT EXISTS extra TEXT NOT NULL DEFAULT '';

CREATE INDEX IF NOT EXISTS ix_role_sessions_tenant ON role_play_sessions (tenant_id);
CREATE INDEX IF NOT EXISTS ix_role_memories_tenant ON role_play_memories (tenant_id);
CREATE INDEX IF NOT EXISTS ix_role_roles_tenant ON role_play_roles (tenant_id);

-- ============================================================
-- 四、智能出行
-- ============================================================

-- 出行会话（一个会话一行）
CREATE TABLE IF NOT EXISTS trip_chats (
    id          INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id   INTEGER     NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    title       TEXT        NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 出行的每一轮
CREATE TABLE IF NOT EXISTS trip_sessions (
    id          INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id   INTEGER     NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    chat_id     INTEGER     REFERENCES trip_chats(id) ON DELETE CASCADE,
    title       TEXT        NOT NULL,
    turn_kind   TEXT        NOT NULL DEFAULT 'TRAVEL',
    destination TEXT        NOT NULL DEFAULT '',
    days        INTEGER     NOT NULL DEFAULT 0,
    start_date  TEXT        NOT NULL DEFAULT '',
    created_at  TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 每一轮的用户原话
CREATE TABLE IF NOT EXISTS trip_user_inputs (
    id          INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id   INTEGER     NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    trip_id     INTEGER     NOT NULL REFERENCES trip_sessions(id) ON DELETE CASCADE,
    content     TEXT        NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 每一轮的 AI 产出（路线四段 + 攻略四段 + 闲聊回复）
CREATE TABLE IF NOT EXISTS trip_ai_outputs (
    id             INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id      INTEGER     NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    trip_id        INTEGER     NOT NULL REFERENCES trip_sessions(id) ON DELETE CASCADE,
    weather        TEXT        NOT NULL DEFAULT '',
    spots          TEXT        NOT NULL DEFAULT '',
    itinerary      TEXT        NOT NULL DEFAULT '',
    advice         TEXT        NOT NULL DEFAULT '',
    route_plan     TEXT        NOT NULL DEFAULT '',
    route_need     TEXT        NOT NULL DEFAULT '',
    route_compare  TEXT        NOT NULL DEFAULT '',
    route_decision TEXT        NOT NULL DEFAULT '',
    route_tips     TEXT        NOT NULL DEFAULT '',
    chat_reply     TEXT        NOT NULL DEFAULT '',
    created_at     TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 老库补列：路线四段 + 攻略建议
ALTER TABLE trip_ai_outputs ADD COLUMN IF NOT EXISTS route_need TEXT NOT NULL DEFAULT '';
ALTER TABLE trip_ai_outputs ADD COLUMN IF NOT EXISTS route_compare TEXT NOT NULL DEFAULT '';
ALTER TABLE trip_ai_outputs ADD COLUMN IF NOT EXISTS route_decision TEXT NOT NULL DEFAULT '';
ALTER TABLE trip_ai_outputs ADD COLUMN IF NOT EXISTS route_tips TEXT NOT NULL DEFAULT '';
ALTER TABLE trip_ai_outputs ADD COLUMN IF NOT EXISTS advice TEXT NOT NULL DEFAULT '';

CREATE INDEX IF NOT EXISTS ix_trip_chats_tenant ON trip_chats (tenant_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS ix_trip_sessions_chat ON trip_sessions (chat_id);
CREATE INDEX IF NOT EXISTS ix_trip_user_inputs_trip ON trip_user_inputs (trip_id);
CREATE INDEX IF NOT EXISTS ix_trip_ai_outputs_trip ON trip_ai_outputs (trip_id);

-- ============================================================
-- 五、反馈
-- ============================================================

CREATE TABLE IF NOT EXISTS feedback (
    id          INTEGER     GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    content     TEXT        NOT NULL DEFAULT '',
    contact     TEXT        NOT NULL DEFAULT '',
    rating      TEXT,
    page        TEXT        NOT NULL DEFAULT '',
    tenant_id   INTEGER,
    user_agent  TEXT        NOT NULL DEFAULT '',
    created_at  TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS ix_feedback_created ON feedback (created_at DESC);
CREATE INDEX IF NOT EXISTS ix_feedback_page ON feedback (page);
