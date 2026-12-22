from typing import Any
from jinja2 import Template
from nonebot.params import CommandArg
from nonebot.adapters.onebot.v11 import Message, GroupMessageEvent

from src.const.prompts import PROMPT
from src.const.jx3.dungeon import Dungeon
from src.const.jx3.kungfu import Kungfu
from src.const.jx3.server import Server
from src.const.jx3.school import School
from src.utils.command import on_command
from src.utils.database import rank_db as db
from src.utils.database.classes import CQCRank, THRRank
from src.utils.generate import generate
from src.utils.permission import check_permission
from src.utils.tcs_rank import get_tcs_rank_records
from src.templates import HTMLSourceCode

from .dungeon import get_rank
from .experience import get_zlrank
from .game import GAME_RANK_NAMES, get_game_rank
from .hps import get_battle_rank
from .team import parse_team_rank_data

from ._template import cqcrank_template_body, cqcrank_table_head

game_rank_matcher = on_command(
    "jx3_game_rank",
    command_key = "榜单",
    aliases = {"江湖榜单", "榜单"},
    priority = 5,
    force_whitespace = True,
)

@game_rank_matcher.handle()
async def _(event: GroupMessageEvent, argument: Message = CommandArg()):
    content = argument.extract_plain_text().strip()
    if not content:
        await game_rank_matcher.finish("可查询的榜单：\n" + "、".join(GAME_RANK_NAMES))
    args = content.split(maxsplit = 1)
    if len(args) == 1:
        server = Server(None, event.group_id).server
        rank_name = args[0]
    else:
        server = "" if args[0] == "全服" else Server(args[0], event.group_id).server
        rank_name = args[1]
    if server is None:
        await game_rank_matcher.finish(PROMPT.ServerNotExist)
    if rank_name not in GAME_RANK_NAMES:
        await game_rank_matcher.finish("榜单名称无效，可查询：\n" + "、".join(GAME_RANK_NAMES))
    await game_rank_matcher.finish(await get_game_rank(server, rank_name))

def _limit_rank_records_per_role(records: list[Any], limit: int) -> list[Any]:
    role_counts: dict[tuple[str, str], int] = {}
    result = []
    for record in records:
        role_key = (record.server_name, record.role_name)
        current_count = role_counts.get(role_key, 0)
        if current_count >= limit:
            continue
        role_counts[role_key] = current_count + 1
        result.append(record)
    return result

exp_rank_matcher = on_command(
    "jx3_zlrank",
    command_key = "榜单",
    aliases = {"资历排行", "资历榜单"},
    priority = 5,
    force_whitespace = True,
)

@exp_rank_matcher.handle()
async def _(event: GroupMessageEvent, argument: Message = CommandArg()):
    args = argument.extract_plain_text().split(" ")
    if len(args) not in [0, 1, 2]:
        await exp_rank_matcher.finish(PROMPT.ArgumentCountInvalid + "\n参考格式：资历排行 [服务器] [门派]")
    if args[0] == "":
        """
        CMD
        """
        server = ""
        school = ""
        if server is None:
            await exp_rank_matcher.finish(PROMPT.ServerNotExist)
    elif len(args) == 1:
        """
        CMD SCH/SRV
        """
        if Server(args[0], None).server is None:
            """
            CMD SCH
            """
            school = School(args[0]).name or ""
            server = ""
        else:
            """
            CMD SRV
            """
            school = ""
            server = Server(args[0], None).server or ""
    else:
        server = Server(args[0], event.group_id).server or ""
        school = School(args[1]).name or ""
    image = await get_zlrank(server, school)
    await exp_rank_matcher.finish(image)

rdps_rank_matcher = on_command("jx3_rdps_rank", command_key = "天梯", aliases = {"RD天梯", "rd天梯", "Rd天梯"}, priority = 5)

rhps_rank_matcher = on_command("jx3_rhps_rank", command_key = "天梯", aliases = {"RH天梯", "rh天梯", "Rh天梯"}, priority = 5)

# @rdps_rank_matcher.handle()
async def _(event: GroupMessageEvent, msg: Message = CommandArg()):
    if msg.extract_plain_text() == "":
        return
    args = msg.extract_plain_text().strip().split(" ")
    if len(args) != 4:
        await rdps_rank_matcher.finish(PROMPT.ArgumentCountInvalid + "\n参考格式：RD天梯 <副本名> <副本难度> <首领名> <心法名>")
    _dungeon_name = args[0]
    _dungeon_mode = args[1]
    boss_name = args[2]
    _kungfu_name = args[3]
    dungeon = Dungeon(_dungeon_name, _dungeon_mode)
    dungeon_name, dungeon_mode = dungeon.name, dungeon.mode
    kungfu_name = Kungfu(_kungfu_name).name
    inject_msg = ""
    if not dungeon_name or not dungeon_mode:
        inject_msg = PROMPT.DungeonInvalid
    if not kungfu_name:
        inject_msg = PROMPT.KungfuNotExist
    if inject_msg:
        await rdps_rank_matcher.finish(inject_msg)
    if dungeon_name == "缚罪之渊":
        dungeon_mode = ""
    reply_msg = await get_rank(str(dungeon_mode) + str(dungeon_name), boss_name, str(kungfu_name), "rdps")
    await rdps_rank_matcher.finish(reply_msg)

# @rhps_rank_matcher.handle()
async def _(event: GroupMessageEvent, msg: Message = CommandArg()):
    if msg.extract_plain_text() == "":
        return
    args = msg.extract_plain_text().strip().split(" ")
    if len(args) != 4:
        await rhps_rank_matcher.finish(PROMPT.ArgumentCountInvalid + "\n参考格式：RH天梯 <副本名> <副本难度> <首领名> <心法名>")
    _dungeon_name = args[0]
    _dungeon_mode = args[1]
    boss_name = args[2]
    _kungfu_name = args[3]
    dungeon = Dungeon(_dungeon_name, _dungeon_mode)
    dungeon_name, dungeon_mode = dungeon.name, dungeon.mode
    kungfu_name = Kungfu(_kungfu_name).name
    inject_msg = ""
    if not dungeon_name or not dungeon_mode:
        inject_msg = PROMPT.DungeonInvalid
    if not kungfu_name:
        inject_msg = PROMPT.KungfuNotExist
    if inject_msg:
        await rhps_rank_matcher.finish(inject_msg)
    if dungeon_name == "缚罪之渊":
        dungeon_mode = ""
    reply_msg = await get_rank(str(dungeon_mode) + str(dungeon_name), boss_name, str(kungfu_name), "rhps")
    await rhps_rank_matcher.finish(reply_msg)

cqcrank_carry = on_command(
    "jx3_cqc_carry",
    command_key = "天梯",
    aliases = {"池清川大C榜"},
    priority = 5,
    force_whitespace = True,
)

@cqcrank_carry.handle()
async def _(event: GroupMessageEvent, args: Message = CommandArg()):
    arg_content = args.extract_plain_text().strip()
    arg = arg_content.split(" ") if arg_content else []
    kungfu_id = 0
    value_type = "damage"
    if len(arg) == 1:
        kungfu = Kungfu(arg[0])
        kungfu_id = kungfu.id
        if kungfu_id is None:
            await cqcrank_carry.finish(PROMPT.KungfuNotExist)
        else:
            abbr = kungfu.abbr
            if abbr == "N":
                value_type = "health"
            else:
                value_type = "damage"
    elif len(arg) > 1:
        await cqcrank_carry.finish(PROMPT.ArgumentCountInvalid)
    all_record: list[CQCRank] | Any = db.where_all(CQCRank(), f"total_{value_type} != 0", default = [])
    effective_records: list[CQCRank] = []
    for each_record in all_record:
        if Kungfu.with_internel_id(
                each_record.kungfu_id, ).abbr in (["N", "T"] if value_type != "health" else ["D", "T"]):
            continue
        if each_record.damage_per_second < 0 or each_record.health_per_second < 0:
            continue
        if kungfu_id != 0 and each_record.kungfu_id != kungfu_id:
            if not (kungfu_id in [10144, 10145] and each_record.kungfu_id in [10144, 10145]):
                continue
        effective_records.append(each_record)
    effective_records = sorted(
        effective_records,
        key = lambda x: (x.damage_per_second if value_type == "damage" else x.health_per_second),
        reverse = True,
    )
    if len(effective_records) > 20:
        effective_records = effective_records[:20]
    results = []
    num = 0
    for each_record in effective_records:
        num += 1
        results.append(
            Template(
                cqcrank_template_body,
            ).render(
                rank = str(num),
                kungfu_icon = Kungfu.with_internel_id(each_record.kungfu_id).icon,
                name = each_record.role_name,
                server = each_record.server_name,
                value = "{:,}".format(each_record.total_damage if value_type == "damage" else each_record.total_health),
                value_per_second = "{:,}".format(
                    each_record.damage_per_second if value_type == "damage" else each_record.health_per_second,
                ),
            ),
        )
    html = str(
        HTMLSourceCode(
            application_name = "池清川排行榜",
            table_head = cqcrank_table_head,
            table_body = "\n".join(results),
        ),
    )
    image = await generate(html, ".container", segment = True)
    await cqcrank_carry.finish(image)

cqcrank_uncarry = on_command(
    "jx3_cqc_uncarry",
    command_key = "天梯",
    aliases = {"池清川大吸榜"},
    priority = 5,
    force_whitespace = True,
)

@cqcrank_uncarry.handle()
async def _(event: GroupMessageEvent, args: Message = CommandArg()):
    if not check_permission(event.user_id, "jx3.rank.uncarry.view"):
        await cqcrank_uncarry.finish("暂无权限查看大吸榜！")
    kungfu_id = 0
    value_type = "damage"
    arg_content = args.extract_plain_text().strip()
    arg = arg_content.split(" ") if arg_content else []
    if len(arg) == 1:
        kungfu = Kungfu(arg[0])
        kungfu_id = kungfu.id
        if kungfu_id is None:
            await cqcrank_uncarry.finish(PROMPT.KungfuNotExist)
        else:
            abbr = kungfu.abbr
            if abbr == "N":
                value_type = "health"
            else:
                value_type = "damage"
    elif len(arg) > 1:
        await cqcrank_uncarry.finish(PROMPT.ArgumentCountInvalid)
    all_record: list[CQCRank] | Any = db.where_all(CQCRank(), f"total_{value_type} != 0", default = [])
    effective_records: list[CQCRank] = []
    for each_record in all_record:
        if Kungfu.with_internel_id(
                each_record.kungfu_id, ).abbr in (["N", "T"] if value_type != "health" else ["D", "T"]):
            continue
        if each_record.total_damage >= 500000000:
            continue
        if each_record.damage_per_second < 0 or each_record.health_per_second < 0:
            continue
        if kungfu_id != 0 and each_record.kungfu_id != kungfu_id:
            if not (kungfu_id in [10144, 10145] and each_record.kungfu_id in [10144, 10145]):
                continue
        effective_records.append(each_record)
    effective_records = sorted(
        effective_records,
        key = lambda x: (x.damage_per_second if value_type == "damage" else x.health_per_second),
    )
    if len(effective_records) > 20:
        effective_records = effective_records[:20]
    results = []
    num = 0
    for each_record in effective_records:
        num += 1
        results.append(
            Template(
                cqcrank_template_body,
            ).render(
                rank = str(num),
                kungfu_icon = Kungfu.with_internel_id(each_record.kungfu_id).icon,
                name = each_record.role_name,
                server = each_record.server_name,
                value = "{:,}".format(each_record.total_damage if value_type == "damage" else each_record.total_health),
                value_per_second = "{:,}".format(
                    each_record.damage_per_second if value_type == "damage" else each_record.health_per_second,
                ),
            ),
        )
    html = str(
        HTMLSourceCode(
            application_name = "池清川排行榜",
            table_head = cqcrank_table_head,
            table_body = "\n".join(results),
        ),
    )
    image = await generate(html, ".container", segment = True)
    await cqcrank_uncarry.finish(image)

team_rank_matcher = on_command(
    "jx3_teamrank",
    command_key = "天梯",
    aliases = {"团队排名", "团队排行", "名人堂"},
    priority = 5,
    force_whitespace = True,
)

# @team_rank_matcher.handle()
async def _(event: GroupMessageEvent, raw_arg: Message = CommandArg()):
    arg_content = raw_arg.extract_plain_text().strip()
    if not arg_content:
        return
    else:
        args = arg_content.split(" ")
        if len(args) != 3:
            await team_rank_matcher.finish(PROMPT.ArgumentCountInvalid + "\n参考格式：名人堂 副本名 难度 首领名")
        _dungeon_name, _dungeon_mode, boss_name = args
        dungeon = Dungeon(_dungeon_name, _dungeon_mode)
        dungeon_name, dungeon_mode = (dungeon.name, dungeon.mode)
        if dungeon_name is None or dungeon_mode is None:
            await team_rank_matcher.finish(PROMPT.DungeonInvalid)
        msg = await parse_team_rank_data(dungeon_name, dungeon_mode, boss_name)
        await team_rank_matcher.finish(msg)

battle_rank_matcher = on_command(
    "jx3_battle_rank",
    command_key = "天梯",
    aliases = {"天梯", "天梯榜"},
    priority = 5,
)

# @battle_rank_matcher.handle()
async def _(event: GroupMessageEvent, msg: Message = CommandArg()):
    if msg.extract_plain_text() == "":
        return
    args = msg.extract_plain_text().strip().split(" ")
    if len(args) != 2:
        await battle_rank_matcher.finish(
            PROMPT.ArgumentCountInvalid + "\n参考格式：天梯 <首领名> <心法名>",
        )
    boss_name = args[0]
    kungfu_name = args[1]
    result = await get_battle_rank(kungfu_name, boss_name)
    await battle_rank_matcher.finish(result)

thrrank_carry = on_command(
    "jx3_thr_carry",
    command_key = "天梯",
    aliases = {"唐怀仁大C榜"},
    priority = 5,
    force_whitespace = True,
)

@thrrank_carry.handle()
async def _(event: GroupMessageEvent, args: Message = CommandArg()):
    arg_content = args.extract_plain_text().strip()
    arg = arg_content.split(" ") if arg_content else []
    kungfu_id = 0
    value_type = "damage"
    if len(arg) == 1:
        kungfu = Kungfu(arg[0])
        kungfu_id = kungfu.id
        if kungfu_id is None:
            await thrrank_carry.finish(PROMPT.KungfuNotExist)
        else:
            abbr = kungfu.abbr
            if abbr == "N":
                value_type = "health"
            else:
                value_type = "damage"
    elif len(arg) > 1:
        await thrrank_carry.finish(PROMPT.ArgumentCountInvalid)
    all_record: list[THRRank] | Any = db.where_all(THRRank(), f"total_{value_type} != 0", default = [])
    effective_records: list[THRRank] = []
    for each_record in all_record:
        if Kungfu.with_internel_id(each_record.kungfu_id).abbr in (["N"] if value_type != "health" else ["D", "T"]):
            continue
        if each_record.damage_per_second < 0 or each_record.health_per_second < 0:
            continue
        if kungfu_id != 0 and each_record.kungfu_id != kungfu_id:
            if not (kungfu_id in [10144, 10145] and each_record.kungfu_id in [10144, 10145]):
                continue
        effective_records.append(each_record)
    effective_records = sorted(
        effective_records,
        key = lambda x: (x.damage_per_second if value_type == "damage" else x.health_per_second),
        reverse = True,
    )
    effective_records = _limit_rank_records_per_role(effective_records, 3)
    if len(effective_records) > 20:
        effective_records = effective_records[:20]
    results = []
    num = 0
    for each_record in effective_records:
        num += 1
        results.append(
            Template(
                cqcrank_template_body,
            ).render(
                rank = str(num),
                kungfu_icon = Kungfu.with_internel_id(each_record.kungfu_id).icon,
                name = each_record.role_name,
                server = each_record.server_name,
                value = "{:,}".format(each_record.total_damage if value_type == "damage" else each_record.total_health),
                value_per_second = "{:,}".format(
                    each_record.damage_per_second if value_type == "damage" else each_record.health_per_second,
                ),
            ),
        )
    html = str(
        HTMLSourceCode(
            application_name = "唐怀仁排行榜",
            table_head = cqcrank_table_head,
            table_body = "\n".join(results),
        ),
    )
    image = await generate(html, ".container", segment = True)
    await thrrank_carry.finish(image)

THRRank_uncarry = on_command(
    "jx3_thr_uncarry",
    command_key = "天梯",
    aliases = {"唐怀仁大吸榜"},
    priority = 5,
    force_whitespace = True,
)

@THRRank_uncarry.handle()
async def _(event: GroupMessageEvent, args: Message = CommandArg()):
    if not check_permission(event.user_id, "jx3.rank.uncarry.view"):
        await THRRank_uncarry.finish("暂无权限查看大吸榜！")
    arg_content = args.extract_plain_text().strip()
    arg = arg_content.split(" ") if arg_content else []
    kungfu_id = 0
    value_type = "damage"
    if len(arg) == 1:
        kungfu = Kungfu(arg[0])
        kungfu_id = kungfu.id
        if kungfu_id is None:
            await THRRank_uncarry.finish(PROMPT.KungfuNotExist)
        else:
            abbr = kungfu.abbr
            if abbr == "N":
                value_type = "health"
            else:
                value_type = "damage"
    elif len(arg) > 1:
        await THRRank_uncarry.finish(PROMPT.ArgumentCountInvalid)
    all_record: list[THRRank] | Any = db.where_all(THRRank(), f"total_{value_type} != 0", default = [])
    effective_records: list[THRRank] = []
    for each_record in all_record:
        if Kungfu.with_internel_id(each_record.kungfu_id).abbr in (["N"] if value_type != "health" else ["D", "T"]):
            continue
        if each_record.damage_per_second < 0 or each_record.health_per_second < 0:
            continue
        if kungfu_id != 0 and each_record.kungfu_id != kungfu_id:
            if not (kungfu_id in [10144, 10145] and each_record.kungfu_id in [10144, 10145]):
                continue
        effective_records.append(each_record)
    effective_records = sorted(
        effective_records,
        key = lambda x: (x.damage_per_second if value_type == "damage" else x.health_per_second),
    )
    if len(effective_records) > 20:
        effective_records = effective_records[:20]
    results = []
    num = 0
    for each_record in effective_records:
        num += 1
        results.append(
            Template(
                cqcrank_template_body,
            ).render(
                rank = str(num),
                kungfu_icon = Kungfu.with_internel_id(each_record.kungfu_id).icon,
                name = each_record.role_name,
                server = each_record.server_name,
                value = "{:,}".format(each_record.total_damage if value_type == "damage" else each_record.total_health),
                value_per_second = "{:,}".format(
                    each_record.damage_per_second if value_type == "damage" else each_record.health_per_second,
                ),
            ),
        )
    html = str(
        HTMLSourceCode(
            application_name = "唐怀仁排行榜",
            table_head = cqcrank_table_head,
            table_body = "\n".join(results),
        ),
    )
    image = await generate(html, ".container", segment = True)
    await THRRank_uncarry.finish(image)


def render_tcs_rank_html(records: list[Any], kungfu_id: int, ascending: bool) -> str:
    value_type = "health" if Kungfu.with_internel_id(kungfu_id).abbr == "N" else "damage"
    metric = "HPS" if value_type == "health" else "DPS"
    title = "巨剑大吸榜" if ascending else "巨剑大C榜"
    results = []
    for rank, record in enumerate(records, 1):
        results.append(Template(cqcrank_template_body, autoescape = True).render(
            rank = rank,
            kungfu_icon = Kungfu.with_internel_id(record.kungfu_id).icon,
            name = record.role_name,
            server = record.server_name,
            value = "{:,}".format(getattr(record, f"total_{value_type}")),
            value_per_second = "{:,}".format(getattr(record, f"{value_type}_per_second")),
        ))
    table_head = cqcrank_table_head.replace("总伤/总疗", "两轮总疗" if value_type == "health" else "两轮总伤")
    table_head = table_head.replace("秒伤/秒疗", f"两轮 {metric} 之和")
    return str(HTMLSourceCode(
        application_name = title,
        table_head = table_head,
        table_body = "\n".join(results),
    ))


async def _handle_tcs_rank(matcher: Any, event: GroupMessageEvent, args: Message, ascending: bool) -> None:
    if ascending and not check_permission(event.user_id, "jx3.rank.uncarry.view"):
        await matcher.finish("暂无权限查看大吸榜！")
    arguments = args.extract_plain_text().strip().split()
    if len(arguments) > 1:
        await matcher.finish(PROMPT.ArgumentCountInvalid)
    kungfu_id = 0
    if arguments:
        kungfu_id = Kungfu(arguments[0]).id
        if kungfu_id is None:
            await matcher.finish(PROMPT.KungfuNotExist)
    records = get_tcs_rank_records(kungfu_id, ascending)
    if not records:
        await matcher.finish("暂无符合条件的巨剑榜单数据，请上传两轮均成功拔剑的 TCS- 日志。")
    html = render_tcs_rank_html(records, kungfu_id, ascending)
    image = await generate(html, ".container", segment = True)
    await matcher.finish(image)


tcsrank_carry = on_command(
    "jx3_tcs_carry",
    command_key = "天梯",
    aliases = {"巨剑大C榜", "巨剑大c榜"},
    priority = 5,
    force_whitespace = True,
)


@tcsrank_carry.handle()
async def handle_tcs_rank_carry(event: GroupMessageEvent, args: Message = CommandArg()):
    await _handle_tcs_rank(tcsrank_carry, event, args, False)


tcsrank_uncarry = on_command(
    "jx3_tcs_uncarry",
    command_key = "天梯",
    aliases = {"巨剑大吸榜"},
    priority = 5,
    force_whitespace = True,
)


@tcsrank_uncarry.handle()
async def handle_tcs_rank_uncarry(event: GroupMessageEvent, args: Message = CommandArg()):
    await _handle_tcs_rank(tcsrank_uncarry, event, args, True)
