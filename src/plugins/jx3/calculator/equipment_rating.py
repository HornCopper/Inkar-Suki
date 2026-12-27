from __future__ import annotations

import asyncio
import json
import math
import re
from pathlib import Path
from typing import Any, cast

from jinja2 import Template
from nonebot.adapters.onebot.v11 import GroupMessageEvent, Message, MessageEvent
from nonebot.exception import ActionFailed
from nonebot.log import logger
from nonebot.matcher import Matcher
from nonebot.typing import T_State

from src.config import Config
from src.const.jx3.kungfu import Kungfu
from src.const.jx3.server import Server
from src.const.path import ASSETS, TEMPLATES, build_path
from src.const.prompts import PROMPT
from src.utils.database.attributes import (
    JX3PlayerAttribute,
    TabCache,
    Talent,
    get_attr_name,
    normalize_kungfu_id,
    split_display_attributes,
)
from src.utils.database import rank_db
from src.utils.database.classes import EquipmentRatingDpsRank, RoleData
from src.utils.database.constant import (
    CRITICAL_DAMAGE_DIVISOR,
    CRITICAL_DIVISOR,
    CURRENT_LEVEL,
    HASTE_DIVISOR,
    OVERCOME_DIVISOR,
    STRAIN_DIVISOR,
)
from src.utils.database.player import get_uid_data, search_player
from src.utils.file import read
from src.utils.generate import generate
from src.utils.network import Request
from src.utils.time import Time
from src.plugins.preferences.app import Preference

from .base import normalize_calculator_jcl_data
from ._template import equipment_rating_help_template

from .jx3box import JX3BOXCalculator
from .loop_selection import (
    calculator_loop_entries as _calculator_loop_entries,
    format_calculator_loop_selection,
)
from .race_rank import get_equipment_rating_race_rank
from .timeline_render import _chart_svg, _format_compact_number, _smooth_path
from .universe import UniversalCalculator

RANK_ICON_FILES = {
    "ACE": "rank_ace.png",
    "S+": "rank_s_plus.png",
    "S": "rank_s.png",
    "A": "rank_a.png",
    "B": "rank_b.png",
    "C": "rank_c.png",
    "D": "rank_d.png",
}
RANK_THEMES = {
    "ACE": {
        "accent": "#ff304f",
        "light": "#ffd2da",
        "deep": "#8f0017",
        "rgb": "255 48 79",
    },
    "S+": {
        "accent": "#ff7a00",
        "light": "#ffd4a3",
        "deep": "#a83a00",
        "rgb": "255 122 0",
    },
    "S": {
        "accent": "#ffd24d",
        "light": "#fff1b6",
        "deep": "#9c6500",
        "rgb": "255 210 77",
    },
    "A": {
        "accent": "#a85cff",
        "light": "#efe0ff",
        "deep": "#5620b8",
        "rgb": "168 92 255",
    },
    "B": {
        "accent": "#3f8cff",
        "light": "#dceaff",
        "deep": "#0647ad",
        "rgb": "63 140 255",
    },
    "C": {
        "accent": "#22c76f",
        "light": "#d6f7e4",
        "deep": "#066437",
        "rgb": "34 199 111",
    },
    "D": {
        "accent": "#ffffff",
        "light": "#ffffff",
        "deep": "#9ca3af",
        "rgb": "190 196 206",
    },
}
CULTIVATION_SUBTIERS = ("初期", "中期", "后期", "大圆满")
CULTIVATION_REALMS = (
    {
        "id": "feisheng",
        "name": "飞升期",
        "min_score": 90.0,
        "max_score": 100.0,
        "ink": "#7A1518",
        "accent": "#B82922",
        "gold": "#D19A36",
        "paper": "#FDF7EC",
        "wash": "#F5DFB8",
        "border": "#DFB970",
        "seal_bg": "#A8221D",
        "seal_fg": "#FFF8EB",
        "sub_fg": "#8E5D1B",
        "poem": "坐听无弦曲，明通造化机。都来二十句，端的上天梯。",
    },
    {
        "id": "dujie",
        "name": "渡劫期",
        "min_score": 80.0,
        "max_score": 90.0,
        "ink": "#7C2D0C",
        "accent": "#C85A17",
        "gold": "#E08E26",
        "paper": "#FFF8F1",
        "wash": "#F8DEC3",
        "border": "#E6BC8A",
        "seal_bg": "#B54712",
        "seal_fg": "#FFF9F2",
        "sub_fg": "#944818",
        "poem": "打破虚空消亿劫，既登彼岸舍舟航。",
    },
    {
        "id": "huashen",
        "name": "化神期",
        "min_score": 70.0,
        "max_score": 80.0,
        "ink": "#3B2154",
        "accent": "#663D8E",
        "gold": "#9A79B8",
        "paper": "#F9F6FC",
        "wash": "#E8DDF3",
        "border": "#CBBBE0",
        "seal_bg": "#523074",
        "seal_fg": "#F9F5FC",
        "sub_fg": "#5D427A",
        "poem": "十月工夫无间断，一灵妙有超生灭。",
    },
    {
        "id": "yuanying",
        "name": "元婴期",
        "min_score": 60.0,
        "max_score": 70.0,
        "ink": "#153D63",
        "accent": "#246399",
        "gold": "#5290C2",
        "paper": "#F3F8FD",
        "wash": "#D7E8F8",
        "border": "#AFCBE6",
        "seal_bg": "#1D5280",
        "seal_fg": "#F4F9FE",
        "sub_fg": "#285B85",
        "poem": "是知太一含真炁，十月胎圆入圣基。",
    },
    {
        "id": "jindan",
        "name": "金丹期",
        "min_score": 50.0,
        "max_score": 60.0,
        "ink": "#144B52",
        "accent": "#1F7882",
        "gold": "#4CA3AC",
        "paper": "#F2FAFB",
        "wash": "#D3EEF1",
        "border": "#A9D6DC",
        "seal_bg": "#1B636B",
        "seal_fg": "#F2FAFB",
        "sub_fg": "#23646C",
        "poem": "一粒金丹吞入腹，始知我命不由天。",
    },
    {
        "id": "zhuji",
        "name": "筑基期",
        "min_score": 40.0,
        "max_score": 50.0,
        "ink": "#1B4B36",
        "accent": "#2D7556",
        "gold": "#5A9E7E",
        "paper": "#F4FAF6",
        "wash": "#D8EFE2",
        "border": "#B2D8C2",
        "seal_bg": "#235E44",
        "seal_fg": "#F4FAF7",
        "sub_fg": "#2B634B",
        "poem": "绝虑忘思赤子心，归根复命仙人业。",
    },
    {
        "id": "lianqi",
        "name": "炼气期",
        "min_score": 0.0,
        "max_score": 40.0,
        "ink": "#2E3338",
        "accent": "#5A626A",
        "gold": "#8A929A",
        "paper": "#F8F9FA",
        "wash": "#E6E9EC",
        "border": "#CFD5DC",
        "seal_bg": "#484F56",
        "seal_fg": "#F8F9FA",
        "sub_fg": "#575F67",
        "poem": "恍惚之中寻有象，杳冥之内觅真精。",
    },
)
ADAPTIVE_FORMATION_RANK_GRADES = {1: "ACE", 2: "S+", 3: "S"}
EQUIPMENT_RATING_IMAGE_SEND_FAILED = ("装备评级图片已生成，但 QQ/NapCat 拒绝了图片上传。\n"
                                      "建议重启 NapCat。")
EQUIPMENT_RATING_STARTED = "装备评级中，请稍等片刻！"
EQUIPMENT_RATING_TIMELINE_BIN_SIZE = 1.5
EQUIPMENT_RATING_TIMELINE_ROLLING_WINDOW = 10
RATING_LOOP_LIST_KEYWORDS = {"评级列表", "循环列表", "JCL列表", "jcl列表"}
SPECIAL_PVE_KUNGFU_TAGS = {
    10014: "QCPVE",
    10015: "JCPVE",
    10224: "JYPVE",
    10225: "TLPVE",
    10821: "WXPVE",
}
EQUIPMENT_RATING_USAGE = (
    "装备评级使用步骤：\n"
    "1. 先查询属性：属性 <服务器> <角色名> [心法]\n"
    "   若未查到 PVE 装备，可使用：提交属性 <服务器> <角色名> <心法> <茗伊装备导出码>\n"
    "2. 再执行评级：装备评级 <服务器> <角色名/ID> [心法] [评级列表]\n"
    "   或：装备评级 <魔盒配装ID> [评级列表]\n"
    "   没有专用评级循环时，会自动显示可选循环。\n"
    "   例如：装备评级 剑胆琴心 倦收天 太虚剑意\n"
    "3. 查看可直接评级的心法：装备评级支持 或 装备评级支持 <心法名>\n"
    "帮助：装备评级 help"
)
EQUIPMENT_RATING_HELP_KEYWORDS = {"help", "帮助", "？", "?"}
EQUIPMENT_RATING_DISTRIBUTION_PATH = build_path(
    ASSETS,
    ["source", "jx3", "equipment_rating_distribution.json"],
)
ADAPTIVE_ICON_ITEM_NAME_BY_CODE = {
    "FYYD_PHYSICS": "巴山夜雨宴（外攻）",
    "FYYD_MAGIC": "嘉陵月夜宴（内攻）",
    "CA_BANQUET_PHYSICS": "华岳开锋宴（外攻）",
    "CA_BANQUET_MAGIC": "未央宫庭宴（内攻）",
    **{f"FY_CRYSTAL_BANQUET_{attr}": "巴渝珍馐宴（通用）"
       for attr in ("VITALITY", "AGILITY", "SPUNK", "STRENGTH", "SPIRIT")},
    **{f"CA_BANQUET_{attr}": "长安珍馐宴（通用）"
       for attr in ("VITALITY", "AGILITY", "SPUNK", "STRENGTH", "SPIRIT")},
    "BLSZY": "百炼水煮鱼",
    # 苍生铸世起评级与试炼统一使用焠晶；旧 FY_* 熔锭代码在 calculator 中只是 CS_* 焠晶的兼容别名。
    # 本表只用于按物品名查图标：紫色 CS_*_INGOT 在本地 Item.txt 中没有同名物品，借用同系焠晶图标。
    "CS_ATTACK_CRYSTAL": "苍生·坠宵焠晶（攻击）",
    "CS_THERAPY_CRYSTAL": "苍生·絮泊焠晶（疗伤）",
    "CS_WEAPON_DAMAGE_CRYSTAL": "苍生·瀑沙焠晶（武伤）",
    "CS_ATTACK_INGOT": "苍生·坠宵焠晶（攻击）",
    "CS_THERAPY_INGOT": "苍生·絮泊焠晶（疗伤）",
    "CS_WEAPON_DAMAGE_INGOT": "苍生·瀑沙焠晶（武伤）",
    "FY_ATTACK_INGOT_PHYSICS": "苍生·坠宵焠晶（攻击）",
    "FY_ATTACK_INGOT_MAGIC": "苍生·坠宵焠晶（攻击）",
    "FY_THERAPY_INGOT": "苍生·絮泊焠晶（疗伤）",
    "HOME_WINE_FEN_THIRTEEN_DAYS": "汾酒·旬又三",
    "HOME_WINE_GUANWAI_THIRTEEN_DAYS": "关外白酒·旬又三",
    "HOME_WINE_GAOLIANG_THIRTEEN_DAYS": "高粱酒·旬又三",
    "HOME_WINE_ZHUANGYUAN_THIRTEEN_DAYS": "状元红·旬又三",
    "HOME_WINE_NUERHONG_THIRTEEN_DAYS": "女儿红·旬又三",
    "XUFENG_NINGWEI_QIUSHUANG": "煦风·宁为秋霜",
    "XUFENG_YANYAN_YUFEI": "煦风·燕燕于飞",
    "CREATIVE_FOOD_SHENG_LIFE_DOWN_STRAIN": "创意食品·盛",
    "CREATIVE_FOOD_SHENG_LIFE_DOWN_MAGIC_ATTACK": "创意食品·盛",
    "CREATIVE_FOOD_SHENG_LIFE_DOWN_PHYSICS_ATTACK": "创意食品·盛",
    "CREATIVE_FOOD_SHENG_LIFE_DOWN_OVERCOME": "创意食品·盛",
    "CREATIVE_FOOD_SHENG_LIFE_DOWN_CRITICAL": "创意食品·盛",
}
ADAPTIVE_FORMATION_ALIASES = {
    "坦克阵眼": "防御阵",
    "龙皇雪风阵": "凌雪阵",
    "千机百变阵": "天罗阵",
    "苍梧引灵阵": "万灵阵",
    "九宫八卦阵": "气纯阵",
    "万籁金弦阵": "莫问阵",
    "墟海引归阵": "蓬莱阵",
    "北斗七星阵": "剑纯阵",
    "七绝逍遥阵": "花间阵",
    "天鼓雷音阵": "易筋阵",
    "万蛊噬心阵": "毒经阵",
    "横云破锋阵": "刀宗阵",
    "九音惊弦阵": "冰心阵",
    "依山观澜阵": "藏剑阵",
    "流星赶月阵": "惊羽阵",
    "降龙伏虎阵": "丐帮阵",
    "江湖行侠阵": "通用阵",
}
ADAPTIVE_FORMATION_FALLBACK_ICON_IDS = {
    "江湖行侠阵": 22210,
}
ADAPTIVE_DISPLAY_GROUPS = [
    ("food", "食品类", {"辅助食品", "增强食品"}),
    ("medicine", "药品类", {"辅助药品", "增强药品"}),
    ("banquet", "常规宴席", {"常规宴席"}),
    ("home", "家园类（酒 / 香膏 / 创意料理）", {"家园酒", "家园香膏", "创意料理·盛"}),
    ("ingot", "焠晶", {"熔锭", "焠晶"}),
]

def _asset_uri(*parts: str) -> str:
    return Path(build_path(ASSETS, list(parts))).as_uri()

def _load_equipment_rating_distribution() -> dict[str, Any]:
    """读取预计算分布图索引；运行时只做静态资源查找，不做拟合计算。"""
    try:
        payload = json.loads(read(EQUIPMENT_RATING_DISTRIBUTION_PATH))
    except Exception:
        payload = {}
    return payload if isinstance(payload, dict) else {}

async def _render_equipment_rating_help_image():
    html_source = equipment_rating_help_template.replace(
        "__FONT_URI__",
        _asset_uri("font", "PingFangSC-Semibold.otf"),
    )
    return await generate(
        html_source,
        ".guide",
        delay = 800,
        segment = True,
        wait_for_network = True,
        viewport = {
            "width": 980,
            "height": 2550,
        },
    )

SLOT_DISPLAY_ORDER = [4, 3, 8, 12, 10, 11, 5, 9, 6, 7, 2, 0, 1]
SLOT_NAME_OVERRIDES = {"上衣": "衣服"}
MAIN_ATTR_LABELS = {
    "atSpiritBase": "根骨",
    "atStrengthBase": "力道",
    "atAgilityBase": "身法",
    "atSpunkBase": "元气",
    "atVitalityBase": "体质",
}
HIDDEN_DETAIL_ATTRIBUTE_LABELS = {"化劲", "破招"}
HIDDEN_ATTRIBUTE_TEXTS = {
    "atPhysicsShieldBase",
    "atPhysicsshieldBase",
    "atMagicShield",
    "atInvalid",
    "atSInvalid",
    "atSkillEventHandler",
    "atSetEquipmentRecipe",
    "外防",
    "内防",
    "体质",
}
ATTRIBUTE_INCOME_DISPLAY_KEYS = {
    "Physics": (
        "atPhysicsAttackPowerBase",
        "atAllTypeCriticalStrike",
        "atAllTypeCriticalDamagePowerBase",
        "atPhysicsOvercomeBase",
        "atAgilityBase",
        "atStrengthBase",
        "atSpunkBase",
        "atSpiritBase",
        "atVitalityBase",
        "atStrainBase",
    ),
    "Magic": (
        "atMagicAttackPowerBase",
        "atAllTypeCriticalStrike",
        "atAllTypeCriticalDamagePowerBase",
        "atMagicOvercome",
        "atAgilityBase",
        "atStrengthBase",
        "atSpunkBase",
        "atSpiritBase",
        "atVitalityBase",
        "atStrainBase",
    ),
    "Therapy": (
        "atTherapyPowerBase",
        "atSpiritBase",
        "atAllTypeCriticalStrike",
        "atAllTypeCriticalDamagePowerBase",
    ),
}
# 苍生铸世（50 级）基础体质转增益层数除数，与 calculator assets/coefficient.py 的 VITALITY_TO_BUFF_DIVISOR 一致。
TANK_VITALITY_CONVERSION_STEP = 96
TANK_VITALITY_CONVERSION_MAX_STACKS = 100

def _is_hidden_attribute_text(value: Any) -> bool:
    text = str(value or "").strip()
    if not text or text in HIDDEN_ATTRIBUTE_TEXTS:
        return True
    return text.startswith("at") and not get_attr_name(text)

def _short_attribute_text(value: Any) -> str:
    text = str(value or "").strip()
    return get_attr_name(text) or text

def _to_float(value: Any, default: float = 0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default

def _format_number(value: Any) -> str:
    try:
        return f"{int(float(value)):,}"
    except (TypeError, ValueError):
        return "0"

def _format_haste(value: Any, kungfu_id: int = 0) -> str:
    try:
        haste = float(str(value).replace(",", ""))
    except (TypeError, ValueError):
        haste = 0
    return f"{int(haste)} / {_haste_level(haste, kungfu_id)}"

def _format_plain_int(value: Any) -> str:
    try:
        return str(int(float(value)))
    except (TypeError, ValueError):
        return "0"

def _format_signed(value: Any) -> str:
    try:
        return f"{int(float(value)):+,}"
    except (TypeError, ValueError):
        return "+0"

def _format_signed_float(value: Any) -> str:
    number = _to_float(value)
    if abs(number) < 0.05:
        return "+0"
    if abs(number) >= 10000:
        return f"{number / 10000:+.1f}万"
    if abs(number) >= 10:
        return f"{number:+,.0f}"
    return f"{number:+.1f}"

def _format_percent(value: Any) -> str:
    try:
        return f"{float(value):.1f}%"
    except (TypeError, ValueError):
        return "0.0%"

def _format_signed_percent(value: Any) -> str:
    number = _to_float(value)
    if abs(number) < 0.05:
        return "+0.0%"
    return f"{number:+.1f}%"

def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}

def _trial_land_int(value: Any) -> int | None:
    number = _trial_land_float(value)
    return int(number) if number is not None else None

def _trial_land_float(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None

def _trial_land_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}

def _trial_land_item_name(value: Any) -> str:
    if isinstance(value, dict):
        return str(value.get("name") or value.get("label") or value.get("code") or "").strip()
    return str(value or "").strip()

def _trial_land_item_fields(value: Any) -> tuple[str, str]:
    code = str(_as_dict(value).get("code") or "").strip()
    name = _trial_land_item_name(value)
    if not code and isinstance(value, str) and value.strip() in ADAPTIVE_ICON_ITEM_NAME_BY_CODE:
        code = value.strip()
    if code and (not name or name == code):
        name = ADAPTIVE_ICON_ITEM_NAME_BY_CODE.get(code, name or code)
    return name, code

def _trial_land_boss_name_map(bosses: Any) -> dict[str, str]:
    names: dict[str, str] = {}
    for boss in bosses if isinstance(bosses, list) else []:
        if not isinstance(boss, dict):
            continue
        boss_id = str(boss.get("id") or "").strip()
        name = str(boss.get("name") or "").strip()
        if boss_id and name:
            names[boss_id] = name
    return names

def _trial_land_boss_names(stage: Any, boss_names: dict[str, str]) -> list[str]:
    stage_data = _as_dict(stage)
    boss_ids = stage_data.get("selected_boss_ids")
    if not isinstance(boss_ids, list):
        return []
    names = []
    for boss_id in boss_ids:
        normalized_id = str(boss_id or "").strip()
        name = boss_names.get(normalized_id, "")
        if name and name not in names:
            names.append(name)
    return names

def _trial_land_selected_boss_ids(stages: Any) -> list[str]:
    selected: list[str] = []
    for stage_key in ("first", "second"):
        boss_ids = _as_dict(_as_dict(stages).get(stage_key)).get("selected_boss_ids")
        if not isinstance(boss_ids, list):
            continue
        for boss_id in boss_ids:
            normalized_id = str(boss_id or "").strip()
            if normalized_id and normalized_id not in selected:
                selected.append(normalized_id)
    return selected

def _prepare_trial_land_target(raw: Any, boss_names: dict[str, str]) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    floor = _trial_land_int(raw.get("floor"))
    required_dps = _trial_land_int(raw.get("required_dps"))
    gap_dps = _trial_land_int(raw.get("gap_dps"))
    reached = raw.get("reached")
    bottleneck_stage = str(raw.get("bottleneck_stage") or "").strip().lower()
    if (floor is None or floor <= 0 or required_dps is None or required_dps < 0 or gap_dps is None or gap_dps < 0
            or not isinstance(reached, bool) or bottleneck_stage not in {"first", "second", "both"}):
        return None

    gap_percent_raw = raw.get("gap_percent")
    gap_percent = None if gap_percent_raw is None else _trial_land_float(gap_percent_raw)
    if gap_percent is not None and gap_percent < 0:
        return None
    stages = _as_dict(raw.get("stages"))
    first_bosses = _trial_land_boss_names(stages.get("first"), boss_names)[:1]
    second_bosses = _trial_land_boss_names(stages.get("second"), boss_names)[:2]
    if len(first_bosses) != 1 or len(second_bosses) != 2:
        return None

    bottleneck_text = {
        "first": "阶段一",
        "second": "阶段二",
        "both": "两个阶段",
    }[bottleneck_stage]
    return {
        "floor": floor,
        "floor_text": f"第{floor}层",
        "required_dps": required_dps,
        "required_dps_text": _format_number(required_dps),
        "gap_dps": gap_dps,
        "gap_dps_text": _format_number(gap_dps),
        "gap_percent": gap_percent,
        "gap_percent_text": f"+{gap_percent:.2f}%" if gap_percent is not None else "无法换算",
        "reached": reached,
        "status_text": "已达到" if reached else "尚有差距",
        "bottleneck_stage": bottleneck_stage,
        "bottleneck_text": bottleneck_text,
        "selected_boss_ids": _trial_land_selected_boss_ids(stages),
        "first_bosses": first_bosses,
        "second_bosses": second_bosses,
        "route_text": f"{first_bosses[0]} / {' + '.join(second_bosses)}",
    }

def _prepare_trial_land_boss_rows(
    raw: Any,
    *,
    selected_boss_ids: set[str],
    data_max_floor: int | None,
) -> list[dict[str, Any]]:
    rows = []
    for order, boss in enumerate(raw if isinstance(raw, list) else []):
        if not isinstance(boss, dict):
            continue
        boss_id = str(boss.get("id") or "").strip()
        name = str(boss.get("name") or "").strip()
        stage = _trial_land_int(boss.get("stage"))
        max_floor = _trial_land_int(boss.get("max_floor"))
        if not boss_id or not name or stage not in {1, 2} or max_floor is None or max_floor < 0:
            continue

        target_required_dps = _trial_land_int(boss.get("target_required_dps"))
        target_floor_hp = _trial_land_int(boss.get("target_floor_hp"))
        if data_max_floor is not None and data_max_floor > 0:
            progress = max_floor / data_max_floor * 100
            progress_basis = "血量表层数"
        else:
            progress = 0
            progress_basis = "层数"
        progress = round(min(100.0, max(0.0, progress)), 1)
        rows.append(
            {
                "id": boss_id,
                "name": name,
                "stage": stage,
                "stage_text": f"阶段{'一' if stage == 1 else '二'}",
                "max_floor": max_floor,
                "max_floor_text": f"{max_floor}层" if max_floor > 0 else "未通过第1层",
                "progress_percent": progress,
                "progress_percent_text": f"{progress:.1f}%",
                "progress_basis": progress_basis,
                "selected": boss_id in selected_boss_ids,
                "target_required_dps": target_required_dps,
                "target_required_dps_text":
                _format_number(target_required_dps) if target_required_dps is not None else "",
                "target_floor_hp": target_floor_hp,
                "target_floor_hp_text": _format_number(target_floor_hp) if target_floor_hp is not None else "",
                "_order": order,
            },
        )
    rows.sort(key = lambda item: (item["stage"], item["_order"]))
    for item in rows:
        item.pop("_order", None)
    return rows

TRIAL_LAND_ATTRIBUTE_LABELS = {
    "atPhysicsAttackPowerBase": "外攻",
    "atMagicAttackPowerBase": "内攻",
    "atAllTypeCriticalStrike": "会心",
    "atAllTypeCriticalDamagePowerBase": "会效",
    "atPhysicsOvercomeBase": "破防",
    "atMagicOvercome": "破防",
    "atAgilityBase": "身法",
    "atStrengthBase": "力道",
    "atSpunkBase": "元气",
    "atSpiritBase": "根骨",
    "atVitalityBase": "体质",
    "atStrainBase": "无双",
}

def _prepare_trial_land_attribute_incomes(raw: Any, target: dict[str, Any] | None) -> list[dict[str, Any]]:
    gap_dps = int(target["gap_dps"]) if target is not None else None
    reached = bool(target["reached"]) if target is not None else False
    incomes = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict) or str(item.get("metric_key") or "") != "raw_dps":
            continue
        attribute_key = str(item.get("attribute_key") or "").strip()
        if attribute_key == "atSurplusValueBase":
            continue
        dps_per_100 = _trial_land_float(item.get("dps_per_100"))
        dps_per_point = _trial_land_float(item.get("dps_per_point"))
        dps_per_enchant = _trial_land_float(item.get("dps_per_sample"))
        sample_value = _trial_land_int(item.get("sample_value"))
        label = TRIAL_LAND_ATTRIBUTE_LABELS.get(attribute_key) or get_attr_name(attribute_key)
        if not attribute_key or not label or sample_value is None or sample_value <= 0:
            continue
        if dps_per_point is None and dps_per_100 is not None:
            dps_per_point = dps_per_100 / 100
        if dps_per_enchant is None and dps_per_point is not None:
            dps_per_enchant = dps_per_point * sample_value
        if dps_per_enchant is None:
            continue
        if dps_per_point is None:
            dps_per_point = dps_per_enchant / sample_value
        if target is None:
            points_needed = None
            points_needed_text = "待目标数据"
        elif reached or gap_dps == 0:
            points_needed = 0
            points_needed_text = "已达标"
        elif dps_per_point > 0:
            points_needed = math.ceil(cast(int, gap_dps) / dps_per_point)
            points_needed_text = f"约 {_format_number(points_needed)} 点"
        else:
            points_needed = None
            points_needed_text = "无法估算"
        incomes.append(
            {
                "attribute_key": attribute_key,
                "label": label,
                "sample_value": sample_value,
                "sample_value_text": _format_number(sample_value),
                "dps_per_enchant": dps_per_enchant,
                "dps_per_enchant_text": f"{dps_per_enchant:+,.0f}",
                "value_text": f"每附魔约 {dps_per_enchant:+,.0f} DPS",
                "points_needed": points_needed,
                "points_needed_text": points_needed_text,
            },
        )
    incomes.sort(key = lambda item: item["dps_per_enchant"], reverse = True)
    max_income = max((max(0.0, item["dps_per_enchant"]) for item in incomes), default = 0.0)
    for index, item in enumerate(incomes):
        bar_percent = max(0.0, item["dps_per_enchant"]) / max_income * 100 if max_income > 0 else 0.0
        item["bar_percent"] = round(bar_percent, 1)
        item["bar_width"] = f"{bar_percent:.1f}%"
        item["is_top"] = index == 0
    return incomes

def _trial_land_summary_metrics(
    *,
    max_floor_text: str,
    expected_dps: int,
    capped: bool,
    target: dict[str, Any] | None,
    wine_locked_for_haste: bool,
    haste_locked_slots: set[str] | None = None,
    target_level: int = CURRENT_LEVEL + 4,
) -> list[dict[str, str]]:
    if target is None:
        target_metric = (
            {
                "key": "target_gap",
                "label": "数据上限",
                "value": "已达到",
                "detail": "旧 calculator 未返回目标门槛",
                "state": "ok",
            } if capped else {
                "key": "target_gap",
                "label": "下一目标",
                "value": "待计算",
                "detail": "当前 calculator 未返回目标差距",
                "state": "muted",
            }
        )
    else:
        reached = bool(target["reached"])
        target_metric = {
            "key": "target_gap",
            "label": f"到 {target['floor']} 层",
            "value": "已达到" if reached else target["gap_percent_text"],
            "detail": "无需额外DPS" if reached else f"还差 {target['gap_dps_text']} DPS",
            "state": "ok" if reached else "warning",
        }
    locked_slots = haste_locked_slots if haste_locked_slots is not None else ({"wine"} if wine_locked_for_haste else set())
    if locked_slots:
        haste_detail = "加速配置已锁定" if locked_slots != {"wine"} else "加速酒已锁定"
    else:
        haste_detail = "主属性酒已锁定"
    return [
        {
            "key":
            "max_floor",
            "label":
            "最高可通关",
            "value":
            max_floor_text,
            "detail": (
                "已达到血量表上限" if capped else
                (f"{target['floor']}层目标：{target['bottleneck_text']}瓶颈" if target is not None else "按三首领通关规则")
            ),
            "state":
            "ok",
        },
        {
            "key": "expected_dps",
            "label": f"试炼预期DPS（{target_level}级首领）",
            "value": _format_number(expected_dps),
            "detail": haste_detail,
            "state": "default",
        },
        target_metric,
    ]

def _trial_land_optimization_steps(
    target: dict[str, Any] | None,
    attribute_incomes: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    if target is None:
        return []
    reached = bool(target["reached"])
    positive_incomes = [item for item in attribute_incomes if item["dps_per_enchant"] > 0]
    best_income = positive_incomes[0] if positive_incomes else None
    second_income = positive_incomes[1] if len(positive_incomes) > 1 else None
    if best_income is None:
        priority_text = "暂无可靠属性优先级"
    elif second_income is None:
        priority_text = f"优先{best_income['label']}"
    else:
        priority_text = f"优先{best_income['label']}，其次{second_income['label']}"
    route_detail = f"阶段一选 {target['first_bosses'][0]}；阶段二选 {'、'.join(target['second_bosses'])}"
    if reached:
        return [
            {
                "key": "threshold",
                "index": 1,
                "title": f"维持{target['bottleneck_text']}阈值",
                "value": f"当前已满足 {target['required_dps_text']} DPS",
                "detail": route_detail,
                "state": "ok",
            },
            {
                "key": "route",
                "index": 2,
                "title": "保持锁定首领路线",
                "value": target["route_text"],
                "detail": "三个首领均按当前试炼增益计算",
                "state": "ok",
            },
            {
                "key": "attribute",
                "index": 3,
                "title": "属性无需为通关额外堆叠",
                "value": "当前试炼预期DPS已达标",
                "detail": "保持锁定增益和循环稳定性即可",
                "state": "ok",
            },
        ]

    if best_income is not None:
        attribute_value = f"{best_income['label']}{best_income['points_needed_text']}"
        if second_income is not None:
            attribute_value += f"，或{second_income['label']}{second_income['points_needed_text']}"
        attribute_detail = "按当前样本边际收益线性估算"
        attribute_state = "warning"
    else:
        attribute_value = "暂无可靠属性样本"
        attribute_detail = "建议先提升整体装分后重新评级"
        attribute_state = "muted"
    return [
        {
            "key": "threshold",
            "index": 1,
            "title": f"补齐{target['bottleneck_text']}阈值",
            "value": f"目标门槛 {target['required_dps_text']} DPS",
            "detail": route_detail,
            "state": "warning",
        },
        {
            "key": "dps_gap",
            "index": 2,
            "title": f"提高 {target['gap_dps_text']} DPS",
            "value":
            (f"相对当前约 {target['gap_percent_text']}" if target["gap_percent"] is not None else "当前DPS为 0，暂无法换算比例"),
            "detail": "以试炼预期DPS为准",
            "state": "warning",
        },
        {
            "key": "attribute",
            "index": 3,
            "title": priority_text,
            "value": attribute_value,
            "detail": attribute_detail,
            "state": attribute_state,
        },
    ]

def _prepare_trial_land(raw: Any) -> dict[str, Any] | None:
    if raw is None:
        return None
    if not isinstance(raw, dict):
        return {
            "status": "failed",
            "message": "试炼之地预估返回格式异常，已跳过展示。",
        }

    status = str(raw.get("status") or "").strip().lower().replace("-", "_").replace(" ", "_")
    if status in {"not_applicable", "not_applicable_to_role", "skipped", "disabled"}:
        return None
    if status != "ok":
        warnings = raw.get("warnings")
        warning = next(
            (str(item).strip() for item in warnings if str(item).strip()),
            "",
        ) if isinstance(warnings, list) else ""
        message = str(raw.get("message") or warning or "试炼之地预估暂不可用。").strip()
        if len(message) > 120:
            message = message[:117] + "..."
        return {
            "status": "failed",
            "message": message,
        }

    metric = str(raw.get("metric") or "").strip().lower()
    dps = _trial_land_int(raw.get("dps"))
    max_floor = _trial_land_int(raw.get("max_floor"))
    if metric != "raw_dps" or dps is None or dps < 0 or max_floor is None or max_floor < 0:
        return {
            "status": "failed",
            "message": "试炼之地预估数据不完整，已跳过展示。",
        }

    stages = _as_dict(raw.get("stages"))
    boss_names = _trial_land_boss_name_map(raw.get("bosses"))
    first_bosses = _trial_land_boss_names(stages.get("first"), boss_names)[:1]
    second_bosses = _trial_land_boss_names(stages.get("second"), boss_names)[:2]
    if len(first_bosses) != 1 or len(second_bosses) != 2:
        return {
            "status": "failed",
            "message": "试炼之地预估缺少推荐首领，已跳过展示。",
        }
    capped = _trial_land_bool(raw.get("capped"))
    max_floor_text = f"{max_floor}层" if max_floor > 0 else "未通过第1层"
    target = _prepare_trial_land_target(raw.get("target"), boss_names)
    selected_boss_ids = set(
        target["selected_boss_ids"] if target is not None else _trial_land_selected_boss_ids(stages),
    )
    data_max_floor = _trial_land_int(_as_dict(raw.get("data")).get("max_floor"))
    boss_rows = _prepare_trial_land_boss_rows(
        raw.get("bosses"),
        selected_boss_ids = selected_boss_ids,
        data_max_floor = data_max_floor,
    )
    attribute_incomes = _prepare_trial_land_attribute_incomes(raw.get("attribute_incomes"), target)
    buffs = _as_dict(raw.get("buffs"))
    haste_info = _as_dict(raw.get("haste"))
    wine_locked_for_haste = _trial_land_bool(haste_info.get("wine_locked_for_haste"))
    raw_locked_slots = haste_info.get("locked_slots")
    if isinstance(raw_locked_slots, list):
        haste_locked_slots = {str(slot).strip() for slot in raw_locked_slots if str(slot).strip()}
    else:
        haste_locked_slots = {"wine"} if wine_locked_for_haste else set()
    selected = _as_dict(buffs.get("selected"))

    def _build_trial_consumable_item(
        key: str,
        label: str,
        name: str,
        code: str,
        group: str,
        *,
        locked_for_haste: bool = False,
    ) -> dict[str, Any]:
        return {
            "key": key,
            "label": label,
            "name": name,
            "code": code,
            "group": group,
            "locked_for_haste": locked_for_haste,
            "icon": _adaptive_icon({
                "name": name,
                "codes": [code] if code else [],
            }, ),
        }

    consumables = []
    for key, label in (
        ("wine", "酒"),
        ("creative_food", "创意料理"),
        ("ointment", "香膏"),
    ):
        raw_item = selected.get(key)
        name, code = _trial_land_item_fields(raw_item)
        name = name or "未提供"
        consumables.append(
            _build_trial_consumable_item(
                key,
                label,
                name,
                code,
                "择优增益",
                locked_for_haste = key in haste_locked_slots,
            ),
        )
    main_food_item: dict[str, Any] | None = None
    main_medicine_item: dict[str, Any] | None = None
    fixed_consumables = []
    fixed_buffs = buffs.get("fixed")
    for index, item in enumerate(fixed_buffs if isinstance(fixed_buffs, list) else []):
        name, code = _trial_land_item_fields(item)
        if not name:
            continue
        if code.startswith("FY_FOOD_") or (not code and "羹" in name):
            if main_food_item is None:
                main_food_item = _build_trial_consumable_item(
                    "main_food",
                    "辅助食品",
                    name,
                    code,
                    "食品类",
                )
            continue
        if code.startswith("FY_MEDICINE_") or (not code and "五气" in name):
            if main_medicine_item is None:
                main_medicine_item = _build_trial_consumable_item(
                    "main_medicine",
                    "辅助药品",
                    name,
                    code,
                    "药品类",
                )
            continue
        if code == "BLSZY" or "百炼水煮鱼" in name:
            base_key = "fish"
            label = "百炼水煮鱼"
            display_order = 2
        elif "INGOT" in code or code.startswith("CS_") or "熔锭" in name or "焠晶" in name:
            base_key = "ingot"
            label = "焠晶" if ("焠晶" in name or code.endswith("_CRYSTAL")) else "熔锭"
            display_order = 1
        else:
            base_key = f"fixed_{index + 1}"
            label = "固定增益"
            display_order = index + 3
        key = base_key
        if any(existing["key"] == key for existing in fixed_consumables):
            key = f"{base_key}_{index + 1}"
        fixed_entry = _build_trial_consumable_item(key, label, name, code, "固定增益")
        fixed_entry["_display_order"] = display_order
        fixed_consumables.append(fixed_entry)
    fixed_consumables.sort(key = lambda item: item["_display_order"])
    for item in fixed_consumables:
        item.pop("_display_order", None)

    if main_food_item is None and selected.get("main_food"):
        name, code = _trial_land_item_fields(selected.get("main_food"))
        if name:
            main_food_item = _build_trial_consumable_item("main_food", "辅助食品", name, code, "食品类")
    if main_medicine_item is None and selected.get("main_medicine"):
        name, code = _trial_land_item_fields(selected.get("main_medicine"))
        if name:
            main_medicine_item = _build_trial_consumable_item("main_medicine", "辅助药品", name, code, "药品类")

    enhance_food_item: dict[str, Any] | None = None
    if selected.get("enhance_food"):
        name, code = _trial_land_item_fields(selected.get("enhance_food"))
        if name:
            enhance_food_item = _build_trial_consumable_item(
                "enhance_food",
                "增强食品",
                name,
                code,
                "食品类",
                locked_for_haste = "enhance_food" in haste_locked_slots,
            )
    enhance_medicine_item: dict[str, Any] | None = None
    if selected.get("enhance_medicine"):
        name, code = _trial_land_item_fields(selected.get("enhance_medicine"))
        if name:
            enhance_medicine_item = _build_trial_consumable_item(
                "enhance_medicine",
                "增强药品",
                name,
                code,
                "药品类",
                locked_for_haste = "enhance_medicine" in haste_locked_slots,
            )

    food_items = [item for item in (main_food_item, enhance_food_item) if item is not None]
    medicine_items = [item for item in (main_medicine_item, enhance_medicine_item) if item is not None]
    pill_groups = []
    if food_items:
        pill_groups.append({"key": "food", "label": "食品类", "items": food_items})
    if medicine_items:
        pill_groups.append({"key": "medicine", "label": "药品类", "items": medicine_items})
    pill_consumables = [*food_items, *medicine_items]

    target_level = (
        _trial_land_int(raw.get("target_level"))
        or _trial_land_int(_as_dict(raw.get("data")).get("target_level"))
        or (CURRENT_LEVEL + 4)
    )
    sample_values = {
        int(item["sample_value"]) for item in attribute_incomes if item.get("sample_value")
    }
    income_caption = (
        f"每 {next(iter(sample_values))} 点附魔收益" if len(sample_values) == 1 else "每附魔属性收益"
    )
    return {
        "status":
        "ok",
        "max_floor":
        max_floor,
        "max_floor_text":
        max_floor_text,
        "target_level":
        target_level,
        "income_caption":
        income_caption,
        "raw_dps":
        dps,
        "raw_dps_text":
        _format_number(dps),
        "expected_dps_text":
        _format_number(dps),
        "capped":
        capped,
        "first_bosses":
        first_bosses,
        "second_bosses":
        second_bosses,
        "target_available":
        target is not None,
        "target":
        target,
        "summary_metrics":
        _trial_land_summary_metrics(
            max_floor_text = max_floor_text,
            expected_dps = dps,
            capped = capped,
            target = target,
            wine_locked_for_haste = wine_locked_for_haste,
            haste_locked_slots = haste_locked_slots,
            target_level = target_level,
        ),
        "boss_rows":
        boss_rows,
        "boss_rows_complete":
        len(boss_rows) == 9,
        "optimization_steps":
        _trial_land_optimization_steps(target, attribute_incomes),
        "attribute_incomes":
        attribute_incomes,
        "fixed_consumables":
        fixed_consumables,
        "consumables":
        consumables,
        "consumable_items": [*consumables, *fixed_consumables],
        "pill_consumables":
        pill_consumables,
        "pill_groups":
        pill_groups,
    }

def _equipment_rating_timeline_loop_payload(meta: dict[str, Any]) -> dict[str, Any] | None:
    jcl = _as_dict(meta.get("jcl"))
    weapon = str(jcl.get("weapon") or "").strip()
    haste = str(jcl.get("haste") or "").strip()
    loop_name = str(jcl.get("raw_loop") or "").strip()
    if not weapon or not haste or not loop_name:
        return None
    selected_loop = _as_dict(meta.get("jcl_loop"))
    user_id = int(_to_float(selected_loop.get("user_id")))
    payload = {
        "name": str(meta.get("loop_name") or loop_name),
        "index": 1,
        "weapon": weapon,
        "haste": haste,
        "loop": loop_name,
        "user_id": user_id,
    }
    if str(meta.get("jcl_source") or "") == "rating_jcl":
        payload["source"] = "rating_jcl"
    return payload

async def _request_equipment_rating_timeline(
    rating_data: dict[str, Any],
    rating_payload: dict[str, Any],
) -> dict[str, Any] | None:
    meta = _as_dict(rating_data.get("meta"))
    adaptive = _as_dict(rating_data.get("adaptive_consumables"))
    if adaptive.get("status") != "ok":
        return None
    full_income = [str(code) for code in adaptive.get("full_income_codes") or [] if str(code)]
    if not full_income:
        return None
    loop_payload = _equipment_rating_timeline_loop_payload(meta)
    if loop_payload is None:
        return None
    payload = {
        "kungfu_id": int(_to_float(meta.get("kungfu_id"))),
        "jcl_data": normalize_calculator_jcl_data(rating_payload.get("jcl_data") or []),
        "loops": [loop_payload],
        "full_income": full_income,
        "user_id": int(loop_payload.get("user_id") or 0),
        "bin_size": EQUIPMENT_RATING_TIMELINE_BIN_SIZE,
        "rolling_window": EQUIPMENT_RATING_TIMELINE_ROLLING_WINDOW,
        "rating_replay": True,
    }
    try:
        response = await Request(
            f"{Config.jx3.api.calculator_url}/damage_timeline",
            params = payload,
        ).post(
            timeout = 120,
        )
        result = response.json()
    except Exception as exc:
        logger.warning(f"装备评级循环曲线生成失败：{exc}")
        return None
    if result.get("code") != 200:
        logger.warning(f"装备评级循环曲线生成失败：{result.get('msg') or 'calculator 返回失败'}")
        return None
    data = result.get("data")
    return data if isinstance(data, dict) else None

def _prepare_rating_timeline(timeline_data: dict[str, Any] | None, *, wide: bool = False) -> dict[str, Any] | None:
    if not isinstance(timeline_data, dict):
        return None
    series_list = [series for series in timeline_data.get("series") or [] if isinstance(series, dict)]
    if not series_list:
        return None
    bin_size = _to_float(timeline_data.get("bin_size"), EQUIPMENT_RATING_TIMELINE_BIN_SIZE)
    width = 940 if wide else 460
    height = 148 if wide else 142
    chart = _chart_svg(
        series_list,
        "damage_per_second_bin",
        ["#2F6BFF"],
        f"每{bin_size:g}秒伤害量" if bin_size != 1 else "每秒伤害量",
        width,
        height,
        True,
        buff_overlays = timeline_data.get("buff_overlays") or [],
        stroke_width = 2.5 if wide else 3,
        compact_overlays = True,
    )
    if not chart:
        return None
    series = series_list[0]
    adjusted = _as_dict(series.get("adjusted"))
    phase_pills: list[dict[str, str]] = []
    if wide:
        bins = [b for b in (adjusted.get("bins") or []) if isinstance(b, dict)]
        cum_bins = [c for c in (adjusted.get("cumulative_dps_bins") or []) if isinstance(c, dict)]
        cum_source = cum_bins if cum_bins else bins
        cum_time_offset = 1.0 if cum_bins else bin_size
        max_val = max((_to_float(b.get("damage_per_second_bin")) for b in bins), default = 1.0)
        max_val = max(max_val, 1.0)
        max_bin_sec = max((_to_float(b.get("second")) for b in bins), default = 0.0)
        battle_sec = _to_float(adjusted.get("battle_time"))
        term_sec = max(1.0, max_bin_sec, battle_sec)
        max_sec = term_sec + max(5.0, term_sec * 0.04)

        cum_pts = [
            (
                min(term_sec, _to_float(c.get("second")) + cum_time_offset) / max_sec * width,
                max(2.0, min(float(height), height - (_to_float(c.get("cumulative_dps")) * bin_size) / max_val * height)),
            )
            for c in cum_source
            if (_to_float(c.get("second")) + cum_time_offset) >= 3.0
        ]
        if len(cum_pts) >= 2:
            cum_path = (
                f'<path d="{_smooth_path(cum_pts)}" fill="none" stroke="#0D9488" '
                f'stroke-width="2" stroke-dasharray="6 4" opacity="0.88"/>'
            )
            chart = chart.replace("</svg>", f"{cum_path}</svg>", 1)
            legend_item = (
                '<span class="chart-legend-item">'
                '<i class="chart-legend-line" style="border-top:2px dashed #0D9488;"></i>累计均值收敛'
                "</span>"
            )
            if 'class="chart-legend">' in chart:
                chart = chart.replace('class="chart-legend">', f'class="chart-legend">{legend_item}', 1)

        peak_bin = max(bins, key = lambda b: _to_float(b.get("damage_per_second_bin")), default = {})
        peak_rate = _to_float(peak_bin.get("damage_per_second_bin")) / max(bin_size, 0.1)
        peak_sec = _to_float(peak_bin.get("second"))

        phase_pills.append(
            {"label": "瞬间峰值", "value": f"{_format_compact_number(peak_rate)}/s", "note": f"@{peak_sec:g}s"},
        )
        cumulative_damage = {
            int(_to_float(item.get("second"))) + 1: _to_float(item.get("cumulative_damage"))
            for item in cum_bins
        }
        cumulative_damage[0] = 0.0
        window_ends = (
            end for end in sorted(cumulative_damage)
            if 10 <= end <= battle_sec and end - 10 in cumulative_damage
        )
        peak_end = max(
            window_ends,
            key = lambda end: cumulative_damage[end] - cumulative_damage[end - 10],
            default = None,
        )
        if peak_end is not None:
            peak_start = peak_end - 10
            peak_dps = (cumulative_damage[peak_end] - cumulative_damage[peak_start]) / 10
            phase_pills.append(
                {"label": "10秒最高窗", "value": f"{_format_compact_number(peak_dps)}/s", "note": f"@{peak_start}–{peak_end}s"},
            )
        if battle_sec >= 15 and 15 in cumulative_damage:
            opener_dps = cumulative_damage[15] / 15
            phase_pills.append(
                {"label": "起手15秒", "value": f"{_format_compact_number(opener_dps)}/s", "note": "0–15s"},
            )
        phase_pills.append(
            {"label": "全程总伤", "value": _format_compact_number(adjusted.get("total_damage")), "note": f"秒伤 {_format_compact_number(adjusted.get('dps'))}"},
        )
    return {
        "chart": chart,
        "loop_name": str(series.get("loop_name") or "评级循环"),
        "dps": _format_compact_number(adjusted.get("dps")),
        "total_damage": _format_compact_number(adjusted.get("total_damage")),
        "phase_pills": phase_pills,
    }

def _equipment_rating_adaptive_dps(data: dict[str, Any]) -> int:
    if _as_dict(data.get("meta")).get("rating_model") == "xiangzhi_policy_v1":
        return round(1_000_000 * _to_float(_as_dict(data.get("summary")).get("rank_coefficient")))
    adaptive = _as_dict(data.get("adaptive_consumables"))
    if adaptive.get("status") != "ok":
        return 0
    return int(_to_float(adaptive.get("dps")))

def _equipment_rating_rank_label(data: dict[str, Any]) -> str:
    summary_data = data.get("summary")
    meta_data = data.get("meta")
    summary = summary_data if isinstance(summary_data, dict) else {}
    meta = meta_data if isinstance(meta_data, dict) else {}
    metric = str(summary.get("metric") or meta.get("metric") or "").strip()
    if metric == "xiangzhi_policy_v1":
        return "治疗能力排名"
    if metric == "therapy_ruin_capacity":
        return "承压排名"
    return "伤害排名"

def _equipment_rating_rank_jcl_key(meta: dict[str, Any]) -> str:
    jcl = _as_dict(meta.get("jcl"))
    selected_loop = _as_dict(meta.get("jcl_loop"))
    rating_model = str(meta.get("rating_model") or "").strip()
    if rating_model == "xiangzhi_policy_v1":
        return json.dumps([rating_model, meta.get("season"), meta.get("rank_version")], ensure_ascii=False)
    if rating_model == "therapy_ruin":
        payload = {
            "rating_model": rating_model,
            "model_name": str(meta.get("loop_name") or "").strip(),
        }
        # 承压模型没有随赛季变化的 JCL 文件名，按 calculator 返回的赛季分榜，避免新旧赛季承压能力混排。
        season = str(meta.get("season") or "").strip()
        if season:
            payload["season"] = season
        return json.dumps(payload, ensure_ascii = False, sort_keys = True, separators = (",", ":"))
    weapon = str(jcl.get("weapon") or "").strip()
    haste = str(jcl.get("haste") or "").strip()
    loop_name = str(jcl.get("raw_loop") or jcl.get("loop") or meta.get("loop_name") or "").strip()
    if not loop_name:
        return ""
    payload = {
        "weapon": weapon,
        "haste": haste,
        "loop": loop_name,
        "source": str(meta.get("jcl_source") or selected_loop.get("source") or "").strip(),
        "user_id": int(_to_float(selected_loop.get("user_id"))),
    }
    return json.dumps(payload, ensure_ascii = False, sort_keys = True, separators = (",", ":"))

def _equipment_rating_rank_jcl_name(meta: dict[str, Any]) -> str:
    jcl = _as_dict(meta.get("jcl"))
    weapon = str(jcl.get("weapon") or "").strip()
    haste = str(jcl.get("haste") or "").strip()
    loop_name = str(jcl.get("raw_loop") or jcl.get("loop") or meta.get("loop_name") or "").strip()
    prefix = f"{weapon}{haste}".strip()
    if prefix and loop_name:
        return f"{prefix}_{loop_name}"
    return loop_name or str(meta.get("loop_name") or "评级专用循环")

def _same_equipment_rating_role(
    record: EquipmentRatingDpsRank, server_name: str, role_id: str, global_role_id: int
) -> bool:
    if global_role_id > 0 and int(record.global_role_id or 0) == global_role_id:
        return True
    return bool(role_id) and record.server_name == server_name and record.role_id == role_id

def _record_equipment_rating_rank(
    data: dict[str, Any],
    role_name: str,
    server_name: str,
    role_id: str,
    global_role_id: int,
) -> dict[str, Any] | None:
    meta = _as_dict(data.get("meta"))
    kungfu_id = int(_to_float(meta.get("kungfu_id")))
    dps = _equipment_rating_adaptive_dps(data)
    jcl_key = _equipment_rating_rank_jcl_key(meta)
    if kungfu_id <= 0 or dps <= 0 or not jcl_key:
        return None

    records = rank_db.where_all(
        EquipmentRatingDpsRank(),
        "kungfu_id = ? AND jcl_key = ?",
        kungfu_id,
        jcl_key,
        default = [],
    ) or []
    same_role_records = [
        record for record in records if isinstance(record, EquipmentRatingDpsRank)
        and _same_equipment_rating_role(record, server_name, role_id, global_role_id)
    ]
    current = same_role_records[0] if same_role_records else EquipmentRatingDpsRank()
    for duplicate in same_role_records[1:]:
        if duplicate.id is not None:
            rank_db.delete(EquipmentRatingDpsRank(), "id = ?", duplicate.id)

    current.role_name = role_name
    current.server_name = server_name
    current.role_id = role_id
    current.global_role_id = global_role_id
    current.kungfu_id = kungfu_id
    current.jcl_key = jcl_key
    current.jcl_name = _equipment_rating_rank_jcl_name(meta)
    current.dps = dps
    current.timestamp = Time().raw_time
    rank_db.save(current)

    ranking_records = rank_db.where_all(
        EquipmentRatingDpsRank(),
        "kungfu_id = ? AND jcl_key = ?",
        kungfu_id,
        jcl_key,
        default = [],
    ) or []
    valid_records = [
        record for record in ranking_records if isinstance(record, EquipmentRatingDpsRank) and int(record.dps or 0) > 0
    ]
    if not valid_records:
        return None
    rank = 1 + sum(1 for record in valid_records if int(record.dps or 0) > dps)
    return {
        "rank": rank,
        "total": len(valid_records),
        "text": f"{_equipment_rating_rank_label(data)} 第 {rank} / {len(valid_records)}",
    }

def record_equipment_rating_rank(
    data: dict[str, Any],
    role_name: str,
    server_name: str,
    role_id: str,
    global_role_id: int,
) -> dict[str, Any] | None:
    return _record_equipment_rating_rank(data, role_name, server_name, role_id, global_role_id)

async def _fetch_supported_equipment_rating_data(timeout: int = 8) -> dict[str, Any] | str:
    try:
        response = await Request(f"{Config.jx3.api.calculator_url}/equipment_rating/kungfus").get(timeout = timeout)
        if response.status_code == 404:
            return "装备评级支持心法查询失败：calculator 尚未加载支持心法接口，请重启 calculator 后重试。"
        if response.status_code >= 400:
            return f"装备评级支持心法查询失败：calculator 返回 HTTP {response.status_code}。"
        result = response.json()
    except Exception as exc:
        return f"装备评级支持心法查询失败：{exc}"
    if result.get("code") != 200:
        return result.get("msg", "装备评级支持心法查询失败。")
    return result.get("data") or {}

def _supported_kungfu_name(item: dict[str, Any]) -> str:
    kungfu_id = item.get("kungfu_id", 0)
    kungfu = Kungfu.with_internel_id(kungfu_id, convert_to_pc = True)
    return str(item.get("name") or kungfu.name or "未知心法")

def _supported_kungfu_school(item: dict[str, Any]) -> str:
    kungfu = Kungfu.with_internel_id(item.get("kungfu_id", 0), convert_to_pc = True)
    return kungfu.school or "其他"

def _selected_rating_loop_text(item: dict[str, Any]) -> str:
    if item.get("rating_model") == "therapy_ruin":
        return "不需要 JCL"
    selected = item.get("selected") or {}
    parts = [
        str(selected.get("weapon") or "").strip(),
        str(selected.get("haste") or "").strip(),
        str(selected.get("loop") or "").strip(),
    ]
    return " · ".join(part for part in parts if part) or "未指定循环"

def _selected_jcl_record(item: dict[str, Any]) -> dict[str, Any]:
    selected = item.get("selected") or {}
    record = selected.get("jcl_record") or item.get("jcl_record") or {}
    return record if isinstance(record, dict) else {}

def _format_jcl_record_brief(item: dict[str, Any]) -> str:
    if item.get("rating_model") == "therapy_ruin":
        season = str(item.get("season") or "").strip()
        if season:
            return season
    record = _selected_jcl_record(item)
    season = str(record.get("season") or "").strip()
    return season or "未标注"

def _format_jcl_record_detail_lines(item: dict[str, Any]) -> list[str]:
    if item.get("rating_model") == "therapy_ruin":
        record = _selected_jcl_record(item)
        note = str(record.get("note") or "").strip()
        lines = ["评级模型：奶妈承压模型"]
        if note:
            lines.append(f"模型备注：{note}")
        return lines
    record = _selected_jcl_record(item)
    season = str(record.get("season") or "").strip()
    recorded_at = str(record.get("recorded_at") or "").strip()
    note = str(record.get("note") or "").strip()

    lines = [f"JCL记录：【{season or '未标注'}】"]
    if recorded_at:
        lines.append(f"记录时间：{recorded_at}")
    if note:
        lines.append(f"JCL备注：{note}")
    return lines

def _find_supported_kungfu(kungfus: list[dict[str, Any]], kungfu_id: int) -> dict[str, Any] | None:
    for item in kungfus:
        if int(item.get("kungfu_id", 0)) == kungfu_id:
            return item
    for item in kungfus:
        if kungfu_id in [int(mobile_id) for mobile_id in item.get("mobile_ids") or []]:
            return item
    return None

async def get_equipment_rating_support_status(kungfu_id: int) -> bool | None:
    data = await _fetch_supported_equipment_rating_data(timeout = 2)
    if isinstance(data, str):
        return None
    kungfus = data.get("kungfus") or []
    return _find_supported_kungfu(kungfus, kungfu_id) is not None

async def is_equipment_rating_supported_kungfu(kungfu_id: int) -> bool:
    return await get_equipment_rating_support_status(kungfu_id) is True

async def _equipment_rating_needs_loop_selection(kungfu_id: int) -> bool:
    return (Kungfu.with_internel_id(kungfu_id).abbr != "N"
            and await get_equipment_rating_support_status(kungfu_id) is False)

def _supported_kungfu_sort_key(item: dict[str, Any]) -> int:
    try:
        return int(item.get("kungfu_id") or 0)
    except (TypeError, ValueError):
        return 0

def _season_group_sort_key(group: tuple[str, list[dict[str, Any]]]) -> tuple[int, int]:
    season, items = group
    current_season = ""
    for item in items:
        if item.get("rating_model") == "therapy_ruin":
            current_season = str(item.get("season") or "").strip()
        else:
            record = _selected_jcl_record(item)
            current_season = str(record.get("current_season") or "").strip()
        if current_season:
            break
    min_kungfu_id = min(_supported_kungfu_sort_key(item) for item in items)
    return (0 if season == current_season else 1, min_kungfu_id)

def _format_supported_kungfu_list(data: dict[str, Any]) -> str:
    kungfus = data.get("kungfus") or []
    if not kungfus:
        return "当前没有可直接评级的心法。可发起装备评级查看可选循环。"
    season_groups: dict[str, list[dict[str, Any]]] = {}
    for item in sorted(kungfus, key = _supported_kungfu_sort_key):
        season = _format_jcl_record_brief(item)
        season_groups.setdefault(season, []).append(item)

    lines = [f"当前可直接评级的心法共 {len(kungfus)} 个："]
    for season, items in sorted(season_groups.items(), key = _season_group_sort_key):
        lines.append(f"【{season}】")
        school_groups: dict[str, list[dict[str, Any]]] = {}
        for item in items:
            school_groups.setdefault(_supported_kungfu_school(item), []).append(item)
        for school, school_items in sorted(
                school_groups.items(),
                key = lambda group: min(_supported_kungfu_sort_key(item) for item in group[1]),
        ):
            names = "、".join(
                _supported_kungfu_name(item) for item in sorted(school_items, key = _supported_kungfu_sort_key)
            )
            lines.append(f"{school}：{names}")
    lines.append("查询单个心法：装备评级支持 <心法名>")
    lines.append("装备评级使用示例：装备评级 剑胆琴心 倦收天 剑纯")
    return "\n".join(lines)

def _format_supported_kungfu_detail(item: dict[str, Any]) -> str:
    selected = item.get("selected") or {}
    if item.get("rating_model") == "xiangzhi_policy_v1":
        return "装备评级支持：长歌·相知\n染魂、英雄拔剑、藤蔓三项等权，基准配装为「我的相知」。"
    if item.get("rating_model") == "therapy_ruin":
        lines = [
            f"装备评级支持：{_supported_kungfu_school(item)}·{_supported_kungfu_name(item)}",
            "默认评级模型：奶妈承压模型",
            *_format_jcl_record_detail_lines(item),
            "该模型不需要评级 JCL，直接使用装备面板治疗、会心、会效和加速计算承压能力。",
        ]
        if item.get("warning"):
            lines.append(f"提示：{item['warning']}")
        return "\n".join(lines)
    lines = [
        f"装备评级支持：{_supported_kungfu_school(item)}·{_supported_kungfu_name(item)}",
        f"默认评级循环：{_selected_rating_loop_text(item)}",
        *_format_jcl_record_detail_lines(item),
        f"可用评级JCL：{item.get('jcl_count', 0)} 个",
        "评级循环选择：装备评级 <服务器> <角色> <心法> 评级列表",
    ]
    if item.get("warning"):
        lines.append(f"提示：{item['warning']}")
    return "\n".join(lines)

class _EquipmentRatingLoopProvider:
    """评级单独保留循环所属心法；装备库仍使用归一化后的单心法。"""

    def __init__(self, kungfu_id: int, calculator_url: str):
        self.kungfu_id = kungfu_id
        self.calculator_url = calculator_url

    async def get_loop(self, user_id: int = 0) -> dict[str, dict[str, str]] | str:
        path = "custom_loops" if user_id else "loops"
        response = await Request(
            f"{self.calculator_url}/{path}",
            params = {"kungfu_id": self.kungfu_id, "user_id": user_id},
        ).get(timeout = 8)
        data = response.json()
        if data.get("code") != 200:
            return ""
        loops = {}
        for item in data.get("data") or []:
            name = str(item.get("name") or "")
            try:
                weapon, haste_loop = name.split("·", 1)
                haste, loop = haste_loop.split("_", 1)
            except ValueError:
                match = re.match(r"^(.+?)(\d+)_([^_].*)$", name)
                if match is None:
                    continue
                weapon, haste, loop = match.groups()
            loops[name] = {
                "weapon": weapon,
                "haste": haste,
                "loop": loop,
                "kungfu_id": str(item.get("kungfu_id") or self.kungfu_id),
            }
        return loops

def _equipment_rating_kungfu_ids(kungfu_id: int) -> list[int]:
    pc_kungfu_id = normalize_kungfu_id(kungfu_id)
    return [pc_kungfu_id] + [
        int(value) for name, value in Kungfu.kungfu_internel_id.items()
        if name.endswith("·悟") and normalize_kungfu_id(value) == pc_kungfu_id
    ]

async def _fetch_equipment_rating_loop_entries(
    event: MessageEvent,
    instance: UniversalCalculator | JX3BOXCalculator,
) -> list[dict[str, Any]] | str:
    if Kungfu.with_internel_id(instance.kungfu_id).abbr == "N":
        return "治疗心法无需选择循环，请去掉「评级列表」直接发起评级。"
    use_custom_loops = Preference(event.user_id, "", "").setting("计算器来源") == "自定义"
    kungfu_ids = _equipment_rating_kungfu_ids(instance.kungfu_id)
    public_error = "该心法当前没有可用公共 JCL。"
    results = await asyncio.gather(
        *(_calculator_loop_entries(
            _EquipmentRatingLoopProvider(kungfu_id, instance.calculator_url),
            event.user_id,
            use_custom_loops,
            public_error = public_error,
        ) for kungfu_id in kungfu_ids),
    )
    entries: list[dict[str, Any]] = []
    seen = set()
    for result in results:
        if isinstance(result, str):
            continue
        for entry in result:
            kungfu_id = int(entry["kungfu_id"])
            key = (kungfu_id, entry["user_id"], entry["weapon"], entry["haste"], entry["loop"])
            if key in seen:
                continue
            seen.add(key)
            kungfu = Kungfu.with_internel_id(kungfu_id)
            label = kungfu.name or str(kungfu_id)
            if not label.endswith("·悟"):
                label += "（旗舰）"
            section = str(entry.get("section") or "公有循环")
            entries.append({**entry, "kungfu_id": kungfu_id, "section": f"{label} · {section}"})
    return entries or next((result for result in results if isinstance(result, str)), public_error)

def _format_equipment_rating_loop_list(loops: list[dict[str, Any]]) -> str:
    return format_calculator_loop_selection(loops, "请选择装备评级循环，选择后会按对应心法开始计算（含同心法旗舰和悟的循环）：")

def _equipment_rating_loop_payload(loop_entry: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": str(loop_entry.get("display_name") or ""),
        "weapon": str(loop_entry.get("weapon") or ""),
        "haste": str(loop_entry.get("haste") or ""),
        "loop": str(loop_entry.get("loop") or ""),
        "user_id": int(loop_entry.get("user_id") or 0),
    }

def _apply_equipment_rating_loop(payload: dict[str, Any], loop_entry: dict[str, Any]) -> dict[str, Any]:
    return {
        **payload,
        "kungfu_id": int(loop_entry.get("kungfu_id") or payload["kungfu_id"]),
        "jcl_loop": _equipment_rating_loop_payload(loop_entry),
    }

def _percent_from_rating(value: Any, divisor: float, base: float = 0) -> str:
    return _format_percent((_to_float(value) / divisor + base) * 100)

SHORT_GCD_HASTE_KUNGFU_IDS = frozenset({
    10242,
    10243,
    100408,
    100618,
    100651,
    100654,
    100725,
    100726,
    101090,
    101124,
    101173,
    101716,
    101740,
    102278,
})
BINGXIN_INNATE_HASTE_RATE = 51
CANGJIAN_INNATE_HASTE_RATE = 82
CANGJIAN_HASTE_KUNGFU_IDS = frozenset({10144, 10145})

def _haste_level(value: Any, kungfu_id: int = 0) -> int:
    # 与 calculator api/extra_func.py 的 get_haste_section 保持一致：
    # 明教与已接入的无界输出心法使用 16 帧 GCD；冰心自带 51、藏剑自带 82 郭氏加速。
    origin_frames = 16 if kungfu_id in SHORT_GCD_HASTE_KUNGFU_IDS else 24
    haste = max(0, _to_float(value))
    guoshi_haste = int(haste / HASTE_DIVISOR * 1024)
    if kungfu_id == 10081:
        guoshi_haste += BINGXIN_INNATE_HASTE_RATE
    elif kungfu_id in CANGJIAN_HASTE_KUNGFU_IDS:
        guoshi_haste += CANGJIAN_INNATE_HASTE_RATE
    current_frames = int(origin_frames * 1024 / (guoshi_haste + 1024))
    return min(5, max(0, origin_frames - current_frames))

def _grade_icon(grade: Any) -> str:
    return _asset_uri("image", "jx3", "equipment_rating", RANK_ICON_FILES.get(str(grade), "rank_d.png"))

def _grade_theme(grade: Any) -> dict[str, str]:
    return RANK_THEMES.get(str(grade), RANK_THEMES["D"]).copy()

def _cultivation_realm(score: Any) -> dict[str, Any]:
    clamped = max(0.0, min(100.0, _to_float(score)))
    realm = CULTIVATION_REALMS[-1]
    for item in CULTIVATION_REALMS:
        if clamped >= item["min_score"]:
            realm = item
            break
    span = realm["max_score"] - realm["min_score"]
    offset = clamped - realm["min_score"]
    sub_index = min(3, max(0, int((offset / span) * 4))) if span > 0 else 0
    subtier = CULTIVATION_SUBTIERS[sub_index]
    short_name = realm["name"].removesuffix("期")
    poem = str(realm.get("poem") or "").strip()
    if len(poem) > 18 and "。" in poem[:-1]:
        split_at = poem.index("。") + 1
        poem_lines = [poem[:split_at], poem[split_at:]]
    elif poem:
        poem_lines = [poem]
    else:
        poem_lines = []
    return {
        **realm,
        "short_name": short_name,
        "cert_name": f"{short_name}证",
        "stage": sub_index + 1,
        "subtier": subtier,
        "subtier_chars": list(subtier),
        "is_peak": sub_index == 3,
        "is_three_chars": len(subtier) == 3,
        "full_name": f"{realm['name']}·{subtier}",
        "poem": poem,
        "poem_lines": poem_lines,
        "is_two_line_poem": len(poem_lines) > 1,
    }

def _rating_avatar() -> str:
    return _asset_uri("image", "jx3", "equipment_rating", "Inkar.jpg")

def _rating_group_qrcode() -> str:
    path = Path(build_path(ASSETS, ["image", "jx3", "equipment_rating", "group_qrcode.png"]))
    return path.as_uri() if path.exists() else ""

def _attr_text(attributes: Any) -> str:
    if isinstance(attributes, list):
        return " ".join([_short_attribute_text(item) for item in attributes if not _is_hidden_attribute_text(item)], )
    if isinstance(attributes, str):
        return " ".join(
            [_short_attribute_text(part) for part in attributes.split() if not _is_hidden_attribute_text(part)],
        )
    return ""

def _equip_icon(detail: dict[str, Any], fallback_icon: str = "", location_code: int | None = None) -> str:
    ui_id = int(_to_float(detail.get("ui_id")))
    if ui_id <= 0 and location_code is not None:
        item_id = int(_to_float(detail.get("item_id")))
        if item_id > 0:
            tab_key: Any = 3 if location_code in {0, 1, 2} else (2 if location_code in {5, 6, 7, 9} else 1)
            try:
                equip_row = TabCache.get_equip(item_id, tab_key)
                if len(equip_row) > 2:
                    ui_id = int(_to_float(equip_row[2]))
            except Exception:
                pass
    if ui_id > 0:
        try:
            icon_id, _ = TabCache.get_icon_for_equip(ui_id)
            if icon_id and int(icon_id) > 0:
                return f"https://icon.jx3box.com/icon/{icon_id}.png"
        except Exception:
            pass
    by_name = _item_icon_by_name(str(detail.get("name") or ""))
    if by_name and not by_name.endswith("/1434.png"):
        return by_name
    if fallback_icon:
        return fallback_icon
    try:
        icon_id, _ = TabCache.get_icon_for_equip(0)
    except Exception:
        icon_id = 1434
    return f"https://icon.jx3box.com/icon/{icon_id}.png"

def _jx3_icon(icon_id: Any) -> str:
    icon_id_int = int(_to_float(icon_id))
    if icon_id_int <= 0:
        icon_id_int = 1434
    return f"https://icon.jx3box.com/icon/{icon_id_int}.png"

def _item_icon_by_name(name: str) -> str:
    if not name:
        return ""
    try:
        for item in TabCache.Item:
            if len(item) >= 5 and item[4] == name:
                return _jx3_icon(item[1])
    except Exception:
        return ""
    return ""

def _skill_icon_by_name(name: str) -> str:
    if not name:
        return ""
    try:
        for skill in TabCache.skill:
            if len(skill) >= 12 and skill[11] == name:
                return _jx3_icon(skill[2])
    except Exception:
        return ""
    return ""

def _formation_alias(name: str, item: dict[str, Any] | None = None) -> str:
    item = item if isinstance(item, dict) else {}
    alias = item.get("alias") or item.get("nickname") or ADAPTIVE_FORMATION_ALIASES.get(name, "")
    return str(alias).strip()

def _formation_fallback_icon(name: str) -> str:
    icon_id = ADAPTIVE_FORMATION_FALLBACK_ICON_IDS.get(name)
    if not icon_id:
        return ""
    return _jx3_icon(icon_id)

def _adaptive_icon(item: dict[str, Any]) -> str:
    category = str(item.get("category") or "")
    name = str(item.get("name") or "")
    if category == "阵眼":
        return (
            _skill_icon_by_name(name) or _formation_fallback_icon(name)
            or _asset_uri("image", "jx3", "attributes", "unknown.png")
        )
    for code in item.get("codes") or []:
        icon_name = ADAPTIVE_ICON_ITEM_NAME_BY_CODE.get(str(code))
        icon = _item_icon_by_name(icon_name or "")
        if icon:
            return icon
    icon = _item_icon_by_name(name)
    if icon:
        return icon
    return _asset_uri("image", "jx3", "attributes", "unknown.png")

def _quality_class(detail: dict[str, Any]) -> str:
    if _to_float(detail.get("quality")) >= 5:
        return "quality5"
    return "quality4"

def _decoration_attribute_text(item: dict[str, Any]) -> str:
    attribute_key = str(item.get("attribute_key") or "").strip()
    label = get_attr_name(attribute_key)
    if not label:
        return ""
    return f"{label}+{_format_plain_int(item.get('value'))}"

def _decoration_chips(detail: dict[str, Any]) -> list[dict[str, str]]:
    chips = []
    for embedding in detail.get("embedding") or []:
        if not isinstance(embedding, dict):
            continue
        text = _decoration_attribute_text(embedding)
        if not text:
            continue
        level = _format_plain_int(embedding.get("level"))
        chips.append({
            "icon": _asset_uri("image", "jx3", "attributes", "wuxingshi", f"{level}.png"),
            "text": text,
        }, )
    for enchant in detail.get("enchants") or []:
        if not isinstance(enchant, dict):
            continue
        text = str(enchant.get("text") or enchant.get("name") or "").strip()
        if not text:
            continue
        icon_kind = str(enchant.get("icon_kind") or enchant.get("kind") or "")
        icon_file = "common_enchant.png" if icon_kind == "common" else "permanent_enchant.png"
        chips.append({
            "icon": _asset_uri("image", "jx3", "attributes", icon_file),
            "text": text,
        }, )
    color_stone = detail.get("color_stone")
    if isinstance(color_stone, dict):
        text = str(color_stone.get("text") or color_stone.get("name") or "").strip()
        if text:
            chips.append(
                {
                    "icon": str(color_stone.get("icon_url") or _asset_uri("image", "jx3", "attributes", "unknown.png")),
                    "text": text,
                },
            )
    return chips

def _best_equipment_text(best: dict[str, Any]) -> str:
    name = str(best.get("name") or "候选装备")
    details = []
    if _to_float(best.get("level")) > 0:
        details.append(_format_plain_int(best.get("level")))
    attribute_text = _attr_text(best.get("attribute"))
    if attribute_text:
        details.append(attribute_text)
    return f"{name}（{' '.join(details)}）" if details else name

def _prepare_ring_combination_notes(raw_items: Any) -> dict[int, str]:
    combinations = [item for item in raw_items or [] if isinstance(item, dict) and _to_float(item.get("diff_dps")) > 0]
    if not combinations:
        return {}
    best_combo = max(combinations, key = lambda item: _to_float(item.get("diff_dps")))
    names = [
        str(item.get("name") or "").strip() for item in best_combo.get("items") or []
        if isinstance(item, dict) and str(item.get("name") or "").strip()
    ]
    if len(names) < 2:
        return {}
    text = f"戒指最优组合[{' + '.join(names)}]：{_format_signed(best_combo.get('diff_dps'))}"
    notes = {}
    for location in best_combo.get("locations") or []:
        try:
            location_code = int(location)
        except (TypeError, ValueError):
            continue
        if location_code in {6, 7}:
            notes[location_code] = text
    return notes

def _prepare_slots(
    slots: list[dict[str, Any]],
    ring_combination_notes: dict[int, str] | None = None,
    *, policy_index: bool = False,
) -> list[dict[str, Any]]:
    prepared = []
    ring_combination_notes = ring_combination_notes or {}
    order = {location: index for index, location in enumerate(SLOT_DISPLAY_ORDER)}
    for slot in sorted(slots, key = lambda item: order.get(int(item.get("location_code", 99)), 99)):
        location_code = int(slot.get("location_code", 99))
        rating = slot.get("rating")
        current = slot.get("current") or {}
        best = slot.get("best") or {}
        raw_location_name = slot.get("location_name")
        location_name = SLOT_NAME_OVERRIDES.get(str(raw_location_name or ""), raw_location_name or "")
        current_icon = _equip_icon(current, location_code = location_code)
        row = {
            **slot,
            "location_name": location_name,
            "current": {
                **current,
                "icon": current_icon,
                "level_text": _format_plain_int(current.get("level")),
                "attribute_text": _attr_text(current.get("attribute")),
                "quality_class": _quality_class(current),
                "decoration_chips": _decoration_chips(current),
            },
            "best": {
                **best,
                "icon": _equip_icon(best, current_icon, location_code = location_code),
                "level_text": _format_plain_int(best.get("level")),
                "attribute_text": _attr_text(best.get("attribute")),
                "quality_class": _quality_class(best),
                "decoration_chips": _decoration_chips(best),
            },
            "is_rated": rating is not None,
            "grade_icon": "",
            "score_text": "--",
            "score_value": 0,
            "best_note": "",
            "ring_combination_note": ring_combination_notes.get(location_code, ""),
            "has_haste_adjustment": False,
            "upgrade_value": 0,
        }
        if rating is not None:
            grade = str(rating.get("grade", "D"))
            best_diff = _to_float(best.get("dps")) - _to_float(rating.get("current_dps"))
            adjustment = slot.get("haste_adjustment") or {}
            row.update(
                {
                    "grade_icon": _grade_icon(grade),
                    "score_text": str(rating.get("display_score", 0)),
                    "score_value": _to_float(rating.get("display_score")),
                    "best_note": f"最优 {_best_equipment_text(best)}: {f'{best_diff:+.2f}' if policy_index else _format_signed(best_diff)}",
                    "has_haste_adjustment": bool(adjustment.get("applied")),
                    "upgrade_value": best_diff,
                },
            )
        prepared.append(row)
    return prepared

def _prepare_weapon_group(group: dict[str, Any]) -> dict[str, Any]:
    # 双剑同时更换时有共享精炼和属性联动，组合收益必须直接取计算器的联合回放结果。
    # 两把剑的词条即使相同也各自保留，不能按双戒的同名合并规则缩成一条。
    weapons = [
        {**item, "attribute_text": _attr_text(item.get("attribute")), "quality_class": _quality_class(item)}
        for item in group["items"]
    ]
    light, heavy = weapons
    return {
        **group,
        "location_name": "武器组",
        "is_rated": True,
        "score_value": group["display_score"],
        "grade_icon": _grade_icon(group["grade"]),
        "upgrade_value": group["diff_dps"],
        "gain_text": _format_signed(group["diff_dps"]),
        "best": {
            "name": f"{light['name']} + {heavy['name']}",
            "icon": _equip_icon(light, location_code = 0),
            "icon2": _equip_icon(heavy, location_code = 1),
            "quality_class": _quality_class(light),
            "quality_class2": _quality_class(heavy),
            "weapons": weapons,
        },
    }


def _prepare_header_summary(summary: dict[str, Any], slots: list[dict[str, Any]]) -> dict[str, Any]:
    priority_slots = []
    for slot in slots:
        if not slot.get("is_rated"):
            continue
        priority_slots.append(
            {
                "name": str(slot.get("location_name") or "").strip(),
                "score": _to_float(slot.get("score_value"), 100),
                "upgrade": _to_float(slot.get("upgrade_value")),
            },
        )
    if any(item["upgrade"] > 0.01 for item in priority_slots):
        priority_slots = [item for item in priority_slots if item["upgrade"] > 0.01]
        priority_slots.sort(key = lambda item: (-item["upgrade"], item["score"]))
    else:
        priority_slots.sort(key = lambda item: item["score"])
    names = []
    for item in priority_slots:
        if item["name"] and item["name"] not in names:
            names.append(item["name"])
        if len(names) >= 3:
            break
    return {
        "priority_tags": names or ["暂无明显短板"],
        "priority_text": " / ".join(names) if names else "暂无明显短板",
    }

def _prepare_top_upgrades(
    slots: list[dict[str, Any]],
    raw_combinations: Any,
    base_metric: float,
    metric_unit: str = "DPS",
) -> list[dict[str, Any]]:
    minimum_gain = 0.005 if metric_unit == "指数" else 0.5
    rated_slots = [slot for slot in slots if slot.get("is_rated") and _to_float(slot.get("upgrade_value")) > minimum_gain]
    if not rated_slots:
        return []

    ring_slots = [slot for slot in rated_slots if int(_to_float(slot.get("location_code"), 99)) in {6, 7}]
    other_slots = [slot for slot in rated_slots if int(_to_float(slot.get("location_code"), 99)) not in {6, 7}]

    valid_combos = [
        combo for combo in (raw_combinations or [])
        if isinstance(combo, dict)
        and _to_float(combo.get("diff_dps")) > 0.5
        and len([it for it in (combo.get("items") or []) if isinstance(it, dict)]) == 2
    ]
    best_combo = max(valid_combos, key = lambda c: _to_float(c.get("diff_dps"))) if valid_combos else None

    candidates: list[dict[str, Any]] = []
    merged_rings = False
    if len(ring_slots) == 2 and best_combo is not None:
        combo_gain = _to_float(best_combo.get("diff_dps"))
        ring_gains = [_to_float(s.get("upgrade_value")) for s in ring_slots]
        max_ring_gain = max(ring_gains)
        min_ring_gain = min(ring_gains)
        other_gains = sorted((_to_float(s.get("upgrade_value")) for s in other_slots), reverse = True)
        third_best_other = other_gains[2] if len(other_gains) >= 3 else 0.0
        if combo_gain > max_ring_gain and (min_ring_gain >= third_best_other or min_ring_gain >= 0.25 * max_ring_gain):
            merged_rings = True
            combo_items = [it for it in (best_combo.get("items") or []) if isinstance(it, dict)]
            item0, item1 = combo_items[0], combo_items[1]
            name0 = str(item0.get("name") or "").strip()
            name1 = str(item1.get("name") or "").strip()
            slot0_cur_icon = str((ring_slots[0].get("current") or {}).get("icon") or "")
            slot1_cur_icon = str((ring_slots[1].get("current") or {}).get("icon") or slot0_cur_icon)
            icon0 = _equip_icon(item0, slot0_cur_icon, location_code = 6)
            attrs0 = _attr_text(item0.get("attribute"))
            attrs1 = _attr_text(item1.get("attribute"))
            level0 = _format_plain_int(item0.get("level"))
            level1 = _format_plain_int(item1.get("level"))
            level_text = level0 if (not level1 or level0 == level1) else f"{level0}/{level1}"
            if name0 == name1:
                title = f"{name0} ×2"
                icon1 = ""
                quality_class2 = ""
                attrs_text = attrs0 or "双戒组合最优替换"
            else:
                title = f"{name0} + {name1}"
                icon1 = _equip_icon(item1, slot1_cur_icon, location_code = 7)
                quality_class2 = _quality_class(item1)
                attrs_text = (attrs0 if (not attrs1 or attrs0 == attrs1) else f"{attrs0} / {attrs1}") or "双戒组合最优替换"
            pct = combo_gain / base_metric * 100.0 if base_metric > 0 else 0.0
            candidates.append(
                {
                    "slot": "双戒指",
                    "name": title,
                    "level": level_text,
                    "attrs": attrs_text,
                    "icon": icon0,
                    "icon2": icon1,
                    "quality_class": _quality_class(item0),
                    "quality_class2": quality_class2,
                    "gain": combo_gain,
                    "gain_text": _format_signed(combo_gain),
                    "unit_text": f"{metric_unit} (+{pct:.1f}%)" if base_metric > 0 else metric_unit,
                },
            )

    source_slots = other_slots if merged_rings else rated_slots
    for slot in source_slots:
        gain = _to_float(slot.get("upgrade_value"))
        best = slot.get("best") or {}
        pct = gain / base_metric * 100.0 if base_metric > 0 else 0.0
        candidates.append(
            {
                "slot": str(slot.get("location_name") or ""),
                "name": str(best.get("name") or "候选装备"),
                "level": "" if best.get("icon2") else str(best.get("level_text") or _format_plain_int(best.get("level"))),
                "attrs": str(best.get("attribute_text") or _attr_text(best.get("attribute"))),
                "icon": str(best.get("icon") or (slot.get("current") or {}).get("icon") or ""),
                "icon2": best.get("icon2", ""),
                "weapons": best.get("weapons"),
                "quality_class": str(best.get("quality_class") or _quality_class(best)),
                "quality_class2": best.get("quality_class2", ""),
                "gain": gain,
                "gain_text": f"{gain:+.2f}" if metric_unit == "指数" else _format_signed(gain),
                "unit_text": f"{metric_unit} (+{pct:.1f}%)" if base_metric > 0 else metric_unit,
            },
        )

    candidates.sort(key = lambda item: -_to_float(item.get("gain")))
    return candidates[:3]

def _prepare_attributes(
    summary: dict[str, Any],
    kungfu: Kungfu,
    rating_equip: JX3PlayerAttribute | None = None,
    kungfu_id: int = 0,
) -> tuple[list[dict[str, str]], list[dict[str, str]], list[dict[str, str]]]:
    attributes = summary.get("attributes") or {}
    resolved_kungfu_id = int(kungfu_id or 0) or int(_to_float(attributes.get("kungfu_id"))) or (kungfu.id or 0)
    main_attr_key = attributes.get("MainAttrKey", "")
    main_attr_label = MAIN_ATTR_LABELS.get(main_attr_key, "主属性")
    is_therapy_rating = summary.get("metric") == "therapy_ruin_capacity" or attributes.get("kungfu_type") == "Therapy"
    role_info = [
        {
            "label": "门派",
            "value": kungfu.school or "-",
        },
        {
            "label": "心法",
            "value": kungfu.name or "-",
        },
        {
            "label": "主属性",
            "value": main_attr_label,
        },
        {
            "label": "目标",
            "value": ("三项治疗实测" if summary.get("metric") == "xiangzhi_policy_v1" else
                      "10秒承压窗口" if is_therapy_rating else f"{CURRENT_LEVEL + 4}级木桩"),
        },
    ]
    if rating_equip is not None:
        try:
            display_attrs = rating_equip.attributes
        except Exception:
            display_attrs = {}
        if display_attrs:
            basic_display_attrs, detail_display_attrs = split_display_attributes(display_attrs, kungfu.abbr)
            basic_attrs = [
                _prepare_display_attribute_row(name, value, resolved_kungfu_id)
                for name, value in basic_display_attrs.items() if str(name) not in HIDDEN_DETAIL_ATTRIBUTE_LABELS
            ]
            detail_attrs = [
                _prepare_display_attribute_row(name, value, resolved_kungfu_id)
                for name, value in detail_display_attrs.items() if str(name) not in HIDDEN_DETAIL_ATTRIBUTE_LABELS
            ]
            return role_info, basic_attrs, detail_attrs
    if is_therapy_rating:
        basic_attrs = [
            {
                "label": "装分",
                "value": _format_number(summary.get("current_score")),
            },
            {
                "label": "基础治疗",
                "value": _format_number(attributes.get("BaseTherapy")),
            },
            {
                "label": "最终治疗",
                "value": _format_number(attributes.get("FinalTherapy")),
            },
            {
                "label": main_attr_label,
                "value": _format_number(attributes.get("MainAttrValue")),
            },
        ]
        detail_attrs = [
            {
                "label": "会心",
                "value": _format_percent(_to_float(attributes.get("Critical")) * 100),
            },
            {
                "label": "会效",
                "value": _format_percent(_to_float(attributes.get("CriticalDamage")) * 100),
            },
            {
                "label": "加速",
                "value": _format_haste(attributes.get("Haste"), resolved_kungfu_id),
            },
        ]
        return role_info, basic_attrs, detail_attrs
    basic_attrs = [
        {
            "label": "装分",
            "value": _format_number(summary.get("current_score")),
        },
        {
            "label": "基础攻击",
            "value": _format_number(attributes.get("BaseAttack")),
        },
        {
            "label": "面板攻击",
            "value": _format_number(attributes.get("FinalAttack")),
        },
        {
            "label": main_attr_label,
            "value": _format_number(attributes.get("MainAttrValue")),
        },
    ]
    detail_attrs = [
        {
            "label": "会心",
            "value": _percent_from_rating(attributes.get("Critical"), CRITICAL_DIVISOR),
        },
        {
            "label": "会效",
            "value": _percent_from_rating(attributes.get("CriticalDamage"), CRITICAL_DAMAGE_DIVISOR, 1.75),
        },
        {
            "label": "破防",
            "value": _percent_from_rating(attributes.get("Overcome"), OVERCOME_DIVISOR),
        },
        {
            "label": "无双",
            "value": _percent_from_rating(attributes.get("Strain"), STRAIN_DIVISOR),
        },
        {
            "label": "加速",
            "value": _format_haste(attributes.get("Haste"), resolved_kungfu_id),
        },
    ]
    return role_info, basic_attrs, detail_attrs

def _prepare_display_attribute_row(name: Any, value: Any, kungfu_id: int = 0) -> dict[str, str]:
    label = str(name)
    if label == "加速":
        return {"label": label, "value": _format_haste(value, kungfu_id)}
    return {"label": label, "value": str(value)}

def _prepare_attribute_incomes(summary: dict[str, Any]) -> list[dict[str, Any]]:
    raw_items = [item for item in summary.get("attribute_incomes") or [] if isinstance(item, dict)]
    score_gains = summary.get("metric") == "xiangzhi_policy_v1"
    attributes = summary.get("attributes") or {}
    kungfu_type = str(attributes.get("kungfu_type") or "")
    expected_keys = ATTRIBUTE_INCOME_DISPLAY_KEYS.get(kungfu_type, ())
    expected_key_set = set(expected_keys)

    incomes = []
    for item in raw_items:
        attribute_key = str(item.get("attribute_key") or "")
        if expected_key_set and attribute_key not in expected_key_set:
            continue
        if "dps_per_enchant" not in item:
            continue
        value = _to_float(item.get("dps_per_enchant"))
        if score_gains and item.get("metric") == "xiangzhi_absolute":
            base = _to_float(summary.get("rank_coefficient"))
            value = max(0, min(100, 100 * (base + value)) - min(100, 100 * base))
        label = str(item.get("name") or "").strip() or get_attr_name(attribute_key) or str(
            item.get("key") or "",
        ).strip()
        if label == "会心效果":
            label = "会效"
        if not label:
            continue
        incomes.append({
            "label": label,
            "value": value,
            "value_text": (f"+{value:.2f} 分" if value > 0 else "0.00 分")
            if score_gains else _format_signed_float(value),
            "sample_value": int(_to_float(item.get("sample_value") or item.get("enchant_value"))),
        }, )
    if not incomes:
        return []
    incomes.sort(key = lambda item: item["value"], reverse = True)
    max_value = max(abs(item["value"]) for item in incomes) or 1
    for item in incomes:
        width = abs(item["value"]) / max_value * 100
        item["percent"] = f"{width if score_gains else max(4, width):.1f}"
    incomes[0]["is_top"] = not score_gains or incomes[0]["value"] > 0
    return incomes

def _prepare_adaptive_haste(raw: Any, kungfu_id: int = 0) -> dict[str, str] | None:
    if not isinstance(raw, dict):
        return None
    required = int(_to_float(raw.get("required")))
    actual = int(_to_float(raw.get("actual")))
    if required <= 0:
        return None
    satisfied = bool(raw.get("satisfied"))
    delta = actual - required
    if satisfied:
        status_text = "已满足"
        detail_parts = [
            f"当前 {_format_number(actual)}（{_haste_level(actual, kungfu_id)}段）",
            f"目标 {_format_number(required)}（{_haste_level(required, kungfu_id)}段）",
        ]
        if delta > 0:
            detail_parts.append(f"溢出 {_format_number(delta)}")
        return {
            "state": "ok",
            "status": status_text,
            "detail": " · ".join(detail_parts),
        }
    return {
        "state":
        "missing",
        "status":
        "未满足",
        "detail":
        " · ".join(
            [
                f"当前 {_format_number(actual)}（{_haste_level(actual, kungfu_id)}段）",
                f"目标 {_format_number(required)}（{_haste_level(required, kungfu_id)}段）",
                f"还差 {_format_number(abs(delta))}",
            ],
        ),
    }

def _prepare_adaptive_formation(item: Any, rank: int | None = None) -> dict[str, Any] | None:
    if not isinstance(item, dict):
        return None
    category = str(item.get("category") or "阵眼").strip()
    name = str(item.get("name") or "").strip()
    if category != "阵眼" or not name:
        return None
    note_parts = []
    alias = _formation_alias(name, item)
    if alias:
        note_parts.append(alias)
    side_effect = str(item.get("side_effect") or "").strip()
    if side_effect:
        note_parts.append(side_effect)
    return {
        "category": category,
        "name": name,
        "icon": _adaptive_icon({
            **item,
            "category": category,
        }, ),
        "note": " · ".join(note_parts),
        "label": f"第{rank}名" if rank else "推荐阵法",
        "rank_icon": _grade_icon(ADAPTIVE_FORMATION_RANK_GRADES.get(rank, "")) if rank else "",
        "rank": rank,
        "delta_text": _format_signed_percent(item.get("delta_percent")),
        "is_adaptive": item.get("source") == "adaptive",
    }

def _prepare_adaptive_consumables(raw: Any, kungfu_id: int = 0) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    status = str(raw.get("status") or "")
    if status != "ok":
        message = str(raw.get("message") or "自适应小药计算失败，已跳过展示。")
        return {
            "status": "failed",
            "message": message,
            "entries": [],
        }
    group_index = {
        category: index
        for index, (_, _, categories) in enumerate(ADAPTIVE_DISPLAY_GROUPS)
        for category in categories
    }
    grouped_items = [{
        "key": key,
        "category": label,
        "entries": [],
    } for key, label, _ in ADAPTIVE_DISPLAY_GROUPS]
    formation = None
    formation_entries = []
    flat_items = []
    for item in raw.get("items") or []:
        if not isinstance(item, dict):
            continue
        category = str(item.get("category") or "").strip()
        name = str(item.get("name") or "").strip()
        if not category or not name:
            continue
        note_parts = []
        side_effect = str(item.get("side_effect") or "").strip()
        if side_effect:
            note_parts.append(side_effect)
        prepared_item = {
            "category": category,
            "name": name,
            "icon": _adaptive_icon(item),
            "note": " · ".join(note_parts),
            "is_adaptive": item.get("source") == "adaptive",
        }
        if category == "阵眼":
            formation = _prepare_adaptive_formation(item, 1) or prepared_item
            flat_items.insert(0, formation)
            continue
        index = group_index.get(category)
        if index is None:
            continue
        grouped_items[index]["entries"].append(prepared_item)
        flat_items.append(prepared_item)
    for index, item in enumerate(raw.get("formation_top") or [], start = 1):
        prepared_formation = _prepare_adaptive_formation(item, index)
        if prepared_formation:
            formation_entries.append(prepared_formation)
    if not formation_entries and formation:
        formation_entries = [formation]
    if formation_entries:
        formation = formation_entries[0]
    groups = [group for group in grouped_items if group["entries"]]
    for group in groups:
        if group["key"] == "ingot":
            categories = {str(entry.get("category") or "") for entry in group["entries"]}
            if categories and "焠晶" not in categories:
                group["category"] = "熔锭"
    if not formation and not groups:
        return None
    baseline = _as_dict(raw.get("baseline"))
    summary_parts = []
    if baseline.get("formation_delta_percent") is not None:
        summary_parts.append(f"阵眼 {_format_signed_percent(baseline.get('formation_delta_percent'))}")
    return {
        "status": "ok",
        "title": str(raw.get("name") or "当前装备自适应小药"),
        "subtitle": str(raw.get("subtitle") or "基于当前配装与目标加速档自动推荐"),
        "summary": " / ".join(summary_parts),
        "metric_name": str(raw.get("metric_name") or "最终DPS"),
        "metric_unit": str(raw.get("metric_unit") or "DPS"),
        "dps_text": f"{_to_float(raw.get('dps')):.5f}" if raw.get("metric_unit") == "×" else _format_compact_number(raw.get("dps")),
        "raw_dps_text": f"{_to_float(raw.get('raw_dps')):.5f}" if raw.get("metric_unit") == "×" else _format_compact_number(raw.get("raw_dps")),
        "delta_text": f"{_to_float(raw.get('delta')):+.5f}" if raw.get("metric_unit") == "×" else _format_signed(raw.get("delta")),
        "delta_percent_text": _format_signed_percent(raw.get("delta_percent")),
        "full_income_codes": [str(code) for code in raw.get("full_income_codes") or [] if str(code)],
        "haste": _prepare_adaptive_haste(raw.get("haste"), kungfu_id),
        "formation": formation,
        "formations": formation_entries,
        "groups": groups,
        "entries": flat_items,
    }

def _prepare_distribution_view(kungfu_id: Any) -> dict[str, str] | None:
    payload = _load_equipment_rating_distribution()
    items = payload.get("items") or {}
    if not isinstance(items, dict):
        return None
    item = items.get(str(kungfu_id))
    if not isinstance(item, dict):
        return None
    image = str(item.get("image") or "").strip()
    if not image:
        return None
    return {
        "name": str(item.get("name") or "当前心法"),
        "image": _asset_uri("image", "jx3", "equipment_rating", *image.split("/")),
        "caption": str(payload.get("caption") or ""),
    }

def _tank_vitality_conversion_item(
    attributes: dict[str, Any],
    *,
    title: str,
    formula_label: str,
) -> dict[str, str] | None:
    base_vitality = int(_to_float(attributes.get("BaseVitality")))
    if base_vitality <= 0:
        return None
    stacks = min(base_vitality // TANK_VITALITY_CONVERSION_STEP, TANK_VITALITY_CONVERSION_MAX_STACKS)
    effective_vitality = stacks * TANK_VITALITY_CONVERSION_STEP
    next_delta = (
        0 if stacks >= TANK_VITALITY_CONVERSION_MAX_STACKS or base_vitality == effective_vitality else
        (stacks + 1) * TANK_VITALITY_CONVERSION_STEP - base_vitality
    )
    return {
        "title": title,
        "formula_label": formula_label,
        "stacks": str(stacks),
        "vitality": _format_number(base_vitality),
        "effective_vitality": _format_number(effective_vitality),
        "next_delta": _format_number(next_delta),
        "step": _format_number(TANK_VITALITY_CONVERSION_STEP),
        "max_stacks": str(TANK_VITALITY_CONVERSION_MAX_STACKS),
    }

def _prepare_tank_vitality_conversion(summary: dict[str, Any], kungfu: Kungfu) -> dict[str, Any] | None:
    if kungfu.abbr != "T":
        return None
    unbuffed_item = _tank_vitality_conversion_item(
        summary.get("unbuffed_attributes") or {},
        title = "裸小药",
        formula_label = "裸小药基础体质",
    )
    full_item = _tank_vitality_conversion_item(
        summary.get("attributes") or {},
        title = "满小药",
        formula_label = "满小药基础体质",
    )
    item = unbuffed_item or full_item
    if item is None:
        return None
    if unbuffed_item is not None and full_item is not None:
        item["full_stacks"] = f"{full_item['stacks']}层"
    return item

XIANGZHI_POLICY_TALENTS = [38612, 36012, 14405, 40333, 18819, 44420, 45817, 17521, 14442]
XIANGZHI_FALLBACK_TASKS = (
    {
        "id": "ranhun",
        "key": "ranhun",
        "name": "阿史那承庆·染魂",
        "short_name": "染魂",
        "mechanic": "25人全团穿透直伤与30跳持续掉血 · 40秒零减员",
        "strength_label": "每跳伤害",
        "benchmark_strength": 4779.0,
    },
    {
        "id": "sword-heroic",
        "key": "sword",
        "name": "田承嗣·拔剑（英雄）",
        "short_name": "英雄拔剑",
        "mechanic": "洗髓T承剑50跳递增穿透与全团同步外功受击 · 30秒不倒T",
        "strength_label": "承伤比例",
        "benchmark_strength": 100.0,
    },
    {
        "id": "vine",
        "key": "vine",
        "name": "千机源枢·藤蔓",
        "short_name": "藤蔓",
        "mechanic": "第5秒友方藤蔓降至半血 · 35秒检查前治疗回满",
        "strength_label": "治疗缺口",
        "benchmark_strength": 750000.0,
    },
)

def _format_stat_amount(value: Any) -> str:
    num = _to_float(value)
    if abs(num) >= 100000:
        return f"{num / 10000:.1f}万"
    if abs(num) >= 10000:
        return f"{num / 10000:.2f}万"
    return f"{int(round(num)):,}"

def _format_xiangzhi_strength(key: str, value: Any, *, compact_unit: bool = False) -> tuple[str, str]:
    num = _to_float(value)
    if key == "ranhun":
        text = f"{int(round(num)):,}"
        return (f"{text}/跳", "") if compact_unit else (text, "/跳")
    if key == "sword":
        return f"{num:.1f}%", ""
    if key == "vine":
        text = f"{num / 10000:.1f}万"
        return (text, "") if compact_unit else (text, "缺口")
    return _format_number(num), ""

def _prepare_xiangzhi_tasks(data: dict[str, Any], summary: dict[str, Any]) -> dict[str, Any] | None:
    raw_tasks = data.get("tasks") or summary.get("tasks")
    ranking = _as_dict(summary.get("ranking"))
    unbuffed_root = _as_dict(summary.get("unbuffed_strength"))
    benchmarks = _as_dict(ranking.get("benchmarks"))
    if not isinstance(raw_tasks, list) or not raw_tasks:
        if not ranking:
            return None
        raw_tasks = []
        for spec in XIANGZHI_FALLBACK_TASKS:
            key = spec["key"]
            rec_val = _to_float(ranking.get(key))
            unb_val = _to_float(unbuffed_root.get(key))
            bench_val = _to_float(benchmarks.get(key), spec["benchmark_strength"]) or 1.0
            factor = _to_float(_as_dict(ranking.get("factors")).get(key), rec_val / bench_val)
            unb_factor = _to_float(_as_dict(unbuffed_root.get("factors")).get(key), unb_val / bench_val)
            raw_tasks.append(
                {
                    **spec,
                    "recommended_strength": rec_val,
                    "unbuffed_strength": unb_val,
                    "benchmark_strength": bench_val,
                    "factor": factor,
                    "unbuffed_factor": unb_factor,
                    "score": min(100.0, max(0.0, 100.0 * factor)),
                    "unbuffed_score": min(100.0, max(0.0, 100.0 * unb_factor)),
                    "buff_gain_percent": ((rec_val - unb_val) / unb_val * 100.0) if unb_val > 0 else 0.0,
                    "encounter": {},
                    "combat": {},
                    "skills": {},
                },
            )

    prepared_tasks = []
    for raw in raw_tasks:
        if not isinstance(raw, dict):
            continue
        key = str(raw.get("key") or raw.get("id") or "").strip()
        if key == "sword-heroic":
            key = "sword"
        rec_val = _to_float(raw.get("recommended_strength"))
        unb_val = _to_float(raw.get("unbuffed_strength"))
        bench_val = _to_float(raw.get("benchmark_strength"), 1.0) or 1.0
        score = _to_float(raw.get("score"), min(100.0, max(0.0, rec_val / bench_val * 100.0)))
        unb_score = _to_float(raw.get("unbuffed_score"), min(100.0, max(0.0, unb_val / bench_val * 100.0)))
        buff_gain = _to_float(
            raw.get("buff_gain_percent"),
            ((rec_val - unb_val) / unb_val * 100.0) if unb_val > 0 else 0.0,
        )
        rec_text, rec_unit = _format_xiangzhi_strength(key, rec_val)
        unb_text, _ = _format_xiangzhi_strength(key, unb_val, compact_unit = True)
        bench_text, _ = _format_xiangzhi_strength(key, bench_val, compact_unit = True)
        enc = _as_dict(raw.get("encounter"))
        if key == "ranhun":
            direct_dmg = int(_to_float(enc.get("direct_damage"), min(5 * round(rec_val), 18000)))
            encounter_note = f"穿透直伤 {_format_number(direct_dmg)} · 30跳持续 · 25人零减员"
        elif key == "sword":
            ticks = int(_to_float(enc.get("ticks"), 50))
            survived = int(_to_float(enc.get("survived_ticks"), ticks))
            tank_peak = int(_to_float(enc.get("tank_peak_hit"), math.floor(26100 * (rec_val / 100.0) + 0.5)))
            raid_peak = int(_to_float(enc.get("raid_peak_hit"), math.floor(4048 * (rec_val / 100.0) + 0.5)))
            encounter_note = f"承剑 {survived}/{ticks}跳 · T峰 {_format_number(tank_peak)} · 团峰 {_format_number(raid_peak)}"
        else:
            max_hp = _to_float(enc.get("max_hp"), rec_val * 2)
            encounter_note = f"藤蔓总血 {max_hp / 10000:.1f}万 · 5秒半血 → 35秒满血检查"

        combat = _as_dict(raw.get("combat"))
        has_combat = bool(combat and _to_float(combat.get("duration")) > 0)
        combat_metrics = []
        if has_combat:
            duration = _to_float(combat.get("duration"))
            casts = int(_to_float(combat.get("casts")))
            song_switches = int(_to_float(combat.get("song_switches")))
            healing = _to_float(combat.get("healing"))
            hps = _to_float(combat.get("hps"))
            eff_rate = _to_float(combat.get("effective_rate"), 100.0)
            absorbed = _to_float(combat.get("absorbed"))
            aps = _to_float(combat.get("aps"))
            shield_casts = int(_to_float(combat.get("shield_casts")))
            shield_gen = _to_float(combat.get("shield_generated"))
            mitigated = _to_float(combat.get("mitigated"))
            drps = _to_float(combat.get("drps"))
            dur_text = f"{duration:.2f}s" if abs(duration * 10 - round(duration * 10)) > 1e-3 else f"{duration:.1f}s"
            combat_metrics = [
                {
                    "label": "有效治疗",
                    "value": _format_stat_amount(healing),
                    "sub": f"HPS {_format_number(hps)} · 有效 {eff_rate:.1f}%",
                },
                {
                    "label": "护盾吸收",
                    "value": _format_stat_amount(absorbed),
                    "sub": (
                        f"APS {_format_number(aps)} · 施盾 {shield_casts}次"
                        if absorbed > 0 else
                        (f"施盾 {shield_casts}次（{_format_number(shield_gen)}）" if shield_casts > 0 else "本机制无护盾吸收")
                    ),
                },
                {
                    "label": "减免伤害",
                    "value": _format_stat_amount(mitigated),
                    "sub": (
                        f"DRPS {_format_number(drps)}"
                        if mitigated > 0 else
                        ("T承剑为穿透伤害" if key == "sword" else "友方NPC治疗机制" if key == "vine" else "无减伤触发")
                    ),
                },
                {
                    "label": "战斗耗时",
                    "value": dur_text,
                    "sub": f"施放 {casts}次 · 切曲 {song_switches}次",
                },
            ]

        skills_root = _as_dict(raw.get("skills"))
        raw_healing_skills = [
            it for it in (skills_root.get("healing") or [])
            if isinstance(it, dict) and _to_float(it.get("effective")) > 0
        ]
        max_rows = 11
        if len(raw_healing_skills) > max_rows:
            kept = raw_healing_skills[:max_rows - 1]
            tail = raw_healing_skills[max_rows - 1:]
            duration_div = max(1.0, _to_float(combat.get("duration"), 1.0))
            tail_eff = sum(_to_float(it.get("effective")) for it in tail)
            kept.append(
                {
                    "name": f"其他（{len(tail)}项）",
                    "icon_id": 1434,
                    "count": sum(int(_to_float(it.get("count"))) for it in tail),
                    "effective": tail_eff,
                    "hps": round(tail_eff / duration_div),
                    "share_percent": sum(_to_float(it.get("share_percent")) for it in tail),
                    "is_other": True,
                },
            )
            display_healing = kept
        else:
            display_healing = raw_healing_skills
        max_skill_eff = max((_to_float(it.get("effective")) for it in display_healing), default = 0.0)
        healing_rows = []
        for idx, item in enumerate(display_healing):
            eff = _to_float(item.get("effective"))
            bar_pct = (eff / max_skill_eff * 100.0) if max_skill_eff > 0 else 0.0
            healing_rows.append(
                {
                    "name": str(item.get("name") or "招式"),
                    "icon": "" if item.get("is_other") else _jx3_icon(item.get("icon_id")),
                    "is_other": bool(item.get("is_other")),
                    "is_top": idx == 0,
                    "count_text": _format_number(item.get("count")),
                    "effective_text": _format_stat_amount(eff),
                    "hps_text": f"{_format_number(item.get('hps'))}/s",
                    "share_text": f"{_to_float(item.get('share_percent')):.1f}%",
                    "bar_width": f"{min(100.0, max(3.0, bar_pct)):.1f}%",
                },
            )

        protection_rows = []
        for item in skills_root.get("absorption") or []:
            if not isinstance(item, dict) or _to_float(item.get("effective")) <= 0:
                continue
            protection_rows.append(
                {
                    "kind": "吸收",
                    "kind_class": "absorb",
                    "name": str(item.get("name") or "梅花三弄"),
                    "icon": _jx3_icon(item.get("icon_id") or 7059),
                    "count_text": f"{_format_number(item.get('count'))}次",
                    "effective_text": _format_stat_amount(item.get("effective")),
                    "rate_text": f"{_format_number(item.get('aps'))} APS",
                },
            )
        for item in skills_root.get("reduction") or []:
            if not isinstance(item, dict) or _to_float(item.get("effective")) <= 0:
                continue
            protection_rows.append(
                {
                    "kind": "减伤",
                    "kind_class": "reduce",
                    "name": str(item.get("name") or "减伤"),
                    "icon": _jx3_icon(item.get("icon_id")),
                    "count_text": f"{_format_number(item.get('count'))}次",
                    "effective_text": _format_stat_amount(item.get("effective")),
                    "rate_text": f"{_format_number(item.get('drps'))} DRPS",
                },
            )
        protection_empty_note = (
            "洗髓T承剑为穿透外功，本轮策略以直疗与脉冲回血稳T通关。"
            if key == "sword" else
            "友方绿名藤蔓满血检查机制，无团队受击与护盾减伤结算。"
            if key == "vine" else
            "本轮实测无额外护盾吸收或减伤结算。"
        )

        cast_pills = []
        for item in skills_root.get("casts") or []:
            if not isinstance(item, dict) or int(_to_float(item.get("count"))) <= 0:
                continue
            cast_pills.append(
                {
                    "name": str(item.get("name") or ""),
                    "icon": _jx3_icon(item.get("icon_id")),
                    "count_text": f"×{int(_to_float(item.get('count')))}",
                },
            )

        prepared_tasks.append(
            {
                "id": str(raw.get("id") or key),
                "key": key,
                "name": str(raw.get("name") or key),
                "short_name": str(raw.get("short_name") or raw.get("name") or key),
                "mechanic": str(raw.get("mechanic") or ""),
                "strength_label": str(raw.get("strength_label") or "通过强度"),
                "recommended_text": rec_text,
                "unit_text": rec_unit,
                "unbuffed_text": unb_text,
                "benchmark_text": bench_text,
                "score_text": f"{score:.2f} 分",
                "unbuffed_score_text": f"{unb_score:.2f} 分",
                "buff_gain_text": f"{buff_gain:+.1f}%",
                "progress_percent": round(min(100.0, max(0.0, score)), 1),
                "unbuffed_progress_percent": round(min(100.0, max(0.0, unb_score)), 1),
                "encounter_note": encounter_note,
                "has_combat": has_combat,
                "combat_metrics": combat_metrics,
                "healing_rows": healing_rows,
                "healing_skill_count": len(raw_healing_skills),
                "protection_rows": protection_rows,
                "protection_empty_note": protection_empty_note,
                "cast_pills": cast_pills,
            },
        )
    if not prepared_tasks:
        return None
    unb_total_score = _to_float(
        unbuffed_root.get("score"),
        min(100.0, max(0.0, _to_float(unbuffed_root.get("coefficient")) * 100.0)),
    )
    rec_total_score = _to_float(
        ranking.get("score"),
        min(100.0, max(0.0, _to_float(ranking.get("coefficient")) * 100.0)),
    )
    return {
        "tasks": prepared_tasks,
        "unbuffed_score_text": f"{unb_total_score:.2f} 分",
        "recommended_score_text": f"{rec_total_score:.2f} 分",
    }

def _prepare_talents(talents: Any) -> list[dict[str, str]]:
    prepared = []
    for talent_id in talents or []:
        try:
            talent = Talent(int(talent_id))
        except Exception:
            continue
        prepared.append({"name": talent.name, "icon": talent.icon})
    return prepared

async def render_equipment_rating_image(
    data: dict[str, Any],
    role_name: str,
    server_name: str,
    rating_equip: JX3PlayerAttribute | None = None,
    timeline_data: dict[str, Any] | None = None,
    rank_data: dict[str, Any] | None = None,
    race_rank_data: dict[str, Any] | None = None,
):
    meta = data["meta"]
    summary = data["summary"]
    policy_index = meta.get("rating_model") == "xiangzhi_policy_v1"
    kungfu = Kungfu.with_internel_id(meta["kungfu_id"])
    kungfu_id = int(_to_float(meta.get("kungfu_id"))) or (kungfu.id or 0)
    theme_color = kungfu.color if kungfu.name else "#4f6f87"
    is_therapy_rating = summary.get("metric") == "therapy_ruin_capacity"
    trial_land = (_prepare_trial_land(data.get("trial_land")) if kungfu.abbr == "D" and not is_therapy_rating else None)
    role_info, basic_attrs, detail_attrs = _prepare_attributes(summary, kungfu, rating_equip, kungfu_id)
    battle_time = _to_float(summary.get("battle_time"))
    haste_level = _haste_level(summary.get("current_haste"), kungfu_id)
    realm_score = summary.get("display_total_score")
    if realm_score is None:
        realm_score = summary.get("total_score", 0)
    summary_view = {
        **summary,
        "current_score_text": _format_number(summary.get("current_score")),
        "total_score_text": summary.get("display_total_score_text", f"{summary.get('display_total_score', 0):.1f}"),
        "grade_icon": _grade_icon(summary.get("grade", "D")),
        "grade_theme": _grade_theme(summary.get("grade", "D")),
        "realm": _cultivation_realm(realm_score),
        "battle_time_text": f"{battle_time:.1f}秒",
        "haste_level_text": f"当前{haste_level}段",
    }
    slots = _prepare_slots(
        data["slots"],
        _prepare_ring_combination_notes(data.get("combination_recommendations")),
        policy_index=policy_index,
    )
    chips = [
        meta.get("loop_name", "评级专用循环"),
        f"{meta.get('jcl', {}).get('weapon', '')}{meta.get('jcl', {}).get('haste', '')}",
        meta.get("income_name", "默认增益"),
        f"{summary.get('metric_name') or '承压能力'} {_format_number(summary.get('current_dps'))}"
        if is_therapy_rating else "",
        summary_view["haste_level_text"],
        summary_view["battle_time_text"],
    ]
    attribute_incomes = _prepare_attribute_incomes(summary)
    rank_score_text = ""
    if policy_index:
        chips = [f"配装评分 {summary['total_score']:.2f} 分"]
        ranked = summary.get("ranking")
        if ranked:
            score = ranked.get("score", min(100, max(0, 100 * ranked["coefficient"])))
            rank_score_text = f"{score:.2f} 分"
            chips.append(f"排名评分 {rank_score_text}")
    income_sample_values = {
        int(item["sample_value"]) for item in attribute_incomes if item.get("sample_value")
    }
    if len(income_sample_values) == 1:
        sample_points = next(iter(income_sample_values))
        attribute_income_caption = (
            f"每 {sample_points} 点属性承压提升" if is_therapy_rating else f"每 {sample_points} 点附魔提升"
        )
    else:
        attribute_income_caption = ""
    if policy_index:
        attribute_income_caption = f"推荐增益下，每 {sample_points} 点附魔可提升的评分" if len(income_sample_values) == 1 else "推荐增益下，每份附魔可提升的评分"
    xiangzhi_tasks = _prepare_xiangzhi_tasks(data, summary) if policy_index else None
    use_folio_spread = bool((trial_land and trial_land.get("status") == "ok") or xiangzhi_tasks)
    metric_unit = "指数" if policy_index else ("承压" if is_therapy_rating else "DPS")
    upgrade_base_metric = (
        _to_float(summary.get("rating_current_capacity") or summary.get("current_dps"))
        if is_therapy_rating else _to_float(summary.get("current_dps"))
    )
    # 联合评级成功才合并双剑。失败或旧接口没有组合时，页头和优先级仍可推荐有效的单换。
    weapon_group = _prepare_weapon_group(data["weapon_group"]) if data.get("weapon_group") else None
    priority_slots = slots
    if weapon_group:
        priority_slots = [slot for slot in slots if slot["location_code"] not in (0, 1)]
        priority_slots.append(weapon_group)
    top_upgrades = _prepare_top_upgrades(
        priority_slots,
        data.get("combination_recommendations"),
        upgrade_base_metric,
        metric_unit,
    )
    talent_ids = summary.get("talents") or (XIANGZHI_POLICY_TALENTS if policy_index else None)
    html = Template(
        read(build_path(TEMPLATES, ["jx3", "equipment_rating.html"])),
    ).render(
        font = Path(build_path(ASSETS, ["font", "PingFangSC-Semibold.otf"])).as_uri(),
        realm_calligraphy_font = Path(build_path(ASSETS, ["font", "ZhiMangXing-Rating.woff2"])).as_uri(),
        realm_serif_font = Path(build_path(ASSETS, ["font", "ZCOOLXiaoWei-Rating.woff2"])).as_uri(),
        use_folio_spread = use_folio_spread,
        top_upgrades = top_upgrades,
        metric_unit = metric_unit,
        theme_color = theme_color,
        role_name = role_name or "未命名配装",
        server_name = server_name,
        kungfu_name = kungfu.name or "未知心法",
        kungfu_icon = Path(kungfu.icon).as_uri(),
        meta = meta,
        summary = summary_view,
        rank_score_text = rank_score_text,
        header_avatar = _rating_avatar(),
        header_summary = {
            **_prepare_header_summary(summary_view, priority_slots),
            "title": (
                f"{kungfu.name}·{summary_view['realm']['cert_name']}"
                if kungfu.name else summary_view["realm"]["cert_name"]
            ),
        },
        role_info = role_info,
        basic_attrs = basic_attrs,
        detail_attrs = detail_attrs,
        attribute_incomes = attribute_incomes,
        attribute_income_caption = attribute_income_caption,
        adaptive_consumables = _prepare_adaptive_consumables(
            data.get("adaptive_consumables"),
            kungfu_id,
        ),
        trial_land = trial_land,
        xiangzhi_tasks = xiangzhi_tasks,
        equipment_rating_rank = rank_data,
        race_rank = race_rank_data,
        rating_timeline = _prepare_rating_timeline(timeline_data, wide = use_folio_spread),
        equipment_rating_qrcode = _rating_group_qrcode(),
        tank_vitality_conversion = _prepare_tank_vitality_conversion(summary, kungfu),
        distribution = _prepare_distribution_view(meta.get("kungfu_id")),
        slots = slots,
        weapon_group = weapon_group,
        talents = _prepare_talents(talent_ids),
        warnings = data.get("warnings", []),
        chips = [chip for chip in chips if chip],
    )
    return await generate(
        html,
        ".rating-canvas",
        segment = True,
        wait_for_network = True,
        viewport = {
            "width": 2424 if use_folio_spread else 1220,
            "height": 1900,
        },
    )

async def finish_equipment_rating_response(matcher: Matcher, image: Any):
    try:
        await matcher.finish(image)
    except ActionFailed as exc:
        logger.warning(f"装备评级结果发送失败，已尝试文本降级：{exc}")
        try:
            await matcher.finish(EQUIPMENT_RATING_IMAGE_SEND_FAILED)
        except ActionFailed as fallback_exc:
            logger.error(f"装备评级文本降级发送仍失败：{fallback_exc}")

async def _send_equipment_rating_started(matcher: Matcher):
    try:
        await matcher.send(EQUIPMENT_RATING_STARTED)
    except ActionFailed as exc:
        logger.warning(f"装备评级开始提示发送失败，继续计算：{exc}")

async def _resolve_equipment_rating_target(
    event: GroupMessageEvent,
    matcher: Matcher,
    server_arg: str,
    kungfu_arg: str,
) -> tuple[str, int]:
    server = Server(server_arg, event.group_id).server
    kungfu_id = Kungfu(kungfu_arg).id
    if server is None:
        await matcher.finish(PROMPT.ServerNotExist)
    if kungfu_id is None:
        await matcher.finish(PROMPT.KungfuNotExist)
    return server, int(kungfu_id)

async def _resolve_equipment_rating_player(
    matcher: Matcher,
    server: str,
    role_id: str,
    *,
    refresh_tuilan: bool = True,
):
    player_data = await _try_resolve_equipment_rating_player(server, role_id, refresh_tuilan = refresh_tuilan)
    if player_data is None:
        await matcher.finish(PROMPT.PlayerNotExist)
    return player_data

async def _try_resolve_equipment_rating_player(
    server: str,
    role_id: str,
    *,
    refresh_tuilan: bool = True,
):
    try:
        if role_id.isdigit():
            player_data = await search_player(
                role_name = role_id,
                role_id = role_id,
                server_name = server,
                local_lookup = True,
            )
            if player_data.roleId == "":
                player_data = await get_uid_data(role_id = role_id, server = server, msg = False)
        else:
            player_data = await search_player(role_name = role_id, server_name = server)
        if player_data.roleId == "":
            return None
        if refresh_tuilan:
            await JX3PlayerAttribute.from_tuilan(player_data.roleId, player_data.serverName, player_data.globalRoleId)
        return player_data
    except Exception:
        return None

def _auto_select_rating_pve_tag(kungfu_id: int) -> str | None:
    if kungfu_id in SPECIAL_PVE_KUNGFU_TAGS:
        return SPECIAL_PVE_KUNGFU_TAGS[kungfu_id]
    abbr = Kungfu.with_internel_id(kungfu_id).abbr
    if abbr == "T":
        return "TPVE"
    if abbr == "N":
        return "HPSPVE"
    if abbr == "D":
        return "DPSPVE"
    return None

async def _rating_pve_kungfu_options(global_role_id: int) -> list[dict[str, Any]]:
    all_equips = await JX3PlayerAttribute.from_database(global_role_id, "", True)
    if not all_equips:
        return []

    latest_by_kungfu: dict[int, JX3PlayerAttribute] = {}
    for equip in all_equips:
        kungfu_id = int(equip.kungfu_id)
        if equip.tag != "PVE":
            continue
        tag = _auto_select_rating_pve_tag(kungfu_id)
        if tag is None:
            continue
        current = latest_by_kungfu.get(kungfu_id)
        if current is None or equip.timestamp > current.timestamp:
            latest_by_kungfu[kungfu_id] = equip

    options: list[dict[str, Any]] = []
    for kungfu_id, equip in sorted(latest_by_kungfu.items(), key = lambda item: item[1].timestamp, reverse = True):
        kungfu = Kungfu.with_internel_id(kungfu_id, convert_to_pc = True)
        tag = _auto_select_rating_pve_tag(kungfu_id)
        if tag is None:
            continue
        options.append({
            "tag": tag,
            "kungfu_id": kungfu_id,
            "name": kungfu.name or str(kungfu_id),
        }, )
    return options

async def _default_rating_pve_kungfu_id(global_role_id: int) -> int | None:
    equip = await JX3PlayerAttribute.from_database(global_role_id, "DPSPVE", False)
    if equip is None:
        return None
    return int(equip.kungfu_id)

def _format_special_pve_kungfu_selection(options: list[dict[str, Any]]) -> str:
    msg = "检测到该玩家有多个可用于装备评级的 PVE 心法装备，请先选择心法："
    for index, option in enumerate(options, start = 1):
        msg += f"\n{index}. {option['name']}"
    return msg

def _equipment_rating_pve_tag(kungfu_id: int) -> str:
    kungfu_id = normalize_kungfu_id(kungfu_id)
    if kungfu_id in SPECIAL_PVE_KUNGFU_TAGS:
        return SPECIAL_PVE_KUNGFU_TAGS[kungfu_id]
    abbr = Kungfu.with_internel_id(kungfu_id).abbr
    if abbr == "T":
        return "TPVE"
    if abbr == "N":
        return "HPSPVE"
    return "DPSPVE"

async def _build_equipment_rating_payload(
    event: GroupMessageEvent,
    matcher: Matcher,
    server_arg: str,
    role_id: str,
    kungfu_arg: str,
):
    server, kungfu_id = await _resolve_equipment_rating_target(event, matcher, server_arg, kungfu_arg)
    return await _build_equipment_rating_payload_by_kungfu(matcher, server, role_id, kungfu_id)

async def _build_equipment_rating_payload_by_kungfu(
    matcher: Matcher,
    server: str,
    role_id: str,
    kungfu_id: int,
):
    player_data = await _resolve_equipment_rating_player(matcher, server, role_id)
    pve_tag = _equipment_rating_pve_tag(kungfu_id)
    pve_equips = await JX3PlayerAttribute.from_database(int(player_data.globalRoleId), pve_tag, all = True)
    target_equip = next(
        (equip for equip in pve_equips or [] if equip.kungfu_id == kungfu_id and equip.tag == "PVE"),
        None,
    )
    if target_equip is None and pve_equips:
        pc_kungfu_id = normalize_kungfu_id(kungfu_id)
        if pc_kungfu_id and pc_kungfu_id != kungfu_id:
            target_equip = next(
                (equip for equip in pve_equips
                 if normalize_kungfu_id(equip.kungfu_id) == pc_kungfu_id and equip.tag == "PVE"),
                None,
            )
    if target_equip is None:
        kungfu_name = Kungfu.with_internel_id(kungfu_id, convert_to_pc = True).name or ""
        attribute_command = f"属性 {player_data.serverName} {player_data.roleName} {kungfu_name}".rstrip()
        await matcher.finish(f"未找到该心法对应的 PVE 装备，请先发送「{attribute_command}」查询属性后重试。")

    payload = {
        "kungfu_id": int(kungfu_id),
        "jcl_data": normalize_calculator_jcl_data(target_equip.equip_lines),
        "role": {
            "name": player_data.roleName,
            "server": player_data.serverName,
            "global_role_id": int(player_data.globalRoleId),
        },
        "candidate_level": {
            "min": 1170,
            "max": 1300,
        },
    }
    return payload, player_data, target_equip

async def _build_equipment_rating_payload_by_pzid(
    matcher: Matcher,
    pzid: int,
) -> tuple[dict[str, Any], str, str, None]:
    instance = await JX3BOXCalculator.with_pzid(pzid)
    if isinstance(instance, str):
        await matcher.finish(instance)
    payload = {
        "kungfu_id": int(instance.kungfu_id),
        "jcl_data": normalize_calculator_jcl_data(instance.jcl_data),
        "role": {
            "name": f"魔盒配装 {pzid}",
            "server": "JX3BOX",
            "global_role_id": 0,
        },
        "candidate_level": {
            "min": 1170,
            "max": 1300,
        },
    }
    return payload, f"魔盒配装 {pzid}", "JX3BOX", None

async def _request_equipment_rating_data(payload: dict[str, Any]) -> dict[str, Any] | str:
    try:
        response = await Request(
            f"{Config.jx3.api.calculator_url}/equipment_rating",
            params = payload,
        ).post(
            timeout = 300,
        )
        result = response.json()
    except Exception as exc:
        return f"装备评级计算失败：{exc}"

    if result.get("code") != 200:
        return result.get("msg", "装备评级计算失败。")
    data = result.get("data")
    if not isinstance(data, dict):
        return "装备评级计算失败：calculator 返回数据为空。"
    return data

async def _finish_equipment_rating_calculation(
    matcher: Matcher,
    payload: dict[str, Any],
    role_name: str,
    server_name: str,
    rating_equip: JX3PlayerAttribute | None,
    role_id: str = "",
    global_role_id: int = 0,
):
    race_rank_task = (
        asyncio.create_task(get_equipment_rating_race_rank(global_role_id)) if global_role_id > 0 else None
    )
    rating_payload = {
        **payload,
        "include_trial_land": True,
        "include_timeline": True,
        "timeline_bin_size": EQUIPMENT_RATING_TIMELINE_BIN_SIZE,
        "timeline_rolling_window": EQUIPMENT_RATING_TIMELINE_ROLLING_WINDOW,
    }
    data = await _request_equipment_rating_data(rating_payload)
    if isinstance(data, str):
        if race_rank_task is not None:
            race_rank_task.cancel()
            try:
                await race_rank_task
            except asyncio.CancelledError:
                pass
            except Exception as exc:
                logger.warning(f"装备评级百强数据清理失败：{exc}")
        await matcher.finish(data)
    if global_role_id <= 0 and rating_equip is not None:
        global_role_id = int(rating_equip.global_role_id)
    rank_data = None
    if rating_equip is not None:
        try:
            rank_data = record_equipment_rating_rank(data, role_name, server_name, role_id, global_role_id)
        except Exception as exc:
            logger.warning(f"装备评级排名记录失败：{exc}")
    if "rating_timeline" in data:
        raw_timeline = data.get("rating_timeline")
        timeline_data = raw_timeline if isinstance(raw_timeline, dict) else None
    else:
        timeline_data = await _request_equipment_rating_timeline(data, payload)
    race_rank_data = None
    if race_rank_task is not None:
        try:
            race_rank_data = await race_rank_task
        except Exception as exc:
            logger.warning(f"装备评级百强数据生成失败：{exc}")
    await finish_equipment_rating_response(
        matcher,
        await render_equipment_rating_image(
            data,
            role_name,
            server_name,
            rating_equip,
            timeline_data,
            rank_data,
            race_rank_data,
        ),
    )

async def _resolve_bare_equipment_rating_kungfu_id(
    matcher: Matcher,
    state: T_State,
    player_data: RoleData,
    server: str,
    role_arg: str,
    use_public_loop_list: bool,
) -> int | None:
    global_role_id = int(player_data.globalRoleId)
    options = await _rating_pve_kungfu_options(global_role_id)
    if len(options) == 1:
        return int(options[0]["kungfu_id"])
    if len(options) > 1:
        state["equipment_rating_kungfu_options"] = options
        state["equipment_rating_server"] = server
        state["equipment_rating_role_arg"] = role_arg
        state["equipment_rating_use_public_loop_list"] = use_public_loop_list
        await matcher.send(_format_special_pve_kungfu_selection(options))
        return None

    kungfu_id = await _default_rating_pve_kungfu_id(global_role_id)
    if kungfu_id is None:
        attribute_command = f"属性 {player_data.serverName} {player_data.roleName}"
        await matcher.finish(f"未找到该角色可用于评级的 PVE 装备，请先发送「{attribute_command}」查询属性后重试。")
    return kungfu_id

async def _handle_equipment_rating_pzid(
    event: GroupMessageEvent,
    matcher: Matcher,
    state: T_State,
    pzid: int,
    use_public_loop_list: bool,
):
    payload, role_name, server_name, rating_equip = await _build_equipment_rating_payload_by_pzid(matcher, pzid)
    kungfu_id = int(payload["kungfu_id"])
    if use_public_loop_list or await _equipment_rating_needs_loop_selection(kungfu_id):
        loop_instance = JX3BOXCalculator(kungfu_id = kungfu_id)
        loops = await _fetch_equipment_rating_loop_entries(event, loop_instance)
        if isinstance(loops, str):
            await matcher.finish(loops)
        state["equipment_rating_pzid"] = pzid
        state["equipment_rating_kungfu_id"] = kungfu_id
        state["equipment_rating_loops"] = loops
        await matcher.send(_format_equipment_rating_loop_list(loops))
        return

    await _send_equipment_rating_started(matcher)
    await _finish_equipment_rating_calculation(
        matcher,
        payload,
        role_name,
        server_name,
        rating_equip,
    )

async def _handle_equipment_rating_role(
    event: GroupMessageEvent,
    matcher: Matcher,
    state: T_State,
    server: str,
    role_arg: str,
    kungfu_id: int,
    use_public_loop_list: bool,
):
    payload, player_data, rating_equip = await _build_equipment_rating_payload_by_kungfu(
        matcher,
        server,
        role_arg,
        kungfu_id,
    )
    if use_public_loop_list or await _equipment_rating_needs_loop_selection(kungfu_id):
        loop_instance = UniversalCalculator(kungfu_id = kungfu_id)
        loops = await _fetch_equipment_rating_loop_entries(event, loop_instance)
        if isinstance(loops, str):
            await matcher.finish(loops)
        state["equipment_rating_server"] = server
        state["equipment_rating_role_arg"] = role_arg
        state["equipment_rating_kungfu_id"] = kungfu_id
        state["equipment_rating_loops"] = loops
        await matcher.send(_format_equipment_rating_loop_list(loops))
        return

    await _send_equipment_rating_started(matcher)
    await _finish_equipment_rating_calculation(
        matcher,
        payload,
        player_data.roleName,
        player_data.serverName,
        rating_equip,
        player_data.roleId,
        int(player_data.globalRoleId),
    )

async def handle_equipment_rating_support(matcher: Matcher, args: Message):
    query = args.extract_plain_text().strip()
    if len(query.split()) > 1:
        await matcher.finish("参考格式：装备评级支持\n参考格式：装备评级支持 <心法名>")
    data = await _fetch_supported_equipment_rating_data()
    if isinstance(data, str):
        await matcher.finish(data)
    kungfus = data.get("kungfus") or []
    if query == "":
        await matcher.finish(_format_supported_kungfu_list(data))
    if query.isdigit():
        kungfu_id = int(query)
    else:
        kungfu_id = Kungfu(query).id or 0
    if kungfu_id == 0:
        await matcher.finish(PROMPT.KungfuNotExist)
    item = _find_supported_kungfu(kungfus, kungfu_id)
    if item is None:
        kungfu = Kungfu.with_internel_id(kungfu_id, convert_to_pc = True)
        kungfu_name = kungfu.name or "该心法"
        await matcher.finish(f"{kungfu_name} 暂无默认评级方案。可发起装备评级查看可选循环。")
    await matcher.finish(_format_supported_kungfu_detail(item))

async def handle_equipment_rating(event: GroupMessageEvent, matcher: Matcher, state: T_State, args: Message):
    plain_text = args.extract_plain_text().strip()
    if plain_text == "":
        matcher.stop_propagation()
        await matcher.finish(await _render_equipment_rating_help_image())
    if plain_text.lower() in EQUIPMENT_RATING_HELP_KEYWORDS:
        await matcher.finish(await _render_equipment_rating_help_image())
    arg = plain_text.split()
    if len(arg) not in [1, 2, 3, 4]:
        await matcher.finish(PROMPT.ArgumentCountInvalid + "\n" + EQUIPMENT_RATING_USAGE)
    use_public_loop_list = False
    if arg[-1] in RATING_LOOP_LIST_KEYWORDS:
        use_public_loop_list = True
        arg = arg[:-1]
    if len(arg) not in [1, 2, 3]:
        await matcher.finish("评级列表参数仅支持放在命令末尾，用于选择评级循环。\n" + EQUIPMENT_RATING_USAGE)

    if len(arg) == 1:
        if not arg[0].isdigit():
            await matcher.finish(PROMPT.ArgumentCountInvalid + "\n" + EQUIPMENT_RATING_USAGE)
        await _handle_equipment_rating_pzid(event, matcher, state, int(arg[0]), use_public_loop_list)
        return

    server = Server(arg[0], event.group_id).server
    if server is None:
        await matcher.finish(PROMPT.ServerNotExist)

    resolved_player_data = None
    if len(arg) == 2 and arg[1].isdigit():
        resolved_player_data = await _try_resolve_equipment_rating_player(server, arg[1])
        if resolved_player_data is None:
            await _handle_equipment_rating_pzid(event, matcher, state, int(arg[1]), use_public_loop_list)
            return

    if len(arg) == 2:
        player_data = resolved_player_data or await _resolve_equipment_rating_player(matcher, server, arg[1])
        kungfu_id = await _resolve_bare_equipment_rating_kungfu_id(
            matcher,
            state,
            player_data,
            server,
            arg[1],
            use_public_loop_list,
        )
        if kungfu_id is None:
            return
    else:
        kungfu_id = Kungfu(arg[2]).id
        if kungfu_id is None:
            await matcher.finish(PROMPT.KungfuNotExist)

    await _handle_equipment_rating_role(event, matcher, state, server, arg[1], kungfu_id, use_public_loop_list)

async def handle_equipment_rating_loop_order(
    event: GroupMessageEvent,
    matcher: Matcher,
    state: T_State,
    loop_order: Message,
):
    num = loop_order.extract_plain_text().strip()
    if not num.isdigit():
        await matcher.finish("循环选择有误，请重新发起命令！")
    if "equipment_rating_kungfu_options" in state:
        options = state.get("equipment_rating_kungfu_options")
        server = state.get("equipment_rating_server")
        role_arg = state.get("equipment_rating_role_arg")
        use_public_loop_list = bool(state.get("equipment_rating_use_public_loop_list"))
        if not isinstance(options, list) or not isinstance(server, str) or not isinstance(role_arg, str):
            await matcher.finish("装备评级会话已失效，请重新发起命令。")
        index = int(num)
        if index < 1 or index > len(options):
            await matcher.finish("超出可选范围，请重新发起命令！")
        kungfu_id = int(options[index - 1]["kungfu_id"])
        state.pop("equipment_rating_kungfu_options", None)
        state.pop("equipment_rating_use_public_loop_list", None)
        state.pop("rating_jcl_order", None)

        await _handle_equipment_rating_role(event, matcher, state, server, role_arg, kungfu_id, use_public_loop_list)
        if "equipment_rating_loops" in state:
            await matcher.reject()
        return

    loops = state.get("equipment_rating_loops")
    pzid = state.get("equipment_rating_pzid")
    if isinstance(loops, list) and isinstance(pzid, int):
        index = int(num)
        if index < 1 or index > len(loops):
            await matcher.finish("超出可选范围，请重新发起命令！")
        await _send_equipment_rating_started(matcher)
        payload, role_name, server_name, rating_equip = await _build_equipment_rating_payload_by_pzid(matcher, pzid)
        payload = _apply_equipment_rating_loop(payload, loops[index - 1])
        await _finish_equipment_rating_calculation(
            matcher,
            payload,
            role_name,
            server_name,
            rating_equip,
        )
        return

    server = state.get("equipment_rating_server")
    role_arg = state.get("equipment_rating_role_arg")
    kungfu_id = state.get("equipment_rating_kungfu_id")
    if (not isinstance(loops, list) or not isinstance(server, str) or not isinstance(role_arg, str)
            or not isinstance(kungfu_id, int)):
        await matcher.finish("装备评级会话已失效，请重新发起命令。")
    index = int(num)
    if index < 1 or index > len(loops):
        await matcher.finish("超出可选范围，请重新发起命令！")
    payload, player_data, rating_equip = await _build_equipment_rating_payload_by_kungfu(
        matcher,
        server,
        role_arg,
        kungfu_id,
    )
    payload = _apply_equipment_rating_loop(payload, loops[index - 1])
    await _send_equipment_rating_started(matcher)
    await _finish_equipment_rating_calculation(
        matcher,
        payload,
        player_data.roleName,
        player_data.serverName,
        rating_equip,
        player_data.roleId,
        int(player_data.globalRoleId),
    )
