from typing import Any, Literal
from collections import defaultdict
from html import escape
import math
from jinja2 import Template
from httpx import AsyncClient, HTTPError

from src.config import Config
from src.const.path import ASSETS, TEMPLATES
from src.const.jx3.kungfu import Kungfu
from src.utils.file import read
from src.utils.analyze import sort_dict_list
from src.utils.time import Time
from src.utils.tcs_rank import save_tcs_rank_data
from src.utils.generate import generate
from src.templates import SimpleHTML, HTMLSourceCode, get_saohua

from src.utils.database import rank_db as db
from src.utils.database.classes import CQCRank, THRRank

from ._template import (
    bla_template_body,
    fal_table_head,
    fal_template_body,
    yxc_table,
    hps_detail_template_body_main,
    hps_detail_template_body_sub,
    rod_table_head,
    rod_template_body,
    rod_css,
    asn_qte_table,
    asn_qte_template_body_main,
    lgz_table,
    lgz_detail_template_body_main,
    lgz_detail_template_body_sub,
    lnx_template_body,
    qjh_template_body,
)

def save_data(data: dict[str, dict[str, int | str]], value_type: bool, rank_key: Literal["THR", "CQC"]) -> None:
    """
    value_type(bool): `1/True` for dps, `0/False` for hps
    """
    if rank_key == "THR":
        rank_model = THRRank
    else:
        rank_model = CQCRank
    key = "damage" if value_type else "health"
    for role_full_name, role_data in data.items():
        role_name, server_name = role_full_name.split("·")
        kungfu_id = int(role_data["kungfu_id"])
        total_damage = 0
        total_health = 0
        damage_per_second = 0
        health_per_second = 0
        if value_type:
            total_damage = role_data[f"total_{key}"]
            damage_per_second = role_data[f"{key}_per_second"]
        else:
            total_health = role_data[f"total_{key}"]
            health_per_second = role_data[f"{key}_per_second"]
        to_judge_value = total_damage if value_type else total_health
        current_record: CQCRank | THRRank | Any = db.where_one(
            rank_model(),
            f"role_name = ? AND server_name = ? AND total_{key} = ?",
            role_name,
            server_name,
            to_judge_value,
            default = None,
        )
        if current_record is not None:
            continue
        new_data = rank_model(
            role_name = role_name,
            server_name = server_name,
            kungfu_id = kungfu_id,
        )
        if value_type:
            setattr(new_data, f"total_{key}", total_damage)
            setattr(new_data, f"{key}_per_second", damage_per_second)
        else:
            setattr(new_data, f"total_{key}", total_health)
            setattr(new_data, f"{key}_per_second", health_per_second)
        db.save(new_data)

# Chi Qing Chuan
async def CQCAnalyze(file_name: str, url: str, anonymous: bool = False, user_id: int = 0):
    async with AsyncClient(verify = False) as client:
        resp = await client.post(
            f"{Config.jx3.api.cqc_url}/cqc_analyze",
            json = {
                "jcl_url": url,
                "jcl_name": file_name,
            },
            timeout = 600,
        )
        data = resp.json()

    final_dps = []
    final_hps = []

    for player_name, player_data in data["data"][0].items():
        if anonymous:
            player_name = "匿名玩家"
        kungfu: Kungfu = Kungfu.with_internel_id(int(player_data["kungfu_id"]))
        final_dps.append(
            Template(bla_template_body).render(
                icon = kungfu.icon,
                name = player_name,
                rdps = "{:,}".format(int(player_data["total_damage"])),
                display = str(
                    round(player_data["total_damage"] / list(data["data"][0].values())[0]["total_damage"], 4) * 100,
                ),
                color = kungfu.color,
                percent = "{:,}".format(int(player_data["damage_per_second"])),
            ),
        )

    for player_name, player_data in data["data"][1].items():
        if anonymous:
            player_name = "匿名玩家"
        kungfu: Kungfu = Kungfu.with_internel_id(int(player_data["kungfu_id"]))
        final_hps.append(
            Template(bla_template_body.replace("dps-num", "hps-num")).render(
                icon = kungfu.icon,
                name = player_name,
                rdps = "{:,}".format(int(player_data["total_health"])),
                display = str(
                    round(player_data["total_health"] / list(data["data"][1].values())[0]["total_health"], 4) * 100,
                ),
                color = kungfu.color,
                percent = "{:,}".format(int(player_data["health_per_second"])),
            ),
        )
    if not anonymous:
        try:
            save_data(data["data"][0], True, "CQC")
            save_data(data["data"][1], False, "CQC")
        except Exception:
            pass

    html = str(
        SimpleHTML(
            "jx3",
            "cqc_dps",
            title = "Inkar Suki 池清川P2战斗分析",
            battle_time = str(data["battle_time"]) + "s",
            dps_stastic = "\n".join(final_dps),
            hps_stastic = "\n".join(final_hps),
            saohua = get_saohua(),
            font = ASSETS + "/font/PingFangSC-Semibold.otf",
        ),
    )
    dps_image = await generate(html, ".container", segment = True)
    return dps_image

# First Attacking List
async def FALAnalyze(file_name: str, url: str, anonymous: bool = False, user_id: int = 0):
    async with AsyncClient(verify = False) as client:
        resp = await client.post(
            f"{Config.jx3.api.cqc_url}/fal_analyze",
            json = {
                "jcl_url": url,
                "jcl_name": file_name,
            },
            timeout = 600,
        )
        data = resp.json()
    tables = []
    for each_record in data["data"]:
        releaser_name = each_record["releaser_name"]
        # if anonymous:
        #     releaser_name = "匿名玩家"
        tables.append(
            Template(fal_template_body).render(
                time = Time(each_record["time"]).format("%H:%M:%S"),
                releaser = releaser_name + "<br>（" + str(each_record["releaser_id"]) + "）",
                target = each_record["target_name"] + "<br>（" + str(each_record["target_id"]) + "/" +
                str(each_record["target_template_id"]) + "）",
                skill = str(each_record["skill_id"]),
            ),
        )
    html = str(
        HTMLSourceCode(
            application_name = "开怪统计",
            table_head = fal_table_head,
            table_body = "\n".join(tables),
        ),
    )
    image = await generate(html, ".container", segment = True)
    return image

# Yin Xue Chen
async def YXCAnalyze(file_name: str, url: str, anonymous: bool = False, user_id: int = 0):
    async with AsyncClient(verify = False) as client:
        resp = await client.post(
            f"{Config.jx3.api.cqc_url}/yxc_analyze",
            json = {
                "jcl_url": url,
                "jcl_name": file_name,
            },
            timeout = 600,
        )
        data = resp.json()
    tables = []
    final_tables = []
    for each_record in data["data"]:
        if each_record == {}:
            final_tables.append(
                Template(yxc_table).render(
                    tables = "\n".join(tables),
                ),
            )
            tables = []
            continue
        player_name = each_record["name"]
        if anonymous:
            player_name = "匿名玩家"
        tables.append(
            Template(hps_detail_template_body_main).render(
                icon = Kungfu.with_internel_id(int(each_record["kungfu_id"]), True).icon,
                name = player_name,
                value = each_record["value"],
            ),
        )
        skills = dict(sorted(each_record["skills"].items(), key = lambda item: sum(item[1]), reverse = True))
        for skill_name, skill_values in skills.items():
            tables.append(
                Template(hps_detail_template_body_sub).render(
                    name = skill_name,
                    count = len(skill_values),
                    value = sum(skill_values),
                    percent = str(round(sum(skill_values) / each_record["value"] * 100, 2)) + "%",
                ),
            )
    html = Template(
        read(TEMPLATES + "/jx3/health_detail.html"),
    ).render(
        font = ASSETS + "/font/PingFangSC-Semibold.otf",
        tables = "\n".join(final_tables),
        saohua = get_saohua(),
        function_name = "尹雪尘承伤统计",
    )
    image = await generate(html, ".container", segment = True)
    return image

def _tcs_safe_int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0

def build_tcs_analysis_data(raw_data: Any, anonymous: bool = False) -> list[list[dict[str, Any]]]:
    if isinstance(raw_data, dict):
        raw_data = raw_data.get("data")
    records = raw_data if isinstance(raw_data, list) else []
    groups: list[list[dict[str, Any]]] = []
    current_group: list[dict[str, Any]] = []

    for record in records:
        if record == {}:
            if current_group:
                groups.append(current_group)
                current_group = []
            continue
        if not isinstance(record, dict):
            continue

        total = max(0, _tcs_safe_int(record.get("value")))
        raw_skills = record.get("skills")
        raw_skills = raw_skills if isinstance(raw_skills, dict) else {}
        skills = []
        for skill_name, raw_values in raw_skills.items():
            if not isinstance(raw_values, list):
                continue
            values = [_tcs_safe_int(value) for value in raw_values]
            skill_total = sum(values)
            skills.append(
                {
                    "name": str(skill_name),
                    "count": len(values),
                    "value": skill_total,
                    "percent": f"{skill_total / total * 100:.2f}%" if total else "0.00%",
                },
            )
        skills.sort(key = lambda skill: skill["value"], reverse = True)

        kungfu = Kungfu.with_internel_id(_tcs_safe_int(record.get("kungfu_id")), True)
        current_group.append(
            {
                "name": "匿名玩家" if anonymous else str(record.get("name") or "未知玩家"),
                "icon": kungfu.icon,
                "value": total,
                "skills": skills,
            },
        )

    if current_group:
        groups.append(current_group)
    return groups

def _build_tcs_metric_data(raw_data: Any, anonymous: bool) -> dict[str, Any]:
    metric = raw_data if isinstance(raw_data, dict) else {}
    groups = build_tcs_analysis_data(metric.get("players"), anonymous)
    players = sorted(
        (player for group in groups for player in group),
        key = lambda player: player["value"],
        reverse = True,
    )
    total = max(0, _tcs_safe_int(metric.get("total", sum(player["value"] for player in players))))
    for player in players:
        player["percent"] = f"{player['value'] / total * 100:.2f}%" if total else "0.00%"
    return {
        "total": total,
        "unattributed": max(0, _tcs_safe_int(metric.get("unattributed"))),
        "players": players,
    }

def build_tcs_rounds_data(raw_data: Any, anonymous: bool = False) -> list[dict[str, Any]]:
    if isinstance(raw_data, dict) and isinstance(raw_data.get("rounds"), list):
        rounds = []
        for index, record in enumerate(raw_data["rounds"], 1):
            if not isinstance(record, dict):
                continue
            if not any(isinstance(record.get(key), dict) for key in ("tank_healing", "sword_damage")):
                continue
            tank = record.get("tank")
            tank = tank if isinstance(tank, dict) else {}
            rounds.append({
                "order": max(1, _tcs_safe_int(record.get("order", index))),
                "tank_name": "匿名玩家" if anonymous else str(tank.get("name") or "未记录"),
                "tank_healing": _build_tcs_metric_data(record.get("tank_healing"), anonymous),
                "sword_damage": (
                    _build_tcs_metric_data(record["sword_damage"], anonymous)
                    if isinstance(record.get("sword_damage"), dict) else None
                ),
            })
        return rounds

    # Older services only return healing groups separated by {}.
    rounds = []
    for index, group in enumerate(build_tcs_analysis_data(raw_data, anonymous), 1):
        total = sum(player["value"] for player in group)
        for player in group:
            player["percent"] = f"{player['value'] / total * 100:.2f}%" if total else "0.00%"
        rounds.append({
            "order": index,
            "tank_name": "未记录",
            "tank_healing": {"total": total, "unattributed": 0, "players": group},
            "sword_damage": None,
        })
    return rounds

def render_tcs_analysis_html(raw_data: Any, anonymous: bool = False) -> str | None:
    rounds = build_tcs_rounds_data(raw_data, anonymous)
    if not rounds:
        return None

    return Template(read(TEMPLATES + "/jx3/tcs_detail.html"), autoescape = True).render(
        font = ASSETS + "/font/PingFangSC-Semibold.otf",
        rounds = rounds,
        saohua = get_saohua(),
    )

async def TCSAnalyze(file_name: str, url: str, anonymous: bool = False, user_id: int = 0):
    async with AsyncClient(verify = False) as client:
        resp = await client.post(
            f"{Config.jx3.api.cqc_url}/tcs_analyze",
            json = {
                "jcl_url": url,
                "jcl_name": file_name,
            },
            timeout = 600,
        )
        data = resp.json()
    if isinstance(data, dict) and data.get("code") not in (None, 200):
        return data.get("msg") or "田承嗣天陨一剑分析失败，请检查 JCL 是否完整。"
    html = render_tcs_analysis_html(data, anonymous)
    if html is None:
        return "未识别到天陨一剑统计记录，请检查 JCL 是否完整。"
    if not anonymous:
        save_tcs_rank_data(data)
    return await generate(html, ".container", segment = True)

# Reason of Death
async def RODAnalyze(file_name: str, url: str, anonymous: bool = False, user_id: int = 0):
    async with AsyncClient(verify = False) as client:
        resp = await client.post(
            f"{Config.jx3.api.cqc_url}/rod_analyze",
            json = {
                "jcl_url": url,
                "jcl_name": file_name,
            },
            timeout = 600,
        )
        data = resp.json()
    tables = []
    for each_record in data["data"]:
        # if anonymous:
        #     releaser_name = "匿名玩家"
        remark = ""
        skills = []
        for each_skill in each_record["final_damages"]:
            time = Time(each_skill["time"]).format("%H:%M:%S")
            name = each_skill["name"]
            damage = each_skill["effective_damage"]
            skills.append(
                f"[{time}]<span style=\"text-decoration: underline;\">{name}</span>：{damage}",
            )
        tables.append(
            Template(rod_template_body).render(
                time = Time(each_record["time"]).format("%H:%M:%S"),
                icon = Kungfu.with_internel_id(each_record["kungfu_id"], True).icon,
                name = each_record["name"],
                skills = ("<br>".join(skills) or "好像没有吃技能呢？<br>可能是战斗开始前死亡或者杯水到期等。"),
                remark = remark,
            ),
        )
    html = str(
        HTMLSourceCode(
            application_name = "重伤统计",
            table_head = rod_table_head,
            table_body = "\n".join(tables),
            additional_css = rod_css,
        ),
    )
    image = await generate(html, ".container", segment = True)
    return image

# Damage Per Second
async def DPSAnalyze(
    file_name: str,
    url: str,
    anonymous: bool = False,
    user_id: int = 0,
):
    async with AsyncClient(verify = False) as client:
        resp = await client.post(
            f"{Config.jx3.api.cqc_url}/dps_analyze",
            json = {
                "jcl_url": url,
                "jcl_name": file_name,
            },
            timeout = 600,
        )
        data = resp.json()
    if not data["data"]:
        return "分析失败，请检查 JCL 是否完整？如有必要请联系作者！"
    analyze_data = data["data"][0]
    tables = []
    final_tables = []
    boss_name = analyze_data["boss"]
    for value_type, rate_type, heading, unit in [
        ("damage", "damage_per_second", "伤害", "DPS"),
        ("health", "health_per_second", "治疗", "HPS"),
    ]:
        for each_record in sort_dict_list(
                analyze_data["values"],
                f"total_{value_type}",
        )[::-1]:
            if each_record[f"total_{value_type}"] == 0:
                continue
            tables.append(
                Template(hps_detail_template_body_main).render(
                    icon = Kungfu.with_internel_id(
                        int(each_record["kungfu_id"]),
                        True,
                    ).icon,
                    name = each_record["name"],
                    value = (
                        str(each_record[f"total_{value_type}"]) + "<br>" + str(each_record[rate_type]) + f" {unit}"
                    ),
                ),
            )
            skills = (each_record["skills"][value_type] if value_type == "health" else [])
            for skill in skills:
                tables.append(
                    Template(hps_detail_template_body_sub).render(
                        name = skill["name"],
                        count = (str(skill["count"]) + "（" + str(skill["critical"]) + "会心）"),
                        value = skill["value"],
                        percent = (str(
                            round(
                                skill["value"] / each_record[f"total_{value_type}"] * 100,
                                2,
                            ),
                        ) + "%"),
                    ),
                )
        final_tables.append(
            Template(yxc_table.replace("有效治疗", heading)).render(
                tables = "\n".join(tables),
            ),
        )
        tables = []
    html = Template(
        read(TEMPLATES + "/jx3/health_detail.html"),
    ).render(
        font = ASSETS + "/font/PingFangSC-Semibold.otf",
        tables = "\n".join(final_tables),
        saohua = get_saohua(),
        function_name = f"{boss_name} DPS HPS 统计",
    )
    image = await generate(html, ".container", segment = True)
    return image

# CalCuLator
async def CALAnalyze(file_name: str, url: str, anonymous: bool = False, user_id: int = 0):
    async with AsyncClient(verify = False) as client:
        resp = await client.post(
            f"{Config.jx3.api.calculator_url}/submit_jcl",
            json = {
                "url": url,
                "name": file_name,
                "user_id": user_id,
            },
            timeout = 600,
        )
        data = resp.json()
    if data["code"] != 200:
        if data["status"] == -1:
            return "请检查 JCL 名称，无法解析！\n参考格式：CAL-莫问-19285-紫武-常规循环.jcl\nCAL-心法名-加速等级-紫武/橙武-循环名.jcl"
        elif data["status"] == -2:
            return "请检查心法名称，无法识别该心法名称！"
    else:
        return "导入成功！\n发送「偏好 计算器来源 自定义」可使用导入的循环；\n发送「偏好 计算器来源 公用」可恢复使用公开循环！"

LNX_DECAY_RATE = 0.3
LNX_MAGNETIC_BUFF_ID = 33480
LNX_MAGNETIC_BUFF_NAME = "磁雷弱化"
LNX_VULNERABLE_DAMAGE_LIMIT = 2_200_000.0
LNX_PIE_COLORS = [
    "#597aa8",
    "#d58b55",
    "#72a983",
    "#b56d93",
    "#8b78c5",
    "#c9a44f",
]
LNX_PIE_OTHER_COLOR = "#a8b2c1"
LNX_KUNGFU_SHORT_NAMES = {
    "傲血战意": "傲血",
    "铁牢律": "铁牢",
    "紫霞功": "紫霞",
    "太虚剑意": "太虚",
    "花间游": "花间",
    "离经易道": "离经",
    "云裳心经": "云裳",
    "冰心诀": "冰心",
    "毒经": "毒经",
    "补天诀": "补天",
    "易筋经": "易筋",
    "洗髓经": "洗髓",
    "问水诀": "问水",
    "山居问水剑": "问水",
    "山居问水剑·悟": "问水",
    "莫问": "莫问",
    "相知": "相知",
    "凌海诀": "凌海",
    "隐龙诀": "隐龙",
    "无方": "无方",
    "孤锋诀": "孤锋",
    "山海心诀": "山海",
}

def _lnx_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []

def _lnx_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}

def _lnx_safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default

def _lnx_safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default

def _lnx_entity_key(entity: dict[str, Any], default_name: str) -> str:
    entity_id = str(entity.get("id", "")).strip()
    name = str(entity.get("name") or default_name).strip()
    entity_type = str(entity.get("type") or "").strip()
    kungfu_id = str(entity.get("kungfu_id") or "").strip()
    if entity_id and entity_id != "0":
        return f"id:{entity_id}"
    return f"name:{name}|type:{entity_type}|kungfu:{kungfu_id}"

def _lnx_entity(raw_entity: Any, default_name: str, anonymous: bool = False) -> dict[str, Any]:
    entity = _lnx_dict(raw_entity)
    name = str(entity.get("name") or default_name).strip() or default_name
    entity_type = str(entity.get("type") or "").strip()
    display_name = "匿名玩家" if anonymous and entity_type == "玩家" else name
    kungfu_id = _lnx_safe_int(entity.get("kungfu_id"), 0)
    kungfu = Kungfu.with_internel_id(kungfu_id, True)
    return {
        "key": _lnx_entity_key(entity, default_name),
        "id": entity.get("id", ""),
        "name": name,
        "display_name": display_name,
        "type": entity_type,
        "kungfu_id": kungfu_id,
        "kungfu_name": kungfu.name or "",
        "icon": kungfu.icon,
    }

def _lnx_reduction_percent(reduction: Any) -> float:
    return _lnx_safe_float(_lnx_dict(reduction).get("percent"), 0.0)

def _lnx_is_magnetic_vulnerability(reduction: Any) -> bool:
    data = _lnx_dict(reduction)
    return (
        _lnx_safe_int(data.get("buff_id"), 0) == LNX_MAGNETIC_BUFF_ID
        or str(data.get("name") or "").strip() == LNX_MAGNETIC_BUFF_NAME
    ) and _lnx_reduction_percent(data) < 0

def _lnx_target_reductions(wave: dict[str, Any], anonymous: bool) -> dict[str, list[dict[str, Any]]]:
    reductions: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in _lnx_list(wave.get("damage_reductions_by_player")):
        item_data = _lnx_dict(item)
        target = _lnx_entity(item_data.get("player"), "未知目标", anonymous)
        reductions[target["key"]].extend(_lnx_dict(reduction) for reduction in _lnx_list(item_data.get("reductions")))
    return reductions

def _lnx_vulnerability_multiplier(reductions: list[dict[str, Any]]) -> float:
    if any(_lnx_is_magnetic_vulnerability(reduction) for reduction in reductions):
        return 1.3
    return 1.0

def _lnx_restore_raw_damage(
    after_damage: float,
    vulnerability_multiplier: float,
    reductions: list[dict[str, Any]],
) -> tuple[float, float]:
    if after_damage <= 0:
        return 0.0, 0.0

    positive_percents = sorted(
        {percent
         for percent in (_lnx_reduction_percent(reduction) for reduction in reductions) if 0 < percent < 100},
        reverse = True,
    )
    for percent in [*positive_percents, 0.0]:
        denominator = vulnerability_multiplier * (1 - percent / 100)
        if denominator <= 0:
            continue
        raw_damage = after_damage / denominator
        if raw_damage * vulnerability_multiplier <= LNX_VULNERABLE_DAMAGE_LIMIT:
            return raw_damage, percent

    denominator = vulnerability_multiplier if vulnerability_multiplier > 0 else 1.0
    return min(after_damage / denominator, LNX_VULNERABLE_DAMAGE_LIMIT / denominator), 0.0

def _lnx_format_number(value: float) -> str:
    rounded = int(round(value))
    sign = "-" if rounded < 0 else ""
    amount = abs(rounded)
    if amount >= 10000:
        wan = amount / 10000
        if wan >= 100:
            return f"{sign}{wan:.0f}万"
        if wan >= 10:
            return f"{sign}{wan:.1f}万"
        return f"{sign}{wan:.2f}万"
    return f"{rounded:,}"

def _lnx_format_percent(value: float) -> str:
    if float(value).is_integer():
        return f"{int(value)}%"
    return f"{value:.1f}%"

def _lnx_role_view(entity: dict[str, Any]) -> dict[str, str]:
    entity_type = str(entity.get("type") or "")
    return {
        "name": str(entity.get("display_name") or entity.get("name") or "未知来源"),
        "icon": str(entity.get("icon") or ""),
        "type": entity_type if entity_type != "玩家" else "",
    }

def _lnx_short_text(value: Any, limit: int = 5) -> str:
    text = str(value or "").strip()
    if len(text) <= limit:
        return text
    return text[:limit] + "…"

def _lnx_short_role_name(entity: dict[str, Any]) -> str:
    name = str(entity.get("display_name") or entity.get("name") or "未知来源").strip()
    name = name.split("·", 1)[0]
    name = name.split("@", 1)[0]
    return _lnx_short_text(name, 5)

def _lnx_short_kungfu_name(kungfu_name: Any) -> str:
    name = str(kungfu_name or "").strip()
    if not name:
        return ""
    if name in LNX_KUNGFU_SHORT_NAMES:
        return LNX_KUNGFU_SHORT_NAMES[name]
    for suffix in ("心经", "心诀", "战意", "剑意", "易道", "问水剑", "诀", "经", "功"):
        if name.endswith(suffix) and len(name) > len(suffix) + 1:
            return _lnx_short_text(name[:-len(suffix)], 3)
    return _lnx_short_text(name, 3)

def _lnx_chart_entity_label(entity: dict[str, Any]) -> str:
    role_name = _lnx_short_role_name(entity)
    kungfu_name = _lnx_short_kungfu_name(entity.get("kungfu_name"))
    if kungfu_name:
        return f"{kungfu_name} {role_name}"
    return role_name

def _lnx_stat() -> dict[str, Any]:
    return {
        "entity": {},
        "mitigation_raw": 0.0,
        "mitigation_weighted": 0.0,
        "heal_raw": 0.0,
        "heal_weighted": 0.0,
    }

def build_lnx_analysis_data(raw_data: Any, anonymous: bool = False) -> list[dict[str, Any]]:
    if isinstance(raw_data, dict) and "data" in raw_data:
        raw_data = raw_data["data"]
    phases: list[dict[str, Any]] = []
    for phase_order, phase_item in enumerate(_lnx_list(raw_data)):
        phase = _lnx_dict(phase_item)
        phase_index = _lnx_safe_int(phase.get("index"), phase_order + 1)
        waves: list[dict[str, Any]] = []
        phase_defaults: dict[str, float] = {}
        phase_entities: dict[str, dict[str, Any]] = {}

        for wave_order, wave_item in enumerate(_lnx_list(phase.get("waves"))):
            wave = _lnx_dict(wave_item)
            wave_index = _lnx_safe_int(wave.get("index"), wave_order + 1)
            reductions_by_target = _lnx_target_reductions(wave, anonymous)
            player_rows: list[dict[str, Any]] = []
            target_contexts: dict[str, dict[str, Any]] = {}

            for damage_item in _lnx_list(wave.get("damage_by_player")):
                damage_data = _lnx_dict(damage_item)
                target = _lnx_entity(damage_data.get("player"), "未知目标", anonymous)
                target_key = target["key"]
                reductions = reductions_by_target.get(target_key, [])
                effective_damage = max(0.0, _lnx_safe_float(damage_data.get("effective_damage")))
                absorbed_damage = max(0.0, _lnx_safe_float(damage_data.get("absorbed_damage")))
                after_damage = effective_damage + absorbed_damage
                vulnerability_multiplier = _lnx_vulnerability_multiplier(reductions)
                positive_percents = [
                    percent for percent in (_lnx_reduction_percent(reduction) for reduction in reductions)
                    if 0 < percent < 100
                ]
                max_reduction_percent = max(positive_percents, default = 0.0)
                raw_damage, selected_reduction_percent = _lnx_restore_raw_damage(
                    after_damage,
                    vulnerability_multiplier,
                    reductions,
                )
                vulnerable_damage = raw_damage * vulnerability_multiplier
                reduced_damage = max(0.0, vulnerable_damage - after_damage)
                vulnerability_added_damage = max(0.0, vulnerable_damage - raw_damage)
                selected_reductions = [
                    reduction for reduction in reductions if (
                        _lnx_reduction_percent(reduction) == selected_reduction_percent
                        and selected_reduction_percent > 0
                    )
                ]
                vulnerabilities = [reduction for reduction in reductions if _lnx_is_magnetic_vulnerability(reduction)]

                player_row = {
                    "entity": target,
                    "effective_damage": effective_damage,
                    "absorbed_damage": absorbed_damage,
                    "after_damage": after_damage,
                    "max_reduction_percent": max_reduction_percent,
                    "selected_reduction_percent": selected_reduction_percent,
                    "vulnerability_multiplier": vulnerability_multiplier,
                    "raw_damage": raw_damage,
                    "vulnerable_damage": vulnerable_damage,
                    "reduced_damage": reduced_damage,
                    "vulnerability_added_damage": vulnerability_added_damage,
                    "selected_reductions": selected_reductions,
                    "vulnerabilities": vulnerabilities,
                }
                player_rows.append(player_row)
                target_contexts[target_key] = player_row
                phase_entities[target_key] = target
                phase_defaults[target_key] = max(phase_defaults.get(target_key, 0.0), raw_damage)

            waves.append(
                {
                    "index": wave_index,
                    "source": wave,
                    "players": player_rows,
                    "wave_base_damage": max(
                        (player["vulnerable_damage"] for player in player_rows),
                        default = 0.0,
                    ),
                    "target_reductions": reductions_by_target,
                    "target_contexts": target_contexts,
                },
            )

        terminal_wave = max((wave["index"] for wave in waves), default = 0)
        phase_players: defaultdict[str, dict[str, Any]] = defaultdict(_lnx_stat)
        mitigation_buff_stats: dict[tuple[str, str, str, float], dict[str, Any]] = {}
        wave_summaries: list[dict[str, Any]] = []
        phase_mitigation_raw = 0.0
        phase_mitigation_weighted = 0.0
        phase_heal_raw = 0.0
        phase_heal_weighted = 0.0
        phase_absorb_raw = 0.0
        phase_absorb_weighted = 0.0

        for wave in waves:
            wave_index = wave["index"]
            current_terminal = max(terminal_wave, wave_index)
            time_weight = math.exp(-LNX_DECAY_RATE * (current_terminal - wave_index)) if current_terminal else 1.0
            source = wave["source"]
            wave_mitigation_raw = 0.0
            wave_heal_raw = 0.0
            wave_absorb_raw = 0.0

            for item in _lnx_list(source.get("damage_reductions_by_player")):
                item_data = _lnx_dict(item)
                target = _lnx_entity(item_data.get("player"), "未知目标", anonymous)
                target_key = target["key"]
                reductions = [_lnx_dict(reduction) for reduction in _lnx_list(item_data.get("reductions"))]
                base_damage = _lnx_safe_float(wave.get("wave_base_damage"), 0.0)

                for reduction in reductions:
                    percent = _lnx_reduction_percent(reduction)
                    if percent <= 0:
                        continue
                    percent = min(percent, 100.0)
                    contribution = base_damage * percent / 100
                    weighted_contribution = contribution * time_weight
                    applier = _lnx_entity(reduction.get("applier"), "未知来源", anonymous)
                    applier_stat = phase_players[applier["key"]]
                    applier_stat["entity"] = applier
                    applier_stat["mitigation_raw"] += contribution
                    applier_stat["mitigation_weighted"] += weighted_contribution
                    wave_mitigation_raw += contribution

                    buff_id = str(reduction.get("buff_id") or "")
                    buff_name = str(reduction.get("name") or buff_id or "未知减伤")
                    buff_key = (applier["key"], buff_id, buff_name, percent)
                    if buff_key not in mitigation_buff_stats:
                        mitigation_buff_stats[buff_key] = {
                            "applier": applier,
                            "buff_id": buff_id,
                            "buff_name": buff_name,
                            "percent": percent,
                            "raw": 0.0,
                            "weighted": 0.0,
                            "targets": set(),
                            "count": 0,
                        }
                    buff_stat = mitigation_buff_stats[buff_key]
                    buff_stat["raw"] += contribution
                    buff_stat["weighted"] += weighted_contribution
                    buff_stat["targets"].add(target["display_name"])
                    buff_stat["count"] += 1

            for healer_item in _lnx_list(source.get("healers")):
                healer_data = _lnx_dict(healer_item)
                healer = _lnx_entity(healer_data, "未知来源", anonymous)
                contribution = max(0.0, _lnx_safe_float(healer_data.get("health")))
                weighted_contribution = contribution * time_weight
                healer_stat = phase_players[healer["key"]]
                healer_stat["entity"] = healer
                healer_stat["heal_raw"] += contribution
                healer_stat["heal_weighted"] += weighted_contribution
                wave_heal_raw += contribution

            for damage_item in _lnx_list(source.get("damage_by_player")):
                damage_data = _lnx_dict(damage_item)
                wave_absorb_raw += max(0.0, _lnx_safe_float(damage_data.get("absorbed_damage")))

            wave_mitigation_weighted = wave_mitigation_raw * time_weight
            wave_heal_weighted = wave_heal_raw * time_weight
            wave_absorb_weighted = wave_absorb_raw * time_weight
            phase_mitigation_raw += wave_mitigation_raw
            phase_mitigation_weighted += wave_mitigation_weighted
            phase_heal_raw += wave_heal_raw
            phase_heal_weighted += wave_heal_weighted
            phase_absorb_raw += wave_absorb_raw
            phase_absorb_weighted += wave_absorb_weighted

            wave_summaries.append(
                {
                    "index": wave_index,
                    "time_weight": time_weight,
                    "mitigation_raw": wave_mitigation_raw,
                    "mitigation_weighted": wave_mitigation_weighted,
                    "heal_raw": wave_heal_raw,
                    "heal_weighted": wave_heal_weighted,
                    "absorb_raw": wave_absorb_raw,
                    "absorb_weighted": wave_absorb_weighted,
                    "total_weighted": wave_mitigation_weighted + wave_heal_weighted + wave_absorb_weighted,
                },
            )

        player_rows = []
        for stat in phase_players.values():
            weighted_total = stat["mitigation_weighted"] + stat["heal_weighted"]
            raw_total = stat["mitigation_raw"] + stat["heal_raw"]
            if weighted_total <= 0 and raw_total <= 0:
                continue
            player_rows.append({
                **stat,
                "weighted_total": weighted_total,
                "raw_total": raw_total,
            }, )
        player_rows.sort(key = lambda item: item["weighted_total"], reverse = True)

        mitigation_rows = [row for row in player_rows if row["mitigation_weighted"] > 0]
        mitigation_rows.sort(key = lambda item: item["mitigation_weighted"], reverse = True)
        heal_rows = [row for row in player_rows if row["heal_weighted"] > 0]
        heal_rows.sort(key = lambda item: item["heal_weighted"], reverse = True)
        buff_rows = list(mitigation_buff_stats.values())
        buff_rows.sort(key = lambda item: item["weighted"], reverse = True)
        wave_summaries.sort(key = lambda item: item["index"])

        phase_defaults_rows = [
            {
                "entity": phase_entities[key],
                "phase_default_raw_damage": value,
            } for key, value in phase_defaults.items()
        ]
        phase_defaults_rows.sort(key = lambda item: item["phase_default_raw_damage"], reverse = True)

        phases.append(
            {
                "phase_index": phase_index,
                "trigger_line": phase.get("trigger_line", ""),
                "wave_count": phase.get("wave_count", len(waves)),
                "terminal_wave": terminal_wave,
                "phase_player_defaults": phase_defaults_rows,
                "players": player_rows,
                "mitigation_players": mitigation_rows,
                "heal_players": heal_rows,
                "mitigation_buffs": buff_rows,
                "waves": wave_summaries,
                "totals": {
                    "mitigation_raw": phase_mitigation_raw,
                    "mitigation_weighted": phase_mitigation_weighted,
                    "heal_raw": phase_heal_raw,
                    "heal_weighted": phase_heal_weighted,
                    "absorb_raw": phase_absorb_raw,
                    "absorb_weighted": phase_absorb_weighted,
                    "weighted": phase_mitigation_weighted + phase_heal_weighted + phase_absorb_weighted,
                },
            },
        )
    return phases

def _lnx_bar_view(value: float, max_value: float) -> dict[str, str]:
    ratio = 0.0 if max_value <= 0 else min(max(value / max_value, 0.0), 1.0)
    return {"ratio": f"{ratio * 100:.2f}%", "value": _lnx_format_number(value)}

def _lnx_contribution_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result = []
    max_total = max((_lnx_safe_float(row.get("weighted_total"), 0.0) for row in rows), default = 0.0)
    max_mitigation = max((_lnx_safe_float(row.get("mitigation_weighted"), 0.0) for row in rows), default = 0.0)
    max_heal = max((_lnx_safe_float(row.get("heal_weighted"), 0.0) for row in rows), default = 0.0)
    for index, row in enumerate(rows, 1):
        result.append(
            {
                "rank": index,
                "role": _lnx_role_view(row["entity"]),
                "total": _lnx_bar_view(row["weighted_total"], max_total),
                "mitigation": _lnx_bar_view(row["mitigation_weighted"], max_mitigation),
                "heal": _lnx_bar_view(row["heal_weighted"], max_heal),
            },
        )
    return result

def _lnx_single_contribution_rows(rows: list[dict[str, Any]], value_key: str) -> list[dict[str, Any]]:
    result = []
    max_value = max((_lnx_safe_float(row.get(value_key), 0.0) for row in rows), default = 0.0)
    for index, row in enumerate(rows, 1):
        result.append(
            {
                "rank": index,
                "role": _lnx_role_view(row["entity"]),
                "value": _lnx_bar_view(row[value_key], max_value),
            },
        )
    return result

def _lnx_buff_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result = []
    max_weighted = max((_lnx_safe_float(row.get("weighted"), 0.0) for row in rows), default = 0.0)
    for index, row in enumerate(rows, 1):
        target_count = len(row.get("targets", set()))
        result.append(
            {
                "rank": index,
                "role": _lnx_role_view(row["applier"]),
                "buff": str(row["buff_name"]),
                "percent": _lnx_format_percent(row["percent"]),
                "weighted": _lnx_bar_view(row["weighted"], max_weighted),
                "coverage": f"{row['count']}次 / {target_count}人",
            },
        )
    return result

def _lnx_format_ratio(value: float) -> str:
    percent = value * 100
    return f"{percent:.1f}%" if percent < 10 else f"{percent:.0f}%"

def _lnx_pie_card(title: str, items: list[dict[str, Any]]) -> dict[str, Any]:
    valid_items = [item for item in items if _lnx_safe_float(item.get("value"), 0.0) > 0]
    total = sum(_lnx_safe_float(item.get("value"), 0.0) for item in valid_items)
    if total <= 0:
        return {"title": title, "empty": True}

    chart_items = []
    marker_id = f"lnx-rose-arrow-{id(valid_items)}"
    chart_width = 406.0
    chart_height = 265.0
    center_x = 203.0
    center_y = 132.0
    inner_radius = 16.0
    outer_radius = 78.0
    min_radius = 42.0
    gap_angle = 3.0
    slice_angle = 360.0 / len(valid_items)
    max_value = max((_lnx_safe_float(item.get("value"), 0.0) for item in valid_items), default = 0.0)
    for index, item in enumerate(valid_items, 1):
        value = _lnx_safe_float(item.get("value"), 0.0)
        ratio = value / total if total else 0.0
        radius_ratio = math.sqrt(value / max_value) if max_value > 0 else 0.0
        radius = min_radius + (outer_radius - min_radius) * radius_ratio
        start_degree = -90.0 + (index - 1) * slice_angle + gap_angle / 2
        end_degree = -90.0 + index * slice_angle - gap_angle / 2
        start_angle = math.radians(start_degree)
        end_angle = math.radians(end_degree)
        mid_angle = math.radians((start_degree + end_degree) / 2)
        large_arc = 1 if end_degree - start_degree > 180 else 0
        outer_start_x = center_x + math.cos(start_angle) * radius
        outer_start_y = center_y + math.sin(start_angle) * radius
        outer_end_x = center_x + math.cos(end_angle) * radius
        outer_end_y = center_y + math.sin(end_angle) * radius
        inner_start_x = center_x + math.cos(start_angle) * inner_radius
        inner_start_y = center_y + math.sin(start_angle) * inner_radius
        inner_end_x = center_x + math.cos(end_angle) * inner_radius
        inner_end_y = center_y + math.sin(end_angle) * inner_radius
        label_x = center_x + math.cos(mid_angle) * 166
        label_y = center_y + math.sin(mid_angle) * 118
        label_x = min(max(label_x, 72), chart_width - 72)
        label_y = min(max(label_y, 26), chart_height - 26)
        label_to_center_x = center_x - label_x
        label_to_center_y = center_y - label_y
        half_label_width = 62.0
        half_label_height = 13.0
        edge_scale_x = half_label_width / abs(label_to_center_x) if abs(label_to_center_x) > 0.001 else float("inf")
        edge_scale_y = half_label_height / abs(label_to_center_y) if abs(label_to_center_y) > 0.001 else float("inf")
        edge_scale = min(edge_scale_x, edge_scale_y)
        line_start_x = label_x + label_to_center_x * edge_scale
        line_start_y = label_y + label_to_center_y * edge_scale
        line_end_x = center_x + math.cos(mid_angle) * (radius * 0.82)
        line_end_y = center_y + math.sin(mid_angle) * (radius * 0.82)
        line_vector_x = line_end_x - line_start_x
        line_vector_y = line_end_y - line_start_y
        line_length = max(math.hypot(line_vector_x, line_vector_y), 1.0)
        bend = 10.0 if index % 2 else -10.0
        control_x = (line_start_x + line_end_x) / 2 - line_vector_y / line_length * bend
        control_y = (line_start_y + line_end_y) / 2 + line_vector_x / line_length * bend
        guide_path = (
            f"M {line_start_x:.1f} {line_start_y:.1f} "
            f"Q {control_x:.1f} {control_y:.1f} {line_end_x:.1f} {line_end_y:.1f}"
        )
        slice_path = (
            f"M {inner_start_x:.1f} {inner_start_y:.1f} "
            f"L {outer_start_x:.1f} {outer_start_y:.1f} "
            f"A {radius:.1f} {radius:.1f} 0 {large_arc} 1 {outer_end_x:.1f} {outer_end_y:.1f} "
            f"L {inner_end_x:.1f} {inner_end_y:.1f} "
            f"A {inner_radius:.1f} {inner_radius:.1f} 0 {large_arc} 0 {inner_start_x:.1f} {inner_start_y:.1f} Z"
        )
        icon = str(item.get("icon") or "").strip()
        chart_items.append(
            {
                "path": slice_path,
                "guide": guide_path,
                "color": item["color"],
                "icon": icon,
                "label": str(item.get("chart_label") or item["label"]),
                "percent": _lnx_format_ratio(ratio),
                "left": f"{label_x:.1f}px",
                "top": f"{label_y:.1f}px",
            },
        )

    return {
        "title": title,
        "empty": False,
        "marker_id": marker_id,
        "width": f"{chart_width:.0f}",
        "height": f"{chart_height:.0f}",
        "center_x": f"{center_x:.1f}",
        "center_y": f"{center_y:.1f}",
        "items": chart_items,
    }

def _lnx_pie_data(title: str, rows: list[dict[str, Any]], value_key: str) -> dict[str, Any]:
    valid_rows = [row for row in rows if _lnx_safe_float(row.get(value_key), 0.0) > 0]
    total = sum(_lnx_safe_float(row.get(value_key), 0.0) for row in valid_rows)
    items: list[dict[str, Any]] = []
    top_rows = valid_rows[:5]
    for index, row in enumerate(top_rows):
        value = _lnx_safe_float(row.get(value_key), 0.0)
        items.append(
            {
                "label": str(row["entity"].get("display_name") or "未知来源"),
                "chart_label": _lnx_chart_entity_label(row["entity"]),
                "icon": str(row["entity"].get("icon") or ""),
                "value": value,
                "color": LNX_PIE_COLORS[index % len(LNX_PIE_COLORS)],
            },
        )

    other_value = max(0.0, total - sum(item["value"] for item in items))
    if other_value > 0:
        items.append({"label": "其他", "chart_label": "其他", "value": other_value, "color": LNX_PIE_OTHER_COLOR})

    return _lnx_pie_card(title, items)

def _lnx_absorb_pie_data(phase: dict[str, Any]) -> dict[str, Any]:
    weighted_total = max(0.0, _lnx_safe_float(_lnx_dict(phase.get("totals")).get("weighted"), 0.0))
    absorb = max(0.0, _lnx_safe_float(_lnx_dict(phase.get("totals")).get("absorb_weighted"), 0.0))
    other = max(0.0, weighted_total - absorb)
    return _lnx_pie_card(
        "化解占总贡献",
        [
            {
                "label": "化解贡献",
                "value": absorb,
                "color": LNX_PIE_COLORS[0],
            },
            {
                "label": "其他贡献",
                "chart_label": "其他贡献",
                "value": other,
                "color": LNX_PIE_OTHER_COLOR,
            },
        ],
    )

def render_lnx_analysis_html(raw_data: Any, anonymous: bool = False) -> str:
    phases = build_lnx_analysis_data(raw_data, anonymous)
    lnx_mark = ASSETS + "/image/jx3/calculator/lnx_mark.png"
    rendered_phases = []
    for phase in phases:
        rendered_phases.append(
            {
                "phase_index":
                phase["phase_index"],
                "wave_count":
                phase["wave_count"],
                "terminal_wave":
                phase["terminal_wave"],
                "trigger_line":
                phase["trigger_line"],
                "players":
                _lnx_contribution_rows(phase["players"][:10]),
                "mitigation_players":
                _lnx_single_contribution_rows(
                    phase["mitigation_players"][:10],
                    "mitigation_weighted",
                ),
                "heal_players":
                _lnx_single_contribution_rows(
                    phase["heal_players"][:10],
                    "heal_weighted",
                ),
                "buffs":
                _lnx_buff_rows(phase["mitigation_buffs"]),
                "pies": [
                    _lnx_pie_data(
                        "减伤贡献占比 Top 5",
                        phase["mitigation_players"],
                        "mitigation_weighted",
                    ),
                    _lnx_pie_data(
                        "治疗贡献占比 Top 5",
                        phase["heal_players"],
                        "heal_weighted",
                    ),
                    _lnx_absorb_pie_data(phase),
                ],
                "waves": [
                    {
                        "index": row["index"],
                        "weight": f"{row['time_weight']:.2f}",
                        "total": _lnx_format_number(row["total_weighted"]),
                        "absorb": _lnx_format_number(row["absorb_weighted"]),
                    } for row in phase["waves"]
                ],
            },
        )
    return Template(lnx_template_body).render(
        font = ASSETS + "/font/PingFangSC-Semibold.otf",
        lnx_mark = lnx_mark,
        decay_rate = LNX_DECAY_RATE,
        phases = rendered_phases,
        saohua = get_saohua(),
    )

async def render_lnx_analysis(raw_data: Any, anonymous: bool = False):
    html_content = render_lnx_analysis_html(raw_data, anonymous)
    return await generate(html_content, ".lnx-report", segment = True, viewport = {"width": 1800, "height": 1200})

# Lu Nian Xue
async def LNXAnalyze(file_name: str, url: str, anonymous: bool = False, user_id: int = 0):
    async with AsyncClient(verify = False) as client:
        resp = await client.post(
            f"{Config.jx3.api.cqc_url}/lnx_analyze",
            json = {
                "jcl_url": url,
                "jcl_name": file_name,
            },
            timeout = 600,
        )
        data = resp.json()
    if isinstance(data, dict) and data.get("code") not in (None, 200):
        return data.get("msg") or "鲁念雪分析失败，请检查 JCL 是否完整。"
    raw_data = data.get("data", data) if isinstance(data, dict) else data
    return await render_lnx_analysis(raw_data, anonymous)

def _lnn_safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default

def build_lnn_analysis_data(raw_data: Any, anonymous: bool = False) -> list[dict[str, Any]]:
    if isinstance(raw_data, dict) and "data" in raw_data:
        raw_data = raw_data.get("data")
    waves = raw_data if isinstance(raw_data, list) else []
    anonymous_names: dict[str, str] = {}
    result: list[dict[str, Any]] = []

    for wave_order, wave_item in enumerate(waves, 1):
        if not isinstance(wave_item, dict):
            continue

        raw_attackers = wave_item.get("attackers")
        if not isinstance(raw_attackers, list):
            raw_attackers = []
        prepared_attackers: list[dict[str, Any]] = []
        for attacker_item in raw_attackers:
            if not isinstance(attacker_item, dict):
                continue
            damage = max(0, _lnn_safe_int(attacker_item.get("damage")))
            count = max(0, _lnn_safe_int(attacker_item.get("count")))
            original_name = str(attacker_item.get("name") or "未知玩家").strip() or "未知玩家"
            if anonymous and original_name != "未知玩家":
                if original_name not in anonymous_names:
                    anonymous_names[original_name] = f"匿名玩家 {len(anonymous_names) + 1}"
                display_name = anonymous_names[original_name]
            else:
                display_name = original_name

            kungfu_id = _lnn_safe_int(attacker_item.get("kungfu_id"))
            kungfu = Kungfu.with_internel_id(kungfu_id, True)
            raw_skills = attacker_item.get("skills")
            if not isinstance(raw_skills, list):
                raw_skills = []
            skills = []
            for skill_item in raw_skills:
                if not isinstance(skill_item, dict):
                    continue
                skill_damage = max(0, _lnn_safe_int(skill_item.get("damage")))
                skills.append(
                    {
                        "name": str(skill_item.get("name") or "未知技能"),
                        "damage_value": skill_damage,
                        "damage": f"{skill_damage:,}",
                        "count": max(0, _lnn_safe_int(skill_item.get("count"))),
                        "share": f"{skill_damage / damage * 100:.2f}%" if damage else "0.00%",
                    },
                )
            skills.sort(key = lambda item: item["damage_value"], reverse = True)
            prepared_attackers.append(
                {
                    "name": display_name,
                    "kungfu": kungfu.name or "未知心法",
                    "icon": kungfu.icon,
                    "color": kungfu.color,
                    "damage_value": damage,
                    "damage": f"{damage:,}",
                    "count": count,
                    "skills": skills,
                },
            )

        prepared_attackers.sort(key = lambda item: item["damage_value"], reverse = True)
        total_damage = max(0, _lnn_safe_int(wave_item.get("total_damage")))
        if total_damage == 0:
            total_damage = sum(attacker["damage_value"] for attacker in prepared_attackers)
        hit_count = max(0, _lnn_safe_int(wave_item.get("hit_count")))
        if hit_count == 0:
            hit_count = sum(attacker["count"] for attacker in prepared_attackers)

        for rank, attacker in enumerate(prepared_attackers, 1):
            share_value = attacker["damage_value"] / total_damage * 100 if total_damage else 0.0
            attacker["rank"] = rank
            attacker["share_value"] = f"{min(100.0, max(0.0, share_value)):.2f}"
            attacker["share"] = f"{share_value:.2f}%"

        result.append(
            {
                "wave": max(1, _lnn_safe_int(wave_item.get("wave"), wave_order)),
                "bird": str(wave_item.get("bird") or "未识别衡鹊"),
                "expected_cast": str(wave_item.get("expected_cast") or "未知读条"),
                "total_damage": f"{total_damage:,}",
                "hit_count": hit_count,
                "attacker_count": len(prepared_attackers),
                "attackers": prepared_attackers,
            },
        )

    result.sort(key = lambda item: item["wave"])
    return result

def render_lnn_analysis_html(raw_data: Any, anonymous: bool = False) -> str:
    waves = build_lnn_analysis_data(raw_data, anonymous)
    return Template(read(TEMPLATES + "/jx3/lnn_analysis.html")).render(
        font = ASSETS + "/font/PingFangSC-Semibold.otf",
        lnn_mark = ASSETS + "/image/jx3/calculator/lnx_mark.png",
        wave_count = len(waves),
        waves = waves,
        saohua = get_saohua(),
    )

async def render_lnn_analysis(raw_data: Any, anonymous: bool = False):
    html_content = render_lnn_analysis_html(raw_data, anonymous)
    return await generate(
        html_content,
        ".lnn-report",
        segment = True,
        viewport = {
            "width": 1700,
            "height": 1200,
        },
    )

# Lu Nian Xue bird early-kill rounds
async def LNNAnalyze(file_name: str, url: str, anonymous: bool = False, user_id: int = 0):
    async with AsyncClient(verify = False) as client:
        resp = await client.post(
            f"{Config.jx3.api.cqc_url}/lnn_analyze",
            json = {
                "jcl_url": url,
                "jcl_name": file_name,
            },
            timeout = 600,
        )
        data = resp.json()
    if isinstance(data, dict) and data.get("code") not in (None, 200):
        return data.get("msg") or "鲁念雪衡鹊提前击杀分析失败，请检查 JCL 是否完整。"
    raw_data = data.get("data", data) if isinstance(data, dict) else data
    return await render_lnn_analysis(raw_data, anonymous)

def _qjd_safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default

def _qjd_delay(value: Any) -> str:
    milliseconds = max(0, _qjd_safe_int(value))
    return f"{milliseconds / 1000:.3f}s"

def build_qjd_analysis_data(raw_data: Any, anonymous: bool = False) -> dict[str, Any]:
    if isinstance(raw_data, dict) and "data" in raw_data:
        raw_data = raw_data.get("data")
    data = raw_data if isinstance(raw_data, dict) else {}
    raw_summary = data.get("summary")
    raw_summary = raw_summary if isinstance(raw_summary, dict) else {}
    raw_waves = data.get("waves")
    raw_waves = raw_waves if isinstance(raw_waves, list) else []
    anonymous_names: dict[str, str] = {}
    waves: list[dict[str, Any]] = []

    computed = {
        "machine_count": 0,
        "cast_count": 0,
        "interrupted": 0,
        "death_terminated": 0,
        "missed_interrupt": 0,
    }
    for wave_order, wave_item in enumerate(raw_waves, 1):
        if not isinstance(wave_item, dict):
            continue
        raw_machines = wave_item.get("machines")
        raw_machines = raw_machines if isinstance(raw_machines, list) else []
        machines: list[dict[str, Any]] = []
        wave_counts = {"cast_count": 0, "interrupted": 0, "death_terminated": 0, "missed_interrupt": 0}

        for machine_item in raw_machines:
            if not isinstance(machine_item, dict):
                continue
            raw_casts = machine_item.get("casts")
            raw_casts = raw_casts if isinstance(raw_casts, list) else []
            casts: list[dict[str, Any]] = []
            machine_counts = {"interrupted": 0, "death_terminated": 0, "missed_interrupt": 0}
            for cast_order, cast_item in enumerate(raw_casts, 1):
                if not isinstance(cast_item, dict):
                    continue
                status = str(cast_item.get("status") or "unknown")
                if status not in {"interrupted", "death_terminated", "missed_interrupt"}:
                    status = "unknown"
                status_label = str(
                    cast_item.get("status_label") or {
                        "interrupted": "已打断",
                        "death_terminated": "死亡终止",
                        "missed_interrupt": "漏打断",
                    }.get(
                        status,
                        "未识别",
                    ),
                )
                interrupter_item = cast_item.get("interrupter")
                interrupter = interrupter_item if isinstance(interrupter_item, dict) else {}
                original_name = str(interrupter.get("name") or "").strip()
                if anonymous and original_name:
                    if original_name not in anonymous_names:
                        anonymous_names[original_name] = f"匿名玩家 {len(anonymous_names) + 1}"
                    player_name = anonymous_names[original_name]
                else:
                    player_name = original_name
                kungfu_id = _qjd_safe_int(interrupter.get("kungfu_id"))
                kungfu = Kungfu.with_internel_id(kungfu_id, True)

                if status == "interrupted":
                    actor_name = player_name or "未知玩家"
                    detail = str(interrupter.get("skill_name") or "未知技能")
                    delay = _qjd_delay(interrupter.get("delay_ms"))
                    icon = kungfu.icon
                elif status == "death_terminated":
                    actor_name = "机卒死亡"
                    detail = str(cast_item.get("note") or "读条期间死亡，不计为漏打断")
                    delay = _qjd_delay(cast_item.get("death_delay_ms"))
                    icon = ""
                else:
                    actor_name = "无人打断" if status == "missed_interrupt" else "未识别"
                    detail = str(cast_item.get("note") or "未识别到打断结果")
                    delay = "—"
                    icon = ""

                if status in machine_counts:
                    machine_counts[status] += 1
                    wave_counts[status] += 1
                    computed[status] += 1
                wave_counts["cast_count"] += 1
                computed["cast_count"] += 1
                casts.append(
                    {
                        "round": max(1, _qjd_safe_int(cast_item.get("round"), cast_order)),
                        "status": status,
                        "status_label": status_label,
                        "actor_name": actor_name,
                        "icon": icon,
                        "kungfu": kungfu.name or "",
                        "detail": detail,
                        "delay": delay,
                    },
                )

            computed["machine_count"] += 1
            machines.append(
                {
                    "npc_id": _qjd_safe_int(machine_item.get("npc_id")),
                    "position": str(machine_item.get("position") or "未识别位置"),
                    "vine": str(machine_item.get("vine") or "未识别"),
                    "side": str(machine_item.get("side") or "未识别"),
                    "cast_count": len(casts),
                    "counts": machine_counts,
                    "has_missed": machine_counts["missed_interrupt"] > 0,
                    "casts": casts,
                },
            )

        waves.append(
            {
                "wave": max(1, _qjd_safe_int(wave_item.get("wave"), wave_order)),
                "machine_count": len(machines),
                "counts": wave_counts,
                "has_missed": wave_counts["missed_interrupt"] > 0,
                "machines": machines,
            },
        )

    waves.sort(key = lambda item: item["wave"])
    summary = {
        "wave_count": _qjd_safe_int(raw_summary.get("wave_count"), len(waves)),
        "machine_count": _qjd_safe_int(raw_summary.get("machine_count"), computed["machine_count"]),
        "cast_count": _qjd_safe_int(raw_summary.get("cast_count"), computed["cast_count"]),
        "interrupted": _qjd_safe_int(raw_summary.get("interrupted"), computed["interrupted"]),
        "death_terminated": _qjd_safe_int(raw_summary.get("death_terminated"), computed["death_terminated"]),
        "missed_interrupt": _qjd_safe_int(raw_summary.get("missed_interrupt"), computed["missed_interrupt"]),
        "unmatched": _qjd_safe_int(raw_summary.get("unmatched_44112_sources")),
    }
    summary["success_rate"] = ( # type: ignore
        f"{summary['interrupted'] / (summary['interrupted'] + summary['missed_interrupt']) * 100:.1f}%"
        if summary["interrupted"] + summary["missed_interrupt"] else "—"
    )
    return {"summary": summary, "waves": waves}

def render_qjd_analysis_html(raw_data: Any, anonymous: bool = False) -> str:
    report = build_qjd_analysis_data(raw_data, anonymous)
    return Template(read(TEMPLATES + "/jx3/qjd_analysis.html")).render(
        font = ASSETS + "/font/PingFangSC-Semibold.otf",
        summary = report["summary"],
        waves = report["waves"],
        saohua = get_saohua(),
    )

async def render_qjd_analysis(raw_data: Any, anonymous: bool = False):
    html_content = render_qjd_analysis_html(raw_data, anonymous)
    return await generate(
        html_content,
        ".qjd-report",
        segment = True,
        viewport = {
            "width": 1700,
            "height": 1200,
        },
    )

# Qian Ji Yuan Shu machine interrupt analysis
async def QJDAnalyze(file_name: str, url: str, anonymous: bool = False, user_id: int = 0):
    async with AsyncClient(verify = False) as client:
        resp = await client.post(
            f"{Config.jx3.api.cqc_url}/qjd_analyze",
            json = {
                "jcl_url": url,
                "jcl_name": file_name,
            },
            timeout = 600,
        )
        data = resp.json()
    if isinstance(data, dict) and data.get("code") not in (None, 200):
        return data.get("msg") or "千机源枢机卒打断分析失败，请检查 JCL 是否完整。"
    raw_data = data.get("data", data) if isinstance(data, dict) else data
    return await render_qjd_analysis(raw_data, anonymous)

def _scy_safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default

def _scy_time(value: Any, timestamp: Any = None) -> str:
    raw = str(value or "").strip()
    if raw:
        if "T" in raw:
            raw = raw.split("T", 1)[1]
        return raw[:8] or "—"
    raw_timestamp = _scy_safe_int(timestamp)
    return Time(raw_timestamp).format("%H:%M:%S") if raw_timestamp else "—"

def _scy_milliseconds(item: dict[str, Any], name: str) -> int | None:
    milliseconds = item.get(f"{name}_ms")
    if milliseconds is not None:
        return _scy_safe_int(milliseconds)
    timestamp = item.get(f"{name}_timestamp")
    if timestamp is None:
        return None
    timestamp_value = _scy_safe_int(timestamp)
    return timestamp_value if timestamp_value >= 10**12 else timestamp_value * 1000

def _scy_record_key(item: dict[str, Any]) -> tuple[int, int, int]:
    return (
        _scy_safe_int(item.get("player_id")),
        _scy_milliseconds(item, "cast_start") or -1,
        _scy_milliseconds(item, "hit") or -1,
    )

def build_scy_analysis_data(raw_data: Any, anonymous: bool = False) -> dict[str, Any]:
    if isinstance(raw_data, dict) and "data" in raw_data:
        raw_data = raw_data.get("data")
    data = raw_data if isinstance(raw_data, dict) else {}
    raw_swords = data.get("swords")
    raw_swords = raw_swords if isinstance(raw_swords, list) else []
    raw_unmatched = data.get("unmatched_casts")
    raw_unmatched = raw_unmatched if isinstance(raw_unmatched, list) else []

    anonymous_names: dict[str, str] = {}

    def player_name(item: dict[str, Any]) -> str:
        original = str(item.get("player_name") or "未知玩家").strip() or "未知玩家"
        if not anonymous or original == "未知玩家":
            return original
        player_key = str(item.get("player_id") or original)
        if player_key not in anonymous_names:
            anonymous_names[player_key] = f"匿名玩家 {len(anonymous_names) + 1}"
        return anonymous_names[player_key]

    unmatched_by_sword: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for unmatched_item in raw_unmatched:
        if isinstance(unmatched_item, dict):
            unmatched_by_sword[_scy_safe_int(unmatched_item.get("inferred_sword_order"))].append(unmatched_item)

    swords: list[dict[str, Any]] = []
    for sword_index, sword_item in enumerate(raw_swords, 1):
        if not isinstance(sword_item, dict):
            continue
        order = max(1, _scy_safe_int(sword_item.get("order"), sword_index))
        raw_activations = sword_item.get("activations")
        activations = (
            [item for item in raw_activations if isinstance(item, dict)] if isinstance(raw_activations, list) else []
        )
        raw_attempts = sword_item.get("cast_attempts")
        attempts = (
            [dict(item) for item in raw_attempts if isinstance(item, dict)] if isinstance(raw_attempts, list) else []
        )
        if not attempts:
            attempts = [dict(item) for item in activations]

        seen_keys = {_scy_record_key(item) for item in attempts}
        for activation in activations:
            key = _scy_record_key(activation)
            if key not in seen_keys:
                attempts.append(dict(activation))
                seen_keys.add(key)
        for unmatched_item in unmatched_by_sword.get(order, []):
            key = _scy_record_key(unmatched_item)
            if key not in seen_keys:
                inferred_item = dict(unmatched_item)
                inferred_item.setdefault("match_status", "unmatched_cast")
                inferred_item.setdefault("sword_assignment", "spawn_interval_inference")
                attempts.append(inferred_item)
                seen_keys.add(key)

        attempts.sort(
            key = lambda item: (
                _scy_milliseconds(item, "cast_start") or 2**63 - 1,
                _scy_milliseconds(item, "hit") or 2**63 - 1,
            ),
        )
        rows: list[dict[str, Any]] = []
        counts = {"matched": 0, "unmatched_cast": 0, "missing_cast": 0}
        successful_players: set[str] = set()
        for item in attempts:
            status = str(item.get("match_status") or "unknown")
            if status not in {"matched", "unmatched_cast", "missing_cast"}:
                status = "unknown"
            if status in counts:
                counts[status] += 1
            if status == "matched":
                player_id = _scy_safe_int(item.get("player_id"))
                player_key = (f"id:{player_id}" if player_id else f"name:{str(item.get('player_name') or '').strip()}")
                successful_players.add(player_key)
            assignment = str(item.get("sword_assignment") or "")
            kungfu = Kungfu.with_internel_id(
                _scy_safe_int(item.get("kungfu_id")),
                True,
            )
            rows.append(
                {
                    "status": status,
                    "status_label": {
                        "matched": "拔剑成功",
                        "unmatched_cast": "未拔出",
                        "missing_cast": "缺少读条",
                    }.get(
                        status,
                        "未识别",
                    ),
                    "player_name": player_name(item),
                    "icon": kungfu.icon,
                    "kungfu": kungfu.name or "未知心法",
                    "cast_time": _scy_time(
                        item.get("cast_start_time"),
                        item.get("cast_start_timestamp"),
                    ),
                    "hit_time": _scy_time(
                        item.get("hit_time"),
                        item.get("hit_timestamp"),
                    ),
                    "assignment": {
                        "hit_target": "命中目标",
                        "spawn_interval_inference": "按剑次推断",
                    }.get(
                        assignment,
                        "—",
                    ),
                },
            )

        swords.append(
            {
                "order": order,
                "spawn_time": _scy_time(
                    sword_item.get("spawn_time"),
                    sword_item.get("spawn_timestamp"),
                ),
                "counts": counts,
                "cast_count": counts["matched"] + counts["unmatched_cast"],
                "successful_player_count": len(successful_players),
                "is_successful": len(successful_players) >= 3,
                "rows": rows,
            },
        )

    swords.sort(key = lambda item: item["order"])
    return {"swords": swords}

def render_scy_analysis_html(raw_data: Any, anonymous: bool = False) -> str:
    report = build_scy_analysis_data(raw_data, anonymous)
    return Template(read(TEMPLATES + "/jx3/scy_analysis.html")).render(
        font = ASSETS + "/font/PingFangSC-Semibold.otf",
        swords = report["swords"],
        saohua = get_saohua(),
    )

async def render_scy_analysis(raw_data: Any, anonymous: bool = False):
    html_content = render_scy_analysis_html(raw_data, anonymous)
    return await generate(
        html_content,
        ".scy-report",
        segment = True,
        viewport = {
            "width": 1000,
            "height": 1200,
        },
    )

# Shi Chao Yi sword activation analysis
async def SCYAnalyze(file_name: str, url: str, anonymous: bool = False, user_id: int = 0):
    async with AsyncClient(verify = False) as client:
        resp = await client.post(
            f"{Config.jx3.api.cqc_url}/scy_analyze",
            json = {
                "jcl_url": url,
                "jcl_name": file_name,
            },
            timeout = 600,
        )
        data = resp.json()
    if isinstance(data, dict) and data.get("code") not in (None, 200):
        return data.get("msg") or "史朝义拔剑分析失败，请检查 JCL 是否完整。"
    raw_data = data.get("data", data) if isinstance(data, dict) else data
    return await render_scy_analysis(raw_data, anonymous)

def _scf_safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _scf_time(timestamp: Any) -> str:
    from datetime import datetime, timedelta, timezone

    value = _scf_safe_int(timestamp)
    if value <= 0:
        return "—"
    if value >= 10**12:
        value //= 1000
    try:
        return datetime.fromtimestamp(value, timezone(timedelta(hours = 8))).strftime("%H:%M:%S")
    except (ValueError, OverflowError, OSError):
        return "—"


def _scf_battle_time(milliseconds: Any) -> str:
    if milliseconds is None:
        return "—"
    value = _scf_safe_int(milliseconds, -1)
    if value < 0:
        return "—"
    minutes, seconds = divmod(value // 1000, 60)
    return f"{minutes:02d}:{seconds:02d}"


def build_scf_analysis_data(raw_data: Any, anonymous: bool = False) -> dict[str, Any]:
    if isinstance(raw_data, dict) and "data" in raw_data:
        raw_data = raw_data.get("data")
    raw_rounds = raw_data.get("rounds") if isinstance(raw_data, dict) else None
    raw_rounds = raw_rounds if isinstance(raw_rounds, list) else []
    anonymous_names: dict[str, str] = {}
    rounds = []
    for index, raw_round in enumerate(raw_rounds, 1):
        if not isinstance(raw_round, dict) or "players" not in raw_round:
            continue
        raw_players = raw_round.get("players")
        raw_players = raw_players if isinstance(raw_players, list) else []
        rows = []
        for player in raw_players:
            if not isinstance(player, dict) or not player:
                continue
            name = str(player.get("player_name") or "未知玩家")
            if anonymous:
                player_id = _scf_safe_int(player.get("player_id"))
                key = f"id:{player_id}" if player_id else f"name:{name}"
                if key not in anonymous_names:
                    anonymous_names[key] = f"匿名玩家 {len(anonymous_names) + 1}"
                name = anonymous_names[key]
            timestamps = player.get("wing_pickup_timestamps")
            timestamps = timestamps if isinstance(timestamps, list) else []
            elapsed = player.get("wing_pickup_elapsed_ms")
            elapsed = elapsed if isinstance(elapsed, list) else []
            times = [
                {"wall_time": _scf_time(timestamp),
                 "battle_time": _scf_battle_time(elapsed[index] if index < len(elapsed) else None)}
                for index, timestamp in enumerate(timestamps) if _scf_time(timestamp) != "—"
            ]
            count = max(len(times), _scf_safe_int(player.get("wing_pickup_count")))
            kungfu = Kungfu.with_internel_id(_scf_safe_int(player.get("kungfu_id")), True)
            rows.append({
                "player_name": name,
                "icon": kungfu.icon,
                "kungfu": kungfu.name or "未知心法",
                "wing_times": times,
                "wing_pickup_count": count,
                "fragment_stacks": max(0, _scf_safe_int(player.get("fragment_stacks"))),
            })
        rounds.append({
            "order": max(1, _scf_safe_int(raw_round.get("order"), index)),
            "start_time": _scf_time(raw_round.get("start_timestamp")),
            "start_battle_time": _scf_battle_time(raw_round.get("start_elapsed_ms")),
            "rows": rows,
            "wing_pickup_count": sum(row["wing_pickup_count"] for row in rows),
            "fragment_stacks": sum(row["fragment_stacks"] for row in rows),
        })
    rounds.sort(key = lambda item: item["order"])
    return {
        "rounds": rounds,
        "wing_pickup_count": sum(item["wing_pickup_count"] for item in rounds),
        "fragment_stacks": sum(item["fragment_stacks"] for item in rounds),
    }


def render_scf_analysis_html(raw_data: Any, anonymous: bool = False) -> str | None:
    report = build_scf_analysis_data(raw_data, anonymous)
    if not report["rounds"]:
        return None
    return Template(read(TEMPLATES + "/jx3/scf_analysis.html"), autoescape = True).render(
        font = ASSETS + "/font/PingFangSC-Semibold.otf",
        report = report,
        saohua = get_saohua(),
    )


async def render_scf_analysis(raw_data: Any, anonymous: bool = False):
    html_content = render_scf_analysis_html(raw_data, anonymous)
    if html_content is None:
        return "未识别到史朝义 P3 翅膀或碎片数据，请检查 JCL 是否包含 P3 阶段。"
    return await generate(
        html_content,
        ".scf-report",
        segment = True,
        viewport = {"width": 1000, "height": 1200},
    )


async def SCFAnalyze(file_name: str, url: str, anonymous: bool = False, user_id: int = 0):
    async with AsyncClient(verify = False) as client:
        resp = await client.post(
            f"{Config.jx3.api.cqc_url}/scf_analyze",
            json = {"jcl_url": url, "jcl_name": file_name},
            timeout = 600,
        )
        resp.raise_for_status()
        data = resp.json()
    if isinstance(data, dict) and data.get("code") not in (None, 200):
        return data.get("msg") or "史朝义翅膀与碎片分析失败，请检查 JCL 是否完整。"
    return await render_scf_analysis(data, anonymous)


# Qian Ji yuan shu Health (已弃用)
# Qian Ji yuan shu Vine
async def QJHAnalyze(file_name: str, url: str, anonymous: bool = False, user_id: int = 0):
    async with AsyncClient(verify = False) as client:
        resp = await client.post(
            f"{Config.jx3.api.cqc_url}/qjh_analyze",
            json = {
                "jcl_url": url,
                "jcl_name": file_name,
            },
            timeout = 600,
        )
        data = resp.json()
    if isinstance(data, dict) and "code" in data and data["code"] != 200:
        return (data["msg"] if "msg" in data and data["msg"] else "QJH 分析失败，请检查 JCL 是否完整。")
    raw_data = data["data"] if isinstance(data, dict) else data
    rounds = raw_data if isinstance(raw_data, list) else []
    anonymous_names: dict[str, str] = {}
    rendered_rounds = []

    for round_index, round_data in enumerate(rounds, 1):
        if not isinstance(round_data, dict):
            continue
        vines = round_data["vines"]
        if not isinstance(vines, list):
            vines = []
        rendered_vines = []
        for vine_index, vine in enumerate(vines, 1):
            if not isinstance(vine, dict):
                continue
            finisher = vine["finished_by"]
            finisher = finisher if isinstance(finisher, dict) else {}
            original_name = str(finisher["name"] or "未识别")
            if anonymous and original_name != "未识别":
                if original_name not in anonymous_names:
                    anonymous_names[original_name] = f"匿名玩家 {len(anonymous_names) + 1}"
                player_name = anonymous_names[original_name]
            else:
                player_name = original_name
            marker = str(vine["label"] or f"第 {vine_index} 条")
            skill = str(finisher["skill"] or "未知技能")
            finish_healing = int(finisher["healing"] or 0)
            effective_healing = int(finisher["effective_healing"] or 0)
            overhealing = int(finisher["overhealing"] or 0)
            total_effective_healing = int(vine["total_effective_healing"] or 0)
            window_ms = (int(vine["window_ms"] or 3_000) if "window_ms" in vine else 3_000)
            window_seconds = f"{window_ms / 1000:g}s"
            rendered_healers = []
            healers = vine["healers"]
            if not isinstance(healers, list):
                healers = []
            for healer in healers:
                if not isinstance(healer, dict):
                    continue
                healer_name = str(healer["name"] or "未识别")
                healer_kungfu = Kungfu.with_internel_id(
                    int(healer["kungfu_id"] or 0),
                    True,
                )
                healer_healing = int(healer["healing"] or 0)
                healer_effective = int(healer["effective_healing"] or 0)
                is_final = bool(healer["final"])
                if anonymous and healer_name != "未识别":
                    if healer_name not in anonymous_names:
                        anonymous_names[healer_name] = f"匿名玩家 {len(anonymous_names) + 1}"
                    healer_name = anonymous_names[healer_name]
                skills = healer["skills"]
                if not isinstance(skills, dict):
                    skills = {}
                rendered_healers.append(
                    {
                        "kind": "healer",
                        "final": is_final,
                        "icon": healer_kungfu.icon,
                        "name": healer_name,
                        "count": sum(len(values) for values in skills.values() if isinstance(values, list)),
                        "healing": f"{healer_healing:,}",
                        "effective": f"{healer_effective:,}",
                    },
                )
                for skill_name, skill_values in skills.items():
                    values = skill_values if isinstance(skill_values, list) else []
                    skill_total = sum(int(value) for value in values)
                    skill_percent = (f"{skill_total / healer_healing * 100:.2f}%" if healer_healing > 0 else "0.00%")
                    rendered_healers.append(
                        {
                            "kind": "skill",
                            "name": str(skill_name or "未知技能"),
                            "count": len(values),
                            "healing": f"{skill_total:,}",
                            "percent": skill_percent,
                        },
                    )
            rendered_vines.append(
                {
                    "marker": marker,
                    "window": window_seconds,
                    "total_effective": f"{total_effective_healing:,}",
                    "player_name": player_name,
                    "skill": skill,
                    "finish_healing": f"{finish_healing:,}",
                    "effective_healing": f"{effective_healing:,}",
                    "overhealing": f"{overhealing:,}",
                    "healers": rendered_healers,
                },
            )
        rendered_rounds.append({
            "number": round_data["round"],
            "vines": rendered_vines,
        }, )

    html_content = Template(qjh_template_body).render(
        font = ASSETS + "/font/PingFangSC-Semibold.otf",
        rounds = rendered_rounds,
        saohua = get_saohua(),
    )
    return await generate(
        html_content,
        ".qjh-report",
        segment = True,
        viewport = {
            "width": 1700,
            "height": 1200,
        },
    )

# A Shi Na (Cheng Qing)
async def ASNAnalyze(file_name: str, url: str, anonymous: bool = False, user_id: int = 0):
    async with AsyncClient(verify = False) as client:
        resp = await client.post(
            f"{Config.jx3.api.cqc_url}/asn_analyze",
            json = {
                "jcl_url": url,
                "jcl_name": file_name,
            },
            timeout = 600,
        )
        data = resp.json()
    tables = []
    final_tables = []
    for each_record in data["data"]["hps"]:
        if each_record == {}:
            final_tables.append(
                Template(yxc_table).render(
                    tables = "\n".join(tables),
                ),
            )
            tables = []
            continue
        player_name = each_record["name"]
        if anonymous:
            player_name = "匿名玩家"
        tables.append(
            Template(hps_detail_template_body_main).render(
                icon = Kungfu.with_internel_id(int(each_record["kungfu_id"]), True).icon,
                name = player_name,
                value = each_record["value"],
            ),
        )
        skills = dict(sorted(each_record["skills"].items(), key = lambda item: sum(item[1]), reverse = True))
        for skill_name, skill_values in skills.items():
            tables.append(
                Template(hps_detail_template_body_sub).render(
                    name = skill_name,
                    count = len(skill_values),
                    value = sum(skill_values),
                    percent = str(round(sum(skill_values) / each_record["value"] * 100, 2)) + "%",
                ),
            )
    html = Template(
        read(TEMPLATES + "/jx3/health_detail.html"),
    ).render(
        font = ASSETS + "/font/PingFangSC-Semibold.otf",
        tables = "\n".join(final_tables),
        saohua = get_saohua(),
        function_name = "阿史那承庆 · 死侍期间治疗吸收盾 HPS 统计",
    )
    hps_image = await generate(html, ".container", segment = True)
    round_tables = []
    for each_record in data["data"]["hit"]:
        round_rows = []
        for player_name, values in dict(sorted(
                each_record.items(),
                key = lambda item: sum(item[1].values()),
                reverse = True,
        ), ).items():
            if anonymous:
                player_name = "匿名玩家"
            round_rows.append(
                Template(asn_qte_template_body_main).render(
                    name = player_name,
                    good = values["good"],
                    bad = values["bad"],
                ),
            )
        round_table = Template(asn_qte_table).render(
            tables = "\n".join(round_rows),
        )
        round_tables.append(round_table)
    html = Template(
        read(TEMPLATES + "/jx3/health_detail.html"),
    ).render(
        font = ASSETS + "/font/PingFangSC-Semibold.otf",
        tables = "\n".join(round_tables),
        saohua = get_saohua(),
        function_name = "阿史那承庆 · QTE 统计",
    )

    qte_image = await generate(html, ".container", segment = True)
    return hps_image + qte_image

# Tang Huai Ren
async def THRAnalyze(file_name: str, url: str, anonymous: bool = False, user_id: int = 0):
    async with AsyncClient(verify = False) as client:
        resp = await client.post(
            f"{Config.jx3.api.cqc_url}/thr_analyze",
            json = {
                "jcl_url": url,
                "jcl_name": file_name,
            },
            timeout = 600,
        )
        data = resp.json()

    if data["code"] == 400:
        return "未识别到首领通关，请更换 JCL！"

    final_dps = []
    final_hps = []

    team_total_damage = sum(r["total_damage"] for r in data["data"][0].values())
    team_total_damage_per_second = "{:,}".format(int(team_total_damage / data["battle_time"]))

    for player_name, player_data in data["data"][0].items():
        if anonymous:
            player_name = "匿名玩家"
        kungfu: Kungfu = Kungfu.with_internel_id(int(player_data["kungfu_id"]))
        single_record = Template(bla_template_body).render(
            icon = kungfu.icon,
            name = player_name + " - " + str(round(player_data["total_damage"] / team_total_damage * 100, 2)) + "%",
            rdps = "{:,}".format(int(player_data["total_damage"])),
            display = str(
                round(player_data["total_damage"] / list(data["data"][0].values())[0]["total_damage"], 4) * 100,
            ),
            color = kungfu.color,
            percent = "{:,}".format(int(player_data["damage_per_second"])),
        )
        final_dps.append(
            single_record,
        )

    for player_name, player_data in data["data"][1].items():
        if anonymous:
            player_name = "匿名玩家"
        kungfu: Kungfu = Kungfu.with_internel_id(int(player_data["kungfu_id"]))
        final_hps.append(
            Template(bla_template_body.replace("dps-num", "hps-num")).render(
                icon = kungfu.icon,
                name = player_name,
                rdps = "{:,}".format(int(player_data["total_health"])),
                display = str(
                    round(player_data["total_health"] / list(data["data"][1].values())[0]["total_health"] * 100, 2),
                ),
                color = kungfu.color,
                percent = "{:,}".format(int(player_data["health_per_second"])),
            ),
        )
    if not anonymous:
        try:
            save_data(data["data"][0], True, "THR")
            save_data(data["data"][1], False, "THR")
        except Exception:
            pass

    html = str(
        SimpleHTML(
            "jx3",
            "cqc_dps",
            title = "Inkar Suki 唐怀仁 P1 战斗统计",
            battle_time = str(data["battle_time"]) + f"s | 总 DPS：{team_total_damage_per_second}",
            dps_stastic = "\n".join(final_dps),
            hps_stastic = "\n".join(final_hps),
            saohua = get_saohua(),
            font = ASSETS + "/font/PingFangSC-Semibold.otf",
        ),
    )
    dps_image = await generate(html, ".container", segment = True)
    return dps_image

# Tang Huai ren Final
async def THFAnalyze(file_name: str, url: str, anonymous: bool = False, user_id: int = 0):
    async with AsyncClient(verify = False) as client:
        resp = await client.post(
            f"{Config.jx3.api.cqc_url}/thf_analyze",
            json = {
                "jcl_url": url,
                "jcl_name": file_name,
            },
            timeout = 600,
        )
        data = resp.json()

    if data["code"] == 400:
        return "未识别到首领通关，请更换 JCL！"

    final_dps = []
    final_hps = []

    team_total_damage = sum(r["total_damage"] for r in data["data"][0].values())
    team_total_damage_per_second = "{:,}".format(int(team_total_damage / data["battle_time"]))

    for player_name, player_data in data["data"][0].items():
        if anonymous:
            player_name = "匿名玩家"
        kungfu: Kungfu = Kungfu.with_internel_id(int(player_data["kungfu_id"]))
        single_record = Template(bla_template_body).render(
            icon = kungfu.icon,
            name = player_name + " - " + str(round(player_data["total_damage"] / team_total_damage * 100, 2)) + "%",
            rdps = "{:,}".format(int(player_data["total_damage"])),
            display = str(
                round(player_data["total_damage"] / list(data["data"][0].values())[0]["total_damage"], 4) * 100,
            ),
            color = kungfu.color,
            percent = "{:,}".format(int(player_data["damage_per_second"])),
        )
        final_dps.append(
            single_record,
        )

    for player_name, player_data in data["data"][1].items():
        if anonymous:
            player_name = "匿名玩家"
        kungfu: Kungfu = Kungfu.with_internel_id(int(player_data["kungfu_id"]))
        final_hps.append(
            Template(bla_template_body.replace("dps-num", "hps-num")).render(
                icon = kungfu.icon,
                name = player_name,
                rdps = "{:,}".format(int(player_data["total_health"])),
                display = str(
                    round(player_data["total_health"] / list(data["data"][1].values())[0]["total_health"] * 100, 2),
                ),
                color = kungfu.color,
                percent = "{:,}".format(int(player_data["health_per_second"])),
            ),
        )

    html = str(
        SimpleHTML(
            "jx3",
            "cqc_dps",
            title = "Inkar Suki 唐怀仁 P3 战斗统计",
            battle_time = str(data["battle_time"]) + f"s | 总 DPS：{team_total_damage_per_second}",
            dps_stastic = "\n".join(final_dps),
            hps_stastic = "\n".join(final_hps),
            saohua = get_saohua(),
            font = ASSETS + "/font/PingFangSC-Semibold.otf",
        ),
    )
    dps_image = await generate(html, ".container", segment = True)
    return dps_image

async def AWEAnalyze(file_name: str, url: str, anonymous: bool = False, user_id: int = 0):
    try:
        async with AsyncClient(verify = False) as client:
            response = await client.post(
                f"{Config.jx3.api.cqc_url}/awe_analyze",
                json = {"jcl_url": url, "jcl_name": file_name},
                timeout = 600,
            )
            response.raise_for_status()
            data = response.json()
    except HTTPError:
        return "安婉儿 P1.5 分析服务暂不可用，请稍后再试。"

    if data.get("code") != 200:
        return data.get("message") or "安婉儿 P1.5 分析失败，请检查 JCL 是否完整。"

    players = data["data"][0]
    if not players:
        return "未识别到安婉儿 P1.5 的化解伤害记录。"

    team_damage = sum(player["total_damage"] for player in players.values())
    top_damage = max(player["total_damage"] for player in players.values())
    duration = data["battle_time"]
    row = Template(bla_template_body, autoescape = True)
    damage_rows = []
    for player_name, player in players.items():
        damage = player["total_damage"]
        name = "匿名玩家" if anonymous else player_name
        kungfu = Kungfu.with_internel_id(player["kungfu_id"])
        damage_rows.append(row.render(
            icon = kungfu.icon,
            name = f"{name} - {damage / team_damage:.2%}",
            rdps = f"{damage:,}",
            display = round(damage / top_damage * 100, 2),
            color = kungfu.color,
            percent = f"{player['damage_per_second']:,}",
        ))

    html = str(SimpleHTML(
        "jx3",
        "cqc_dps",
        title = "Inkar Suki 安婉儿 P1.5 化解伤害统计",
        battle_time = f"{duration}s | 总 DPS：{int(team_damage / duration):,}",
        dps_heading = "玩家化解伤害（第一位为总化解伤害，第二位为每秒化解伤害）",
        dps_stastic = "\n".join(damage_rows),
        damage_only = True,
        saohua = get_saohua(),
        font = ASSETS + "/font/PingFangSC-Semibold.otf",
    ))
    return await generate(html, ".container", segment = True)

# Liu Gong Zi
async def LGZAnalyze(file_name: str, url: str, anonymous: bool = False, user_id: int = 0):
    async with AsyncClient(verify = False) as client:
        resp = await client.post(
            f"{Config.jx3.api.cqc_url}/lgz_analyze",
            json = {
                "jcl_url": url,
                "jcl_name": file_name,
            },
            timeout = 600,
        )
        data = resp.json()

    tables = []
    final_tables = []

    data = data["data"]

    if len(data) == 0:
        return "未识别到有效传功次数，请检查该 JCL 是否为 25人英雄阆风悬城 - 柳公子 的 JCL！"

    def flush_tables():
        nonlocal tables, final_tables
        if not tables:
            return
        final_tables.append(
            Template(lgz_table).render(
                tables = "\n".join(tables),
            ),
        )
        tables = []

    for each_record in data:
        if not each_record:
            flush_tables()
            continue
        if each_record.get("disarm_kungfu") is not None:
            tables.append(
                Template(lgz_detail_template_body_main).render(
                    icon = Kungfu.with_internel_id(
                        int(each_record["disarm_kungfu"]),
                        True,
                    ).icon,
                    name = each_record["disarm_name"],
                    status = "点名缴械",
                    status_icon = ASSETS + "/image/jx3/attributes/2399.png",
                    time = Time(each_record["disarm_time"]).format("%H:%M:%S"),
                ),
            )
        if each_record.get("placer_kungfu") is not None:
            tables.append(
                Template(lgz_detail_template_body_main).render(
                    icon = Kungfu.with_internel_id(
                        int(each_record["placer_kungfu"]),
                        True,
                    ).icon,
                    name = each_record["placer_name"],
                    status = "放置武器",
                    status_icon = ASSETS + "/image/jx3/attributes/4558.png",
                    time = Time(each_record["placer_time"]).format("%H:%M:%S"),
                ),
            )
        transferers = sort_dict_list(
            each_record.get("transferers", []),
            "transferer_time",
        )
        for each_transferer in transferers:
            tables.append(
                Template(lgz_detail_template_body_sub).render(
                    icon = Kungfu.with_internel_id(
                        int(each_transferer["transferer_kungfu"]),
                        True,
                    ).icon,
                    name = each_transferer["transferer_name"],
                    status = "传功完成",
                    status_icon = ASSETS + "/image/jx3/attributes/2401.png",
                    time = Time(each_transferer["transferer_time"]).format("%H:%M:%S"),
                ),
            )
    flush_tables()
    html = Template(
        read(TEMPLATES + "/jx3/health_detail.html"),
    ).render(
        font = ASSETS + "/font/PingFangSC-Semibold.otf",
        tables = "\n".join(final_tables),
        saohua = get_saohua(),
        function_name = "柳公子 · 神秘装置记录",
    )
    image = await generate(html, ".container", segment = True)
    return image
