from concurrent.futures import ThreadPoolExecutor
from typing import Any, cast
from nonebot.exception import ActionFailed
from nonebot.log import logger
from nonebot.adapters.onebot.v11 import (
    Bot,
    Message,
    GroupMessageEvent,
    GroupUploadNoticeEvent,
)
from nonebot.params import CommandArg, Arg
from nonebot.matcher import Matcher
from nonebot.typing import T_State

from src.const.jx3.kungfu import Kungfu
from src.const.jx3.server import Server
from src.const.prompts import PROMPT
from src.utils.command import on_command
from src.utils.network import Request
from src.utils.analyze import check_number
from src.utils.database import db, logs_db
from src.utils.database.classes import EquipReplacementLog, PlayerEquipsCache, RoleData
from src.utils.database.attributes import JX3PlayerAttribute, parse_conditions
from src.utils.database.operation import get_group_settings
from src.utils.database.player import search_player, get_uid_data
from src.utils.permission import check_permission, denied

from src.plugins.preferences.app import Preference
from src.plugins.notice import notice
from src.plugins.jx3.calculator.compare import get_equip_list, get_enchant_list, EquipInfo, EnchantInfo
from src.plugins.jx3.calculator.equipment_rating import get_equipment_rating_support_status

import asyncio
import hashlib

from .v2_remake import get_attr_v2_remake, get_attr_v2_remake_build, get_attr_v2_remake_global
from .v4 import get_attr_v4
from .equip_replace import EQUIP_LOCATION, replace_enchant_in_equip_lines

attribute_matcher = on_command(
    "jx3_attribute",
    command_key = "属性",
    aliases = {"属性", "查装"},
    force_whitespace = True,
    priority = 5,
)

SPECIAL_PVE_KUNGFU_TAGS = {
    10014: "QCPVE",
    10015: "JCPVE",
    10224: "JYPVE",
    10225: "TLPVE",
    10821: "WXPVE",
}

def _is_attribute_selector(value: str) -> bool:
    return bool(parse_conditions(value)) or Kungfu(value).id is not None

ATTRIBUTE_IMAGE_SEND_FAILED = ("属性图已生成，但 QQ 富媒体上传失败。"
                               "建议重启 napcat。")

DELETE_EQUIPMENT_PERMISSION_NODE = "jx3.attribute.equipment.delete"

async def finish_attribute_response(matcher: type[Matcher], data: Any) -> None:
    try:
        await matcher.finish(data)
    except ActionFailed as exc:
        logger.warning(f"属性查询结果发送失败，已尝试文本降级：{exc}")
        try:
            await matcher.finish(ATTRIBUTE_IMAGE_SEND_FAILED)
        except ActionFailed as fallback_exc:
            logger.warning(f"属性查询文本降级发送失败，已忽略本次发送错误：{fallback_exc}")

delete_equipment_matcher = on_command(
    "jx3_delete_equipment",
    command_key = None,
    aliases = {"删除装备"},
    force_whitespace = True,
    priority = 5,
)

@delete_equipment_matcher.handle()
async def _(event: GroupMessageEvent, args: Message = CommandArg()):
    if not check_permission(event.user_id, DELETE_EQUIPMENT_PERMISSION_NODE):
        await delete_equipment_matcher.finish(denied(DELETE_EQUIPMENT_PERMISSION_NODE))

    parts = args.extract_plain_text().strip().split()
    if len(parts) not in (3, 4):
        await delete_equipment_matcher.finish(
            "参考格式：删除装备 <服务器> <角色名> <心法> [标签]",
        )

    server_input, role_name, kungfu_name = parts[:3]
    server = Server(server_input).server
    if not server:
        await delete_equipment_matcher.finish(PROMPT.ServerNotExist)
    tag = parts[3].upper() if len(parts) == 4 else ""
    kungfu = Kungfu(kungfu_name)
    kungfu_id = kungfu.id
    if kungfu_id is None:
        await delete_equipment_matcher.finish(f"无法识别心法：{kungfu_name}")

    role_info = await search_player(role_name = role_name, server_name = server)
    if not role_info.globalRoleId:
        await delete_equipment_matcher.finish(PROMPT.PlayerNotExist)

    condition = "global_role_id = ? AND kungfu_id = ?"
    condition_args: list[str | int] = [str(role_info.globalRoleId), kungfu_id]
    if tag:
        condition += " AND UPPER(tag) = ?"
        condition_args.append(tag)

    records = cast(
        list[PlayerEquipsCache],
        db.where_all(
            PlayerEquipsCache(),
            condition,
            *condition_args,
            default = [],
        ) or [],
    )
    if not records:
        scope = f"、标签 {tag}" if tag else ""
        await delete_equipment_matcher.finish(
            f"未找到 {server} {role_name} 的 {kungfu.name or kungfu_name}{scope} 装备。",
        )

    db.delete(PlayerEquipsCache(), condition, *condition_args)
    scope = f"、标签 {tag}" if tag else "的全部标签"
    await delete_equipment_matcher.finish(
        f"已删除 {server} {role_name} 的 {kungfu.name or kungfu_name}{scope}装备，共 {len(records)} 条。",
    )

@attribute_matcher.handle()
async def _(event: GroupMessageEvent, args: Message = CommandArg()):
    if args.extract_plain_text() == "":
        return
    arg = args.extract_plain_text().strip().split(" ")
    if len(arg) not in [1, 2, 3]:
        await attribute_matcher.finish(
            PROMPT.ArgumentCountInvalid +
            "\n参考格式：属性 <服务器> <角色名> [标签/心法]\n参考格式：属性 <角色名> <标签/心法>（使用本群绑定服务器）\n参考格式：属性 <角色名·服务器>",
        )
    if len(arg) == 1:
        server = None
        role_name = arg[0]
        tags = ""
    elif len(arg) == 2:
        if _is_attribute_selector(arg[-1]):
            server = None
            role_name = arg[0]
            tags = arg[1]
        else:
            server = arg[0]
            role_name = arg[1]
            tags = ""
    else:
        server = arg[0]
        role_name = arg[1]
        tags = arg[-1]
    server = Server(server, event.group_id).server
    if not server:
        await attribute_matcher.finish(PROMPT.ServerNotExist)
    ver = Preference(event.user_id, "", "").setting("属性")
    if ver == "v4":
        data = await get_attr_v4(server, role_name, tags, group_id = event.group_id)
    else:
        data = await get_attr_v2_remake(server, role_name, segment = True, group_id = event.group_id)
    await finish_attribute_response(attribute_matcher, data)

attribute_v2remake_matcher = on_command(
    "jx3_addritube_v2_remake",
    command_key = "属性",
    aliases = {"属性v2r", "查装v2r"},
    force_whitespace = True,
    priority = 5,
)

@attribute_v2remake_matcher.handle()
async def _(event: GroupMessageEvent, args: Message = CommandArg()):
    if args.extract_plain_text() == "":
        return
    arg = args.extract_plain_text().strip().split(" ")
    if len(arg) not in [1, 2]:
        await attribute_v2remake_matcher.finish(PROMPT.ArgumentCountInvalid + "\n参考格式：属性v2r <服务器> <角色名>")
    if len(arg) == 1:
        server = None
        role = arg[0]
    else:
        server = arg[0]
        role = arg[1]
    server = Server(server, event.group_id).server
    if not server:
        await attribute_v2remake_matcher.finish(PROMPT.ServerNotExist)
    data = await get_attr_v2_remake(server, role, segment = True, group_id = event.group_id)
    await finish_attribute_response(attribute_v2remake_matcher, data)

attribute_v4_matcher = on_command(
    "jx3_addritube_v4",
    command_key = "属性",
    aliases = {"属性v4", "查装v4"},
    force_whitespace = True,
    priority = 5,
)

@attribute_v4_matcher.handle()
async def _(event: GroupMessageEvent, args: Message = CommandArg()):
    if args.extract_plain_text() == "":
        return
    arg = args.extract_plain_text().strip().split(" ")
    if len(arg) not in [1, 2, 3]:
        await attribute_v4_matcher.finish(
            PROMPT.ArgumentCountInvalid + "\n参考格式：属性v4 <服务器> <角色名> [标签/心法]\n参考格式：属性v4 <角色名> <标签/心法>（使用本群绑定服务器）",
        )
    if len(arg) == 1:
        server = None
        role_name = arg[0]
        tags = ""
    elif len(arg) == 2:
        if _is_attribute_selector(arg[-1]):
            server = None
            role_name = arg[0]
            tags = arg[1]
        else:
            server = arg[0]
            role_name = arg[1]
            tags = ""
    else:
        server = arg[0]
        role_name = arg[1]
        tags = arg[-1]
    server = Server(server, event.group_id).server
    if not server:
        await attribute_v4_matcher.finish(PROMPT.ServerNotExist)
    data = await get_attr_v4(server, role_name, tags, group_id = event.group_id)
    await finish_attribute_response(attribute_v4_matcher, data)

attribute_repo = on_command(
    "jx3_attribute_repo",
    command_key = "属性",
    aliases = {"属性库"},
    priority = 5,
    force_whitespace = True,
)

@attribute_repo.handle()
async def _(event: GroupMessageEvent, args: Message = CommandArg()):
    if args.extract_plain_text().strip() == "":
        return
    num = args.extract_plain_text().strip()
    if not check_number(num):
        await attribute_repo.finish("属性库仅支持使用全服ID进行查看！")
    image = await get_attr_v2_remake_global(int(num))
    await finish_attribute_response(attribute_repo, image)

attribute_build = on_command(
    "jx3_attribute_build",
    command_key = "配装器",
    aliases = {"配装器"},
    priority = 5,
    force_whitespace = True,
)

@attribute_build.handle()
async def _(event: GroupMessageEvent, args: Message = CommandArg()):
    if args.extract_plain_text().strip() == "":
        return
    jcl_line = args.extract_plain_text().strip()
    image = await get_attr_v2_remake_build(jcl_line)
    await finish_attribute_response(attribute_build, image)

ATTRIBUTE_SUBMIT_USAGE = (
    "提交属性 可接受以下格式：\n"
    "1. 提交属性 <服务器> <角色名/ID> <心法> <茗伊装备导出码>\n"
    "2. 提交属性 <角色名/ID> <心法> <茗伊装备导出码>（使用本群绑定服务器）\n"
    "3. 提交属性 <服务器> <角色名/ID> <心法>\n"
    "4. 提交属性 <角色名/ID> <心法>（使用本群绑定服务器）"
)

async def get_attribute_submit_player(role: str, server: str):
    if check_number(role):
        player_info = await search_player(role_name = role, role_id = role, server_name = server, local_lookup = True)
        if player_info.roleId == "":
            player_info = await get_uid_data(role_id = role, server = server, msg = False)
    else:
        player_info = await search_player(role_name = role, server_name = server)
    return player_info

LOCAL_GLOBAL_ROLE_ID_BASE = 8_000_000_000_000_000_000

def build_local_global_role_id(role: str, server: str) -> str:
    digest = hashlib.sha1(f"{server}:{role}".encode("utf-8")).hexdigest()
    return str(LOCAL_GLOBAL_ROLE_ID_BASE + int(digest[:15], 16))

def build_attribute_submit_role(role: str, server: str, player_info: RoleData) -> RoleData:
    role_name = player_info.roleName or role
    global_role_id = player_info.globalRoleId or build_local_global_role_id(role_name, server)
    role_id = player_info.roleId or (role if check_number(role) else global_role_id)
    return RoleData(
        bodyName = player_info.bodyName,
        campName = player_info.campName,
        forceName = player_info.forceName,
        globalRoleId = global_role_id,
        roleName = role_name,
        roleId = role_id,
        serverName = server,
    )

def save_attribute_submit_role(role_info: RoleData) -> None:
    db.delete(RoleData(), "roleName = ? AND serverName = ?", role_info.roleName, role_info.serverName)
    db.delete(RoleData(), "roleId = ? AND serverName = ?", role_info.roleId, role_info.serverName)
    db.delete(RoleData(), "globalRoleId = ?", role_info.globalRoleId)
    db.save(role_info)

def validate_attribute_instance(instance: JX3PlayerAttribute) -> None:
    instance.validate()

def save_attribute_instance(
    instance: JX3PlayerAttribute,
    *,
    only_if_newer: bool = False,
) -> bool:
    validate_attribute_instance(instance)
    return instance.save(only_if_newer = only_if_newer)

def format_attribute_save_error(instance: JX3PlayerAttribute, exc: BaseException) -> str:
    kungfu = Kungfu.with_internel_id(instance.kungfu_id).name or str(instance.kungfu_id)
    role = instance.name or str(instance.global_role_id)
    error = str(exc).strip() or type(exc).__name__
    return f"{role}（{instance.global_role_id}，{kungfu}）：{error}"

async def save_plugin_attribute(role: str, server: str, kungfu_name: str, equip_data: str) -> tuple[RoleData, int]:
    kungfu_id = Kungfu(kungfu_name).id
    if kungfu_id is None:
        await attribute_submit.finish(PROMPT.KungfuNotExist)
    kungfu_id_pc = cast(int, Kungfu.with_internel_id(kungfu_id, True).id)
    player_info = await get_attribute_submit_player(role, server)
    role_info = build_attribute_submit_role(role, server, player_info)
    try:
        instance = await JX3PlayerAttribute.from_plugin(equip_data, kungfu_id_pc, int(role_info.globalRoleId))
        save_attribute_instance(instance)
        save_attribute_submit_role(role_info)
    except Exception as e:
        await attribute_submit.finish(f"导入的装备数据不可用，已拒绝入库：\n{e}")
    return role_info, kungfu_id_pc

def _attribute_submit_role_name(role_info: RoleData) -> str:
    return role_info.roleName or role_info.roleId or str(role_info.globalRoleId)

async def format_attribute_submit_success(role_info: RoleData, kungfu_id: int) -> str:
    role_name = _attribute_submit_role_name(role_info)
    message = f"已导入装备数据，请尝试使用指令：属性 {role_info.serverName} {role_name}"
    kungfu_name = Kungfu.with_internel_id(kungfu_id, convert_to_pc = True).name or str(kungfu_id)
    support_status = await get_equipment_rating_support_status(kungfu_id)
    if support_status is True:
        message += (
            f"\n该心法支持装备评级，使用指令：装备评级 {role_info.serverName} {role_name}"
            f"\n指定当前心法：装备评级 {role_info.serverName} {role_name} {kungfu_name}"
            f"\n选择公共JCL：装备评级 {role_info.serverName} {role_name} 评级列表"
        )
    elif support_status is False:
        message += (
            f"\n{kungfu_name} 暂无默认评级方案，"
            f"可发送「装备评级 {role_info.serverName} {role_name} {kungfu_name}」查看可选循环。"
        )
    else:
        message += "\n暂时无法确认该心法是否支持装备评级，请稍后使用 装备评级支持 查询。"
    return message

attribute_submit = on_command(
    "jx3_attribute_submit",
    command_key = None,
    aliases = {"提交属性"},
    priority = 5,
    force_whitespace = True,
)

@attribute_submit.handle()
async def _(event: GroupMessageEvent, state: T_State, matcher: Matcher, msg: Message = CommandArg()):
    plain_text = msg.extract_plain_text().strip()
    if plain_text == "":
        matcher.stop_propagation()
        return
    if plain_text.lower() in {"help", "帮助", "参数", "示例"}:
        await attribute_submit.finish(ATTRIBUTE_SUBMIT_USAGE)
    args = plain_text.split(maxsplit = 3)
    if len(args) == 4:
        server = Server(args[0], event.group_id).server
        role = args[1]
        kungfu_name = args[2]
        equip_data = args[3]
        if server is None:
            await attribute_submit.finish(PROMPT.ServerInvalid + "\n参考格式：提交属性 <服务器> <角色名> <心法>")
        role_info, kungfu_id_pc = await save_plugin_attribute(role, server, kungfu_name, equip_data)
        await attribute_submit.finish(await format_attribute_submit_success(role_info, kungfu_id_pc))

    args = plain_text.split(maxsplit = 2)
    if len(args) == 3 and Kungfu(args[1]).id is not None and Kungfu(args[2]).id is None:
        server = Server(None, event.group_id).server
        role = args[0]
        kungfu_name = args[1]
        equip_data = args[2]
        if server is None:
            await attribute_submit.finish(PROMPT.ServerInvalid + "\n参考格式：提交属性 <服务器> <角色名> <心法>")
        role_info, kungfu_id_pc = await save_plugin_attribute(role, server, kungfu_name, equip_data)
        await attribute_submit.finish(await format_attribute_submit_success(role_info, kungfu_id_pc))

    args = plain_text.split()
    if len(args) not in [2, 3]:
        await attribute_submit.finish(PROMPT.ArgumentCountInvalid + "\n" + ATTRIBUTE_SUBMIT_USAGE)
    if len(args) == 2:
        server = Server(None, event.group_id).server
        name = args[0]
        kungfu_name = args[1]
    else:
        server = Server(args[0], event.group_id).server
        name = args[1]
        kungfu_name = args[2]
    if server is None:
        await attribute_submit.finish(PROMPT.ServerInvalid + "\n参考格式：提交属性 <服务器> <角色名> <心法>")
    player_info = await get_attribute_submit_player(name, server)
    role_info = build_attribute_submit_role(name, server, player_info)
    kungfu_id = Kungfu(kungfu_name).id
    if kungfu_id is None:
        await attribute_submit.finish(PROMPT.KungfuNotExist + "\n参考格式：提交属性 <服务器> <角色名> <心法>")
    kungfu_id_pc = cast(int, Kungfu.with_internel_id(kungfu_id, True).id)
    state["kungfu_id"] = kungfu_id_pc
    state["global_role_id"] = int(role_info.globalRoleId)
    state["role_info"] = role_info
    await attribute_submit.send("请发送从茗伊插件-角色统计-装备统计中导出的装备数据，请从文本编辑器中复制后直接发送，不要修改任何内容：")

@attribute_submit.got("equip_data")
async def _(event: GroupMessageEvent, state: T_State, equip_data: Message = Arg()):
    data = equip_data.extract_plain_text()
    try:
        instance = await JX3PlayerAttribute.from_plugin(data, state["kungfu_id"], state["global_role_id"])
        save_attribute_instance(instance)
        save_attribute_submit_role(state["role_info"])
    except Exception as e:
        await attribute_submit.finish(f"导入的装备数据不可用，已拒绝入库：\n{e}")
    await attribute_submit.finish(await format_attribute_submit_success(state["role_info"], state["kungfu_id"]))

def _pve_tag_for_kungfu(kungfu_id: int) -> str:
    if kungfu_id in SPECIAL_PVE_KUNGFU_TAGS:
        return SPECIAL_PVE_KUNGFU_TAGS[kungfu_id]
    abbr = Kungfu.with_internel_id(kungfu_id).abbr
    if abbr == "T":
        return "TPVE"
    if abbr == "N":
        return "HPSPVE"
    return "DPSPVE"

async def _pve_kungfu_options(global_role_id: int) -> list[dict[str, Any]]:
    all_equips = await JX3PlayerAttribute.from_database(global_role_id, "", True)
    if not all_equips:
        return []
    latest_by_kungfu: dict[int, JX3PlayerAttribute] = {}
    for equip in all_equips:
        kungfu_id = int(equip.kungfu_id)
        if equip.tag != "PVE":
            continue
        current = latest_by_kungfu.get(kungfu_id)
        if current is None or equip.timestamp > current.timestamp:
            latest_by_kungfu[kungfu_id] = equip
    options: list[dict[str, Any]] = []
    for kungfu_id, equip in sorted(latest_by_kungfu.items(), key = lambda item: item[1].timestamp, reverse = True):
        kungfu = Kungfu.with_internel_id(kungfu_id, convert_to_pc = True)
        options.append(
            {
                "kungfu_id": kungfu_id,
                "tag": _pve_tag_for_kungfu(kungfu_id),
                "name": kungfu.name or str(kungfu_id),
            },
        )
    return options

def _format_replace_equip_kungfu_selection(options: list[dict[str, Any]]) -> str:
    msg = "检测到该玩家有多套 PVE 心法装备，请先选择要替换的心法："
    for index, option in enumerate(options, start = 1):
        msg += f"\n{index}. {option['name']}"
    return msg

def _format_replace_equip_selection(equips: list[EquipInfo]) -> str:
    reply_msg = "请从下面选择装备进行替换！"
    for index, equip in enumerate(equips, start = 1):
        reply_msg += f"\n{index}. ({equip.subkind}) {equip.name}\n{equip.quality} {' '.join(equip.attr)}"
    return reply_msg

replace_equip_matcher = on_command(
    "jx3_attribute_replace_equip",
    command_key = None,
    aliases = {"替换装备", "装备替换"},
    priority = 5,
    force_whitespace = True,
)

@replace_equip_matcher.handle()
async def _(event: GroupMessageEvent, state: T_State, matcher: Matcher, msg: Message = CommandArg()):
    if msg.extract_plain_text().strip() == "":
        matcher.stop_propagation()
        return
    args = msg.extract_plain_text().strip().split(" ")
    if len(args) != 4:
        await replace_equip_matcher.finish(PROMPT.ArgumentCountInvalid + "\n参考格式：替换装备 <服务器> <角色名> <装备部位> <装备关键词>")
    server = Server(args[0], event.group_id).server
    role_name = args[1]
    equip_location = args[2]
    equip_keyword = args[3]
    if server is None:
        await replace_equip_matcher.finish(PROMPT.ServerInvalid)
    role_info = await search_player(role_name = role_name, server_name = server)
    if role_info.globalRoleId == "":
        await replace_equip_matcher.finish(PROMPT.PlayerNotExist)
    await JX3PlayerAttribute.from_tuilan(role_info.roleId, role_info.serverName, role_info.globalRoleId)
    if equip_location not in EQUIP_LOCATION:
        await replace_equip_matcher.finish("装备部位输入错误，当前接受的装备部位如下：\n" + "、".join(EQUIP_LOCATION.keys()))
    to_replace_location_code = EQUIP_LOCATION[equip_location]
    equips = await get_equip_list(equip_keyword)
    match_equips = []
    for each_equip in equips:
        if each_equip.location_code == to_replace_location_code or (each_equip.location_code == 6
                                                                    and to_replace_location_code == 7):
            match_equips.append(each_equip)
    if not match_equips:
        await replace_equip_matcher.finish("未找到符合条件的装备，请尝试更换关键词！")
    state["equips"] = match_equips
    state["location"] = to_replace_location_code
    state["global_role_id"] = int(role_info.globalRoleId)
    options = await _pve_kungfu_options(int(role_info.globalRoleId))
    if not options:
        await replace_equip_matcher.finish("未找到该玩家可用于替换的 PVE 装备，请先提交或查询 PVE 装备后重试。")
    if len(options) > 1:
        state["replace_equip_kungfu_options"] = options
        await replace_equip_matcher.send(_format_replace_equip_kungfu_selection(options))
        return
    state["tag"] = options[0]["tag"]
    state["kungfu_id"] = options[0]["kungfu_id"]
    state["kungfu_name"] = options[0]["name"]
    await replace_equip_matcher.send(_format_replace_equip_selection(match_equips))

@replace_equip_matcher.got("num")
async def _(event: GroupMessageEvent, matcher: Matcher, state: T_State, num: Message = Arg()):
    num_text = num.extract_plain_text().strip()
    if not check_number(num_text):
        await replace_equip_matcher.finish("序号输入有误，请重新发起命令！")
    num_int = int(num_text)
    if "replace_equip_kungfu_options" in state:
        options: list[dict[str, Any]] = state["replace_equip_kungfu_options"]
        if num_int < 1 or num_int > len(options):
            await replace_equip_matcher.finish("选择的序号有误，请重新发起命令！")
        selected = options[num_int - 1]
        state["tag"] = selected["tag"]
        state["kungfu_id"] = selected["kungfu_id"]
        state["kungfu_name"] = selected["name"]
        state.pop("replace_equip_kungfu_options", None)
        state.pop("num", None)
        await replace_equip_matcher.send(_format_replace_equip_selection(state["equips"]))
        await matcher.reject()
    equips: list[EquipInfo] = state["equips"]
    replace_location_code: int = state["location"]
    tag: str = state["tag"]
    kungfu_id: int = state["kungfu_id"]
    kungfu_name: str = state["kungfu_name"]
    global_role_id: int = state["global_role_id"]
    if num_int < 1 or num_int > len(equips):
        await replace_equip_matcher.finish("选择的序号有误，请重新发起命令！")
    equip = equips[num_int - 1]
    new_log = EquipReplacementLog(
        user_id = event.user_id,
        message = f"替换了 {equip.name}（{equip.item_id}） 作为 {kungfu_name} PVE 的装备",
        global_role_id = global_role_id,
    )
    logs_db.save(new_log)
    pve_equips = await JX3PlayerAttribute.from_database(global_role_id, tag, True)
    if pve_equips is None:
        await replace_equip_matcher.finish(PROMPT.EquipNotFound)
    current_data = next(
        (item for item in pve_equips if int(item.kungfu_id) == int(kungfu_id) and item.tag == "PVE"),
        None,
    )
    if current_data is None:
        await replace_equip_matcher.finish(PROMPT.EquipNotFound)
    for each_equip_line in current_data.equip_lines:
        if each_equip_line[0] == replace_location_code:
            each_equip_line[2] = equip.item_id
    current_data.save()
    await replace_equip_matcher.finish(f"已替换为 {equip.name}，请尝试使用 属性 命令查询效果！")

replace_enchant_matcher = on_command(
    "jx3_attribute_replace_enchant",
    command_key = None,
    aliases = {"替换附魔"},
    priority = 5,
    force_whitespace = True,
)

@replace_enchant_matcher.handle()
async def _(event: GroupMessageEvent, state: T_State, matcher: Matcher, msg: Message = CommandArg()):
    if msg.extract_plain_text().strip() == "":
        matcher.stop_propagation()
        return
    args = msg.extract_plain_text().strip().split(" ")
    if len(args) != 5:
        await replace_enchant_matcher.finish(
            PROMPT.ArgumentCountInvalid + "\n参考格式：替换附魔 <服务器> <角色名> <标签> <装备部位> <附魔关键词>",
        )
    server = Server(args[0], event.group_id).server
    role_name = args[1]
    tag = args[2]
    equip_location = args[3]
    enchant_keyword = args[4]
    if server is None:
        await replace_enchant_matcher.finish(PROMPT.ServerInvalid)
    role_info = await search_player(role_name = role_name, server_name = server)
    if role_info.globalRoleId == "":
        await replace_enchant_matcher.finish(PROMPT.PlayerNotExist)
    if equip_location not in EQUIP_LOCATION:
        await replace_enchant_matcher.finish("装备部位输入错误，当前接受的装备部位如下：\n" + "、".join(EQUIP_LOCATION.keys()))
    to_replace_location_code = EQUIP_LOCATION[equip_location]
    enchants = await get_enchant_list(enchant_keyword)
    match_enchants = []
    for each_enchant in enchants:
        if each_enchant.location_code == to_replace_location_code or (each_enchant.location_code == 6
                                                                      and to_replace_location_code == 7):
            match_enchants.append(each_enchant)
    if not match_enchants:
        await replace_enchant_matcher.finish("未找到符合条件的附魔，请尝试更换关键词！")
    state["enchants"] = match_enchants
    state["location"] = to_replace_location_code
    state["global_role_id"] = int(role_info.globalRoleId)
    state["tag"] = tag
    reply_msg = "请从下面选择附魔进行替换！"
    num = 1
    for enchant in match_enchants:
        reply_msg += f"\n{num}. {enchant.name} \n描述：{enchant.desc or '无'}"
        num += 1
    await replace_enchant_matcher.send(reply_msg)

@replace_enchant_matcher.got("num")
async def _(event: GroupMessageEvent, state: T_State, num: Message = Arg()):
    num_text = num.extract_plain_text().strip()
    if not check_number(num_text):
        await replace_enchant_matcher.finish("序号输入有误，请重新发起命令！")
    num_int = int(num_text)
    enchants: list[EnchantInfo] = state["enchants"]
    replace_location_code: int = state["location"]
    tag: str = state["tag"]
    global_role_id: int = state["global_role_id"]
    if num_int < 1 or num_int > len(enchants):
        await replace_enchant_matcher.finish("选择的序号有误，请重新发起命令！")
    enchant = enchants[num_int - 1]
    current_data = await JX3PlayerAttribute.from_database(global_role_id, tag)
    if current_data is None:
        await replace_enchant_matcher.finish(PROMPT.EquipNotFound)
    new_log = EquipReplacementLog(
        user_id = event.user_id,
        message = f"替换了 {enchant.name}（{enchant.enchant_id}） 作为 {tag} 的附魔",
        global_role_id = global_role_id,
    )
    logs_db.save(new_log)
    try:
        current_data.equip_lines = replace_enchant_in_equip_lines(
            current_data.equip_lines,
            replace_location_code,
            enchant.enchant_id,
            is_color_stone = enchant.name.startswith("彩·"),
            is_common = enchant.is_common,
        )
    except ValueError:
        await replace_enchant_matcher.finish(PROMPT.EquipNotFound)
    current_data.save()
    await replace_enchant_matcher.finish(f"已替换为 {enchant.name}，请尝试使用 属性 命令查询效果！")

attribute_db_executor = ThreadPoolExecutor(max_workers = 1)
attribute_import_tasks: set[asyncio.Task[None]] = set()

def _finish_attribute_import_task(task: asyncio.Task[None]) -> None:
    attribute_import_tasks.discard(task)
    try:
        task.result()
    except Exception as exc:
        logger.exception(f"ATTR 文件后台导入失败：{exc}")

async def _import_attribute_jcl(bot: Bot, event: GroupUploadNoticeEvent) -> None:
    msg = "以下全局玩家ID完成入库："
    try:
        url = event.model_dump()["file"]["url"]
    except KeyError:
        file_id = event.model_dump()["file"]["id"]
        bus_id = event.model_dump()["file"]["busid"]
        file_data = await bot.call_api(
            "get_group_file_url",
            group_id = event.group_id,
            file_id = file_id,
            bus_id = bus_id,
        )
        url = file_data["url"]
    response = await Request(url).get()
    if len(response.content) > 2 * 1024 * 1024 and "Preview" not in get_group_settings(event.group_id, "additions"):
        return
    jcl_text = await asyncio.to_thread(response.content.decode, "gbk", "replace")
    attributes_data = await JX3PlayerAttribute.from_jcl(jcl_text)
    if not attributes_data:
        await bot.send_group_msg(group_id = event.group_id, message = "未识别到可入库的属性数据。")
        return
    loop = asyncio.get_running_loop()
    results = await asyncio.gather(
        *[
            loop.run_in_executor(
                attribute_db_executor,
                lambda data = each_data: save_attribute_instance(data, only_if_newer = True),
            ) for each_data in attributes_data
        ],
        return_exceptions = True,
    )
    saved_data = [each_data for each_data, result in zip(attributes_data, results) if result is True]
    skipped_data = [each_data for each_data, result in zip(attributes_data, results) if result is False]
    failed_data = [
        format_attribute_save_error(each_data, cast(BaseException, result))
        for each_data, result in zip(attributes_data, results) if isinstance(result, BaseException)
    ]
    if not saved_data and skipped_data:
        msg = "识别到的装备均已有时间戳更新或相同的记录，未执行替换。"
    elif not saved_data:
        msg = "未发现可用装备数据，已跳过不可用数据。"
    else:
        msg = "以下全局玩家ID完成入库："
    for each_data in saved_data:
        msg += f"\n{each_data.name}（{each_data.global_role_id}）"
    if skipped_data:
        msg += "\n以下角色已有时间戳更新或相同的装备，已跳过："
        for each_data in skipped_data:
            msg += f"\n{each_data.name}（{each_data.global_role_id}）"
    if failed_data:
        msg += "\n以下装备数据不可用，已跳过："
        for line in failed_data[:10]:
            msg += f"\n{line[:160]}"
        if len(failed_data) > 10:
            msg += f"\n另有 {len(failed_data) - 10} 条不可用数据已跳过。"
    await bot.send_group_msg(group_id = event.group_id, message = msg)

@notice.handle()
async def _(bot: Bot, event: GroupUploadNoticeEvent):
    if not event.file.name.endswith(".jcl"):
        return
    if event.file.name[:4] != "ATTR":
        return
    task = asyncio.create_task(_import_attribute_jcl(bot, event))
    attribute_import_tasks.add(task)
    task.add_done_callback(_finish_attribute_import_task)
