"""群绑定审核图片沿用共用 style2 报告样式及截图流程。"""

from pathlib import Path

from jinja2 import Environment
from nonebot.adapters.onebot.v11 import Message

from src.const.path import ASSETS, TEMPLATES
from src.utils.generate import generate

PAGE_SIZE = 20


async def render_group_requests(rows: list[dict], *, bulk: bool = False) -> Message:
    template = Environment(autoescape = True).from_string(
        (Path(TEMPLATES) / "group_bindings.html").read_text(encoding = "utf-8"),
    )
    pages = max(1, (len(rows) + PAGE_SIZE - 1) // PAGE_SIZE)
    images = Message()
    for page in range(pages):
        html = template.render(
            font = (Path(ASSETS) / "font/PingFangSC-Semibold.otf").as_uri(),
            rows = rows[page * PAGE_SIZE:(page + 1) * PAGE_SIZE],
            total = len(rows), page = page + 1, pages = pages, bulk = bulk,
        )
        images += await generate(html, ".group-binding-report", segment = True)
    return images
