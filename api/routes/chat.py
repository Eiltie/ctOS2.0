"""闲聊路由：/chat（含角色扮演）和 /chat/attachment（图片附件）。

/chat 是闲聊和角色扮演的唯一入口：
  传了 role_id 就是角色扮演，没传就是普通闲聊，两条路共用会话和消息表。
"""

import asyncio
import json
import threading

from fastapi import APIRouter, File, Header, HTTPException, Response, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from api.deps import resolve_images, sse_headers, tenant_of
from databases.modules.db_chat import add_message_image, claim_image, get_image
from databases.modules.db_roleplay import add_one_round, get_memory, get_role_id, get_session_messages_for_role, is_my_session, link_role_session
from modules.chat.attachments import (
    MAX_IMAGES_PER_MESSAGE,
    BadImage,
    read_image,
    save_image,
)
from modules.chat.roleplay.memory import build_memory_text, refresh_role_state, refresh_session_memory
from modules.chat.roleplay.mood import refresh_mood
from modules.chat.roleplay.roles import get_role
from modules.chat.roleplay.stream import role_play_stream
from modules.chat.sessions import (
    attach_images,
    build_user_message,
    load_history,
    resolve_session,
    save_ai_reply,
    save_user_message,
)
from modules.chat.memory import compress, should_compress
from modules.chat.sse import stream_from_thread
from modules.chat.stream import run_graph

router = APIRouter(tags=["闲聊"])


def attach_generated_images(message_id, image_ids, session_id=None, tenant_id=None):
    """把生成的图认领到 AI 回复这条消息上。

    这些图是 stream.py 先插的空记录（message_id 为空），
    这里 UPDATE 认领，和用户上传图的处理方式一致。
    失败只打印 —— 图挂不上不该让整轮对话失败。
    """
    if not message_id or not image_ids:
        return

    for image_id in image_ids:
        try:
            claim_image(image_id, message_id, session_id=session_id, tenant_id=tenant_id)
        except Exception as e:
            print(f"[生图] 认领图片失败（不影响本轮回复）：{e}")


class ChatRequest(BaseModel):
    messages: str
    session_id: int | None = None
    # 传了就是角色扮演，不传就是普通闲聊
    role_id: str | None = None
    # 本轮的图片：先调 POST /chat/attachment 上传，拿到 id 再带进来
    image_ids: list[int] = []


@router.post("/chat/attachment")
async def upload_attachment(
    file: UploadFile = File(...),
    authorization: str | None = Header(default=None),
):
    """上传一张图片，返回它的 id。之后发消息时把 id 放进 image_ids。

    和 /chat 拆成两步，是为了让「传图」和「发消息」各自独立：
    用户可以传三张删两张、可以传完再改文字，最后只发一次带 image_ids 的请求。
    """
    tenant_id = tenant_of(authorization)

    data = await file.read()

    try:
        rel_path, mime, byte_size = save_image(data, tenant_id=tenant_id)
    except BadImage as e:
        raise HTTPException(status_code=400, detail=str(e))

    # 先占一条记录，message_id 为空；等真发出消息时再挂上去
    image_id = add_message_image(
        None, rel_path, mime, byte_size, session_id=None, tenant_id=tenant_id,
    )

    return {
        "image_id": image_id,
        "mime": mime,
        "bytes": byte_size,
        "url": f"/chat/attachment/{image_id}",
    }


@router.get("/chat/attachment/{image_id}")
def get_attachment(image_id: int, authorization: str | None = Header(default=None)):
    """取一张图。只给图片所属的租户看，别人拿到 id 也取不到。"""
    tenant_id = tenant_of(authorization)

    row = get_image(image_id, tenant_id=tenant_id)
    if not row:
        raise HTTPException(status_code=404, detail="没有这张图")

    got = read_image(row["rel_path"])
    if got is None:
        raise HTTPException(status_code=404, detail="图片文件找不到了")

    data, mime = got
    return Response(content=data, media_type=mime,
                    headers={"Cache-Control": "private, max-age=3600"})


@router.post("/chat")
async def chat(req: ChatRequest, authorization: str | None = Header(default=None)):
    """闲聊：流式返回纯文本，会话 id 放在响应头 X-Session-Id。

    传了 role_id 就是角色扮演，没传就是普通闲聊，两条路共用会话和消息表。
    传了 image_ids 就是带图提问：图片会拼进这一轮的用户消息。
    """
    tenant_id = tenant_of(authorization)

    # 先把图片换成真实路径（会校验归属），后面两条路都要用
    image_records, image_paths = resolve_images(req.image_ids, tenant_id)

    # ---------- 角色扮演 ----------
    if req.role_id:
        role = get_role(req.role_id, tenant_id)
        if role is None:
            raise HTTPException(status_code=404, detail="没有这个角色")

        session_id = req.session_id
        if session_id is None:
            # 前端没先调 /roleplay/start，这里补一个会话和开场白
            session_id = resolve_session(None, role["name"], tenant_id=tenant_id)
            if session_id is None:
                raise HTTPException(status_code=500, detail="创建角色会话失败")
            link_role_session(session_id, tenant_id, role["id"])
            save_ai_reply(session_id, role["opening"], tenant_id=tenant_id)
        else:
            linked_role = get_role_id(session_id, tenant_id)
            if linked_role is None:
                if not is_my_session(session_id, tenant_id):
                    raise HTTPException(status_code=404, detail="没有这个会话")
                link_role_session(session_id, tenant_id, role["id"])
            elif linked_role != role["id"]:
                raise HTTPException(status_code=400, detail="这个会话不是这个角色")

        async def role_gen():
            """逐块产出角色的回复。

            写库分两步，和闲聊那边一致：
              1. 读历史 + 存用户这句（在开跑之前）
              2. 跑完再补存 AI 回复（被停止时用 finally 兜一次）
            """
            memory = build_memory_text(tenant_id, role["id"], session_id=session_id)

            # 必须先 load_history 再存：反过来的话本轮问题会重复进历史
            history = load_history(session_id, tenant_id=tenant_id)
            save_user_message(session_id, req.messages, tenant_id=tenant_id)

            collection = []
            saved = False

            try:
                async for chunk in role_play_stream(
                    role, history, req.messages, memory, tenant_id=tenant_id
                ):
                    collection.append(chunk)
                    yield chunk

                _save_role_reply(session_id, collection, tenant_id)
                saved = True
            finally:
                if not saved:
                    _save_role_reply(session_id, collection, tenant_id)

            # 心情每轮都可能变，但每轮都重抽一次太贵。
            # 用「聊了几轮」的奇偶来判断：每两轮更新一次，够跟上情绪变化又不至于太频繁。
            _refresh_mood_periodically(tenant_id, role, session_id)

            # 每聊 6 轮整理一次记忆；放到后台做，不让用户等。
            # 两层都更新：角色级（换会话还认识你）和会话级（这次聊到哪了）
            if add_one_round(tenant_id, role["id"]):
                asyncio.create_task(refresh_role_state(tenant_id, role["id"], role["name"]))
                asyncio.create_task(refresh_session_memory(tenant_id, role["id"], session_id))

        headers = {"X-Session-Id": str(session_id)}
        return StreamingResponse(role_gen(), media_type="text/plain", headers=headers)

    # ---------- 普通闲聊 ----------
    session_id = resolve_session(req.session_id, req.messages, tenant_id=tenant_id)

    async def gen():
        """把同步的对话图放进工作线程跑，事件原样转发。

        写库分两步：
          1. 读历史 + 存用户这句（在开跑之前）
          2. 跑完再补存 AI 回复
        这样用户中途点「停止」时，他说的那句还在，刷新不会整轮消失。
        """
        history = load_history(session_id, tenant_id=tenant_id)

        # 有图时 content 是块数组，没有图时就是纯文字——build_user_message 内部分两路
        user_message = build_user_message(req.messages, image_paths, tenant_id=tenant_id)
        query = history + [user_message]

        # 必须先 load_history 再存：反过来的话本轮问题会重复进历史
        message_id = save_user_message(session_id, req.messages, tenant_id=tenant_id)
        attach_images(message_id, image_records, session_id=session_id, tenant_id=tenant_id)

        text_parts = []
        image_ids = []
        saved = False

        try:
            async for event in stream_from_thread(
                run_graph(query, tenant_id=tenant_id, session_id=session_id)
            ):
                # 顺手把正文和图片 id 收集下来，存库要用
                payload = _event_payload(event)
                if payload.get("kind") == "TOKEN":
                    text_parts.append(payload.get("text") or "")
                elif payload.get("kind") == "IMAGE":
                    image_ids.append(payload.get("image_id"))
                elif payload.get("kind") == "DONE":
                    # DONE 带的是完整正文（比逐块拼更可靠），以它为准
                    text_parts = [payload.get("text") or ""]

                yield event

            _save_reply(session_id, text_parts, image_ids, tenant_id)
            saved = True
        finally:
            # 用户点「停止」时，Starlette 会把生成器关掉，
            # 这时上面那段不会跑完，走到这里。把已经收到的存下来，
            # 免得这一轮整个消失。
            if not saved:
                _save_reply(session_id, text_parts, image_ids, tenant_id)

        # 攒够一轮数就把早期对话压成摘要。
        # 放后台跑：压缩要调一次模型，不能让用户等这一轮的回复出来之后再多等几秒。
        _maybe_compress(session_id, tenant_id)

    headers = dict(sse_headers())
    if session_id:
        # 响应头保留一份，方便调试和老的调试脚本；前端现在从 SESSION 事件拿
        headers["X-Session-Id"] = str(session_id)

    return StreamingResponse(gen(), media_type="text/event-stream", headers=headers)


def _refresh_mood_periodically(tenant_id, role, session_id):
    """隔几轮重新抽一次角色的心情。

    为什么不用 add_one_round 那个计数器：
        那个是给记忆用的（6 轮一次），心情变化比记忆快得多。
        用消息条数判断更直接：每聊满两轮（4 条消息）就重抽一次。

    放后台跑：抽心情要调一次模型，不能让用户等。
    """
    try:
        rows = get_session_messages_for_role(session_id, tenant_id, limit=4)
        # 每两轮更新一次：消息数是 4 的倍数（开场白 1 条 + 问答成对）
        if len(rows) < 4 or (len(rows) - 1) % 4 != 0:
            return

        threading.Thread(
            target=refresh_mood,
            args=(tenant_id, role["id"], role["name"], session_id),
            daemon=True,
        ).start()
    except Exception as e:
        print(f"[角色心情] 触发更新失败（不影响聊天）：{e}")


def _save_role_reply(session_id, chunks, tenant_id):
    """角色扮演这一轮的回复写库。

    和 _save_reply 一样，只是没有图片。被停止时也要把已经说出来的存下来。
    """
    if session_id is None:
        return

    reply_text = "".join(chunks).strip()
    if not reply_text:
        return

    save_ai_reply(session_id, reply_text, tenant_id=tenant_id)


def _save_reply(session_id, text_parts, image_ids, tenant_id):
    """把这一轮的 AI 回复写库（正文 + 生成的图）。

    为什么单独抽出来：
      正常跑完时它会执行；但生成器被关掉（用户点停止）时不会走到后面的代码。
      两种情况都要把已经收到的部分存下来 —— 半句话也比一片空白好，
      至少用户知道自己当时说到哪儿了。

    正文只存纯文字（图在 message_images 里），历史回放才不会被块数组弄崩。
    """
    if session_id is None:
        return

    reply_text = "".join(text_parts).strip()

    # 一句话都没收到（比如刚开始就被停掉）就不写一条空回复
    if not reply_text:
        return

    reply_id = save_ai_reply(session_id, reply_text, tenant_id=tenant_id)

    # 把生成的图挂到 AI 回复上（和用户上传的图走同一套关联）
    if image_ids and reply_id:
        attach_generated_images(reply_id, image_ids, session_id=session_id, tenant_id=tenant_id)


def _maybe_compress(session_id, tenant_id):
    """这个会话攒够了就压一次摘要；不够就什么都不做。

    放在后台线程里跑：
      · 压缩要调一次模型，几百毫秒到几秒
      · 它只是"整理记忆"，用户不需要等它
      · 失败了也不影响任何东西，下次攒够再试
    """
    if session_id is None:
        return

    try:
        if not should_compress(session_id, tenant_id):
            return

        threading.Thread(
            target=compress,
            args=(session_id, tenant_id),
            daemon=True,
        ).start()
    except Exception as e:
        print(f"[对话记忆] 触发压缩失败（不影响聊天）：{e}")


def _event_payload(event: str) -> dict:
    """把一条 SSE 字符串还原成 dict；不是合法事件就返回空字典。

    只为了在转发的同时顺手取一下正文和图片 id，格式由 modules/chat/sse.py 保证。
    """
    try:
        line = event.strip()
        if line.startswith("data: "):
            line = line[len("data: "):]
        data = json.loads(line)
    except (ValueError, AttributeError):
        return {}

    return data if isinstance(data, dict) else {}
