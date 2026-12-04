"""闲聊 Agent 的工具集：模型手上真正能用的东西。

两个工具：
    generate_image  画图
    web_search      联网查实时信息

设计约定：
    工具返回给模型的永远是文字，不返回结构体 —— 模型只读得懂文字。
    成功的图返回 `[IMAGE:id]`，失败返回一句人话（模型据此决定要不要重试或道歉）。

工具描述为什么写得这么长：
    这是"什么该搜、什么不该搜"的唯一保障。闲聊的话题是无限的，
    一个没有边界的搜素工具会让它什么都查一遍，每句都多等五秒，
    回复还变成网上抄来的二手话。出行那边为此写了二十多行提示词，
    这里同理，只是约束得更窄一点。
"""

from langchain_core.tools import tool

from tools.imagesproduct import imageProduct
from tools.search import web_search as _web_search

# 生图成功时返回给模型的标记，格式和前端认识的一致。
# stream.py 从工具结果里把它抠出来，通知前端显示这张图。
IMAGE_MARK = "[IMAGE:{image_id}]"

GENERATE_IMAGE_DESCRIPTION = """画一张图片给用户看。

什么时候用：
- 用户明确要图：「画一只猫」「做张海报」「给我来个头像」「生成一张日落的图」
- 用户想要视觉化的东西，而你嘴上描述不如直接画

什么时候别用：
- 用户在讨论绘画、画风、画家（那是在聊天，不是要画）
- 用户问图片里有什么（那是在识图，不是生图）
- 一句话能说清的事，不要为它配图

prompt 怎么写（这直接决定画出来好不好）：
- 写成一整段画面描述：主体是什么、在什么环境、光线气氛、什么风格
- 例：「一只橘猫趴在午后洒满阳光的木窗台上，逆光，水彩风格，画面干净」
- 不要写「帮我画」「请画一张」这类请求语，也不要抄用户的原话
- 不要把对话内容、工具说明写进去
- 画面里不要出现文字、水印（除非用户明确要求）"""


def make_generate_image_tool(tenant_id):
    """造一个生图工具。每次请求单独造，因为要把 tenant_id 闭进去。

    tenant_id 决定图画好后存到哪个租户目录 —— 不传就可能存进默认租户，
    等于把 A 用户画的图给了 B 用户。
    """

    @tool("generate_image", description=GENERATE_IMAGE_DESCRIPTION)
    def generate_image(prompt: str) -> str:
        """画一张图。

        Args:
            prompt: 完整的画面描述，见上面的要求。
        """
        saved = imageProduct(prompt, tenantId=tenant_id)

        if not saved:
            return ("这次没画出来。跟用户说一声这次没成功，"
                    "可以换个说法再试，但不要反复重试。")

        rel_path, _mime, _byte_size = saved

        # 把相对路径换成数据库里的图片 id，前端靠它取图
        image_id = _register_image(rel_path, tenant_id)

        if image_id is None:
            return "图画好了但没能存档，跟用户说一声这次没成功。"

        return f"图画好了，已经在对话里给用户看到了。{IMAGE_MARK.format(image_id=image_id)}"

    return generate_image


def _register_image(rel_path, tenant_id):
    """把存好的图登记进 message_images，返回 image_id；失败返回 None。

    这里插的是占位记录（message_id 为空），等这一轮存库时再认领，
    和用户上传图的处理完全一致（见 api/routes/chat.py 的 attach_generated_images）。
    """
    try:
        from databases.modules.db_chat import add_message_image

        mime = _mime_of(rel_path)
        return add_message_image(
            None, rel_path, mime, 0, session_id=None, tenant_id=tenant_id,
        )
    except Exception as e:
        print(f"[生图] 登记图片失败：{e}")
        return None


# 图片扩展名 → MIME。和 modules/chat/attachments.py 支持的一致
_EXT_MIME = {
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "png": "image/png",
    "gif": "image/gif",
    "webp": "image/webp",
}


def _mime_of(rel_path):
    ext = rel_path.rsplit(".", 1)[-1].lower()
    return _EXT_MIME.get(ext, "image/jpeg")


# ---------- 联网搜索
#
# 描述写得比生图还长，因为它的问题不是"能不能搜"，而是"什么不该搜"。
# 用户的任何一句话都可以被搜一下，所以边界必须写死。

WEB_SEARCH_DESCRIPTION = """联网查一下现在的情况。

**用之前先问自己：这件事有没有可能在你不知道的时候就变了？**
会变 → 搜；不会变 → 直接答。

该搜（用户要的是具体、当下的事实）：
- 今天的天气、股价、汇率、比分、票房
- 最近发生了什么新闻、某某出了什么事、某个产品发布了没有
- 某个东西现在卖多少钱、现在还开不开门、现在什么政策
- 用户明确说"帮我查一下""搜一下""最新的"

**不该搜（这条更重要）：**
- 常识和原理：为什么天是蓝的、Python 怎么读文件、什么是熵
- 观点和判断：你觉得该不该跳槽、这个方案好不好
- 情绪和闲聊：我好累、今天好烦、你怎么看这件事
- 创意和写作：帮我起个名字、写段文案、编个故事
- 你自己本来就知道、而且不会变的东西

判断口诀：**会变的事才查。** 拿不准的时候不要查——
查错了只是多等几秒，但"什么都查"会让用户每句话都等，那比答错更烦人。

搜完怎么回答：
- 直接用查到的内容回答，不要复述搜索结果、不要说"根据搜索结果"
- 用户问的是一件事，你查到三件事，就只说相关的那个
- 查不到或者结果对不上，就直说没查到，不要编一个凑数
- 必要时提一句信息的时间（"截至今天"），让用户知道这是新查的"""

# 闲聊搜索取几条。默认 2 条是给"查个门票"定的，闲聊问要闻时不够
CHAT_SEARCH_COUNT = 4


def make_web_search_tool():
    """造一个联网搜索工具。"""

    @tool("web_search", description=WEB_SEARCH_DESCRIPTION)
    def web_search(query: str) -> str:
        """联网查实时信息。

        Args:
            query: 搜索关键词，写成一小串关键词而不是整句。
                   例如「2026年12月 国内 AI 大模型 发布」，
                   不要写成「你能帮我查一下最近有没有什么新的 AI 模型发布吗」。
        """
        return _web_search.invoke({
            "query": (query or "").strip(),
            "count": CHAT_SEARCH_COUNT,
        })

    return web_search


def chat_tools(tenant_id):
    """这一轮对话可用的全部工具。"""
    return [
        make_generate_image_tool(tenant_id),
        make_web_search_tool(),
    ]
