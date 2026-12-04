"""生图工具：提示词 → 生图 API → 存盘。

对外只有一个函数 imageProduct()，它是生图的唯一出口。
失败不抛异常，打印原因后返回 None。

为什么不再在这里生成提示词：
    以前这里会先调一个「提示词 agent」把需求改写成提示词。
    那一步的输入只有一句转发过来的需求，看不到对话上下文；
    而现在提示词由调用它的 Agent 直接写（它看得见完整对话），
    质量更好、还少一次模型调用（生图延迟减少一半左右）。
"""

import httpx

from common.llm import get_vlm
from modules.chat.attachments import save_image

MODEL = "doubao-seedream-4-0-20260415"

# 生图请求的超时（秒）。
# 不设的话 requests 默认无限等，网络卡住时用户会一直挂着。
# 实测生成一张图 10~30 秒，给 90 秒足够，再长基本就是出问题了。
GENERATE_TIMEOUT = 90.0

# 下载图片的超时（秒）。图已经在 CDN 上了，慢不到哪去
DOWNLOAD_TIMEOUT = 60.0


def imageProduct(prompt: str, image: list = None, tenantId: int = None):
    """用一段写好的提示词画一张图，返回（相对路径, MIME, 字节数）；失败返回 None。

    prompt   生图提示词，必须是一段完整的画面描述（主体、环境、光线、风格）
    image    图片块列表（可选，Seedream 支持参考图）
    tenantId 存到哪个租户目录
    """
    image = image or []

    prompt = (prompt or "").strip()
    if not prompt:
        print("[生图] 提示词是空的，不画")
        return None

    # 1) 生图 API
    try:
        imageRes = get_vlm().images.generate(
            model=MODEL,
            prompt=prompt,
            size="1K",
            response_format="url",
            extra_body={"watermark": False},
            timeout=GENERATE_TIMEOUT,
        )
    except Exception as e:
        print(f"[生图] 调用失败：{e}")
        return None

    url = imageRes.data[0].url

    # 2) 下载
    try:
        content = httpx.get(url, follow_redirects=True, timeout=DOWNLOAD_TIMEOUT).content
    except Exception as e:
        print(f"[生图] 下载失败：{e}")
        return None

    if len(content) < 1024:
        print("[生图] 图片太小，可能没生成成功")
        return None

    # 3) 存盘
    try:
        from databases.conn import DEFAULT_TENANT_ID

        return save_image(content, tenant_id=tenantId or DEFAULT_TENANT_ID)
    except Exception as e:
        print(f"[生图] 保存失败：{e}")
        return None


if __name__ == "__main__":
    print(imageProduct("一只橘猫趴在午后洒满阳光的窗台上，水彩风格"))
