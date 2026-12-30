from jinja2 import Template

from src.const.path import ASSETS, build_path
from src.utils.network import Request
from src.utils.jx3_data import npc_name
from src.utils.time import Time
from src.utils.generate import generate
from src.templates import SimpleHTML, get_saohua

from ._template import template_monsters

import re

# 按 https://node.jx3box.com/monster/effects 的 nID 排列，保留旧版效果 10。
level_desc = [
    "",
    "+500",
    "秒杀首领;+100",
    "稀有提高;+120",
    "随机前进;+100",
    "后六翻倍;+50",
    "前六减半;+50",
    "+200",
    "后跃三步;+120",
    "逆向前进",
    "逆向前进",
]
level_icon = [18505, 4533, 13548, 13547, 3313, 4577, 4543, 4558, 4576, 4573, 18505]

# $Flag 特殊层标识 ; $Icon 图标 ; $Count 层数 ; $bossName 首领名称 ; $Desc 描述 ; $Coin 修罗之印
async def get_monsters_map():
    map_data = (await Request("https://cms.jx3box.com/api/cms/app/monster/map").get()).json()
    content = []
    column = Template(template_monsters)
    for count, floor in enumerate(map_data["data"]["data"], start = 1):
        bid = floor["dwBossID"]
        name = npc_name(bid)
        level = int(floor["nEffectID"])
        info = level_desc[level]
        icon = f"https://icon.jx3box.com/icon/{level_icon[level]}.png"
        flag = " is-effect" if level != 0 else ""  # 勿除空格
        details = info.split(";")
        if len(details) == 2:
            desc = details[0]
            coin = details[1]
        elif len(details) == 1:
            if details[0] == "":
                desc = ""
                coin = ""
            else:
                if details[0][0] == "+":
                    desc = ""
                    coin = details[0]
                else:
                    desc = details[0]
                    coin = ""
        else:
            desc = ""
            coin = ""
        if count % 10 == 0:
            flag = flag + " is-elite"  # 勿除空格
        new = column.render(
            flag = flag,
            icon = icon,
            count = str(count),
            name = name,
            desc = desc,
            coin = coin,
        )
        content.append(new)
    start = re.sub(r"\..+\Z", "", map_data["data"]["start"].replace("T", " ")).split(" ")[0]
    current_time = Time().format("%H:%M:%S")
    html = str(
        SimpleHTML(
            "jx3",
            "monsters.html",
            font = build_path(ASSETS, ["font", "PingFangSC-Medium.otf"]),
            table_content = content,
            period_info = f"自{start}起7天 · 查询时间：{current_time}",
            saohua = get_saohua(),
        ),
    )
    image = await generate(html, ".m-bmap.is-map-phone", segment = True)
    return image
