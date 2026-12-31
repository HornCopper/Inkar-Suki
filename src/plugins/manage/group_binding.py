import asyncio
import time

from nonebot import get_bots
from nonebot.adapters.onebot.v11 import Adapter, Bot, GroupMessageEvent, Message, MessageSegment
from nonebot.adapters.qq import Bot as QQBot
from nonebot.exception import AdapterException
from nonebot.log import logger
from nonebot.matcher import Matcher
from nonebot.params import Arg, CommandArg
from nonebot.rule import Rule

from src.config import Config
from src.adapters.qq_official.proactive import GroupPush
from src.utils.command import on_command
from src.utils.database.identity import MATCH_PERMISSION, get_identity_matcher
from src.utils.group_binding import group_bindings
from src.utils.group_binding_image import render_group_requests
from src.utils.nonebot_plugins import scheduler
from src.utils.permission import check_permission, denied

bot_groups = tuple(map(int, Config.bot_basic.bot_group))


def in_bot_group():
    async def check(bot: Bot, event: GroupMessageEvent) -> bool:
        return (isinstance(bot.adapter, Adapter) and event.message_type == "group" and event.group_id in bot_groups
                and not getattr(event, "qq_official", False))
    return Rule(check)


submit_binding_cmd = on_command("提交群绑定", rule = in_bot_group(), force_whitespace = True, priority = 5)
approve_cmd = on_command("通过群匹配", rule = in_bot_group(), force_whitespace = True, priority = 5)
reject_cmd = on_command("拒绝群匹配", rule = in_bot_group(), force_whitespace = True, priority = 5)
list_cmd = on_command("群绑定列表", rule = in_bot_group(), force_whitespace = True, priority = 5)
bulk_cmd = on_command("批量绑定", rule = in_bot_group(), force_whitespace = True, priority = 5)


@submit_binding_cmd.handle()
async def submit_group_binding(bot: Bot, event: GroupMessageEvent, args: Message = CommandArg()):
    parts = args.extract_plain_text().split()
    if len(parts) != 1 or any(segment.type != "text" for segment in args):
        await submit_binding_cmd.finish("格式：提交群绑定 <验证码>")
    try:
        number = group_bindings().submit_code(event.user_id, event.group_id, bot.self_id, parts[0], bot_groups)
    except ValueError as error:
        await submit_binding_cmd.finish(str(error))
    await submit_binding_cmd.finish(f"群绑定申请 #{number} 已进入待审核列表，审核通过后生效。")


def request_number(text: str) -> int:
    if text.isascii() and text.isdecimal() and len(text) <= 19 and 0 < int(text) < 2**63:
        return int(text)
    raise ValueError("请输入有效的申请编号。")


@approve_cmd.handle()
async def approve_application(event: GroupMessageEvent, args: Message = CommandArg()):
    if not check_permission(event.user_id, MATCH_PERMISSION):
        await approve_cmd.finish(denied(MATCH_PERMISSION))
    parts = args.extract_plain_text().split()
    if len(parts) != 1:
        await approve_cmd.finish("格式：通过群匹配 申请编号")
    try:
        result = get_identity_matcher().approve_group_request(request_number(parts[0]), event.user_id)
    except ValueError as error:
        await approve_cmd.finish(str(error))
    await approve_cmd.finish(f"已同意该申请。\n{result.source_id} -> {result.target_id}")


@reject_cmd.handle()
async def reject_application(event: GroupMessageEvent, args: Message = CommandArg()):
    if not check_permission(event.user_id, MATCH_PERMISSION):
        await reject_cmd.finish(denied(MATCH_PERMISSION))
    try:
        number = request_number(args.extract_plain_text().strip())
    except ValueError as error:
        await reject_cmd.finish(str(error))
    mapping = group_bindings().reject(number, event.user_id)
    if mapping is None:
        await reject_cmd.finish("该申请不在待审核列表中。")
    await reject_cmd.finish(f"已拒绝该申请。\n{mapping[0]} -> {mapping[1]}")


@list_cmd.handle()
async def list_applications(event: GroupMessageEvent, args: Message = CommandArg()):
    if not check_permission(event.user_id, MATCH_PERMISSION):
        await list_cmd.finish(denied(MATCH_PERMISSION))
    if args:
        await list_cmd.finish("格式：群绑定列表")
    rows = group_bindings().pending()
    images = await render_group_requests(rows)
    text = review_notes(rows) + "审核命令（复制发送，需群绑定审核权限）：\n通过群匹配 <申请编号>\n拒绝群匹配 <申请编号>\n批量绑定"
    await list_cmd.finish(images + Message("\n" + text))


def review_notes(rows: list[dict]) -> str:
    notes = []
    for row in rows:
        if row["target_conflict"]:
            notes.append(f"申请 #{row['id']}：目标群号与其他绑定或申请冲突，请先处理冲突。")
        elif row["already_matched"]:
            notes.append(f"申请 #{row['id']}：已绑定，审核通过时跳过重复归并。")
    return "\n".join(notes) + "\n" if notes else ""


@bulk_cmd.handle()
async def preview_bulk_binding(bot: Bot, event: GroupMessageEvent, matcher: Matcher, args: Message = CommandArg()):
    if not check_permission(event.user_id, MATCH_PERMISSION):
        await bulk_cmd.finish(denied(MATCH_PERMISSION))
    if args:
        await bulk_cmd.finish("格式：批量绑定")
    rows = group_bindings().pending()
    images = await render_group_requests(rows, bulk = True)
    if not rows:
        await bulk_cmd.finish(images)
    matcher.state["group_binding_snapshot"] = [(r["id"], r["source"], r["target"]) for r in rows]
    matcher.state["group_binding_sender"] = (bot.self_id, event.group_id, event.user_id)
    matcher.state["group_binding_expires"] = time.time() + 120
    text = review_notes(rows) + (
        f"是否全部通过图中 {len(rows)} 项申请？请原发送者在 120 秒内回复「确认全部通过」，其他回复取消。\n"
        "只处理本次预览中的申请。"
    )
    await bulk_cmd.send(images + Message("\n" + text))


@bulk_cmd.got("confirm")
async def confirm_bulk_binding(bot: Bot, event: GroupMessageEvent, matcher: Matcher, confirm: Message = Arg()):
    if ((bot.self_id, event.group_id, event.user_id) != matcher.state["group_binding_sender"]
            or event.group_id not in bot_groups or getattr(event, "qq_official", False)):
        await bulk_cmd.finish("批量绑定确认会话无效，请重新发送「批量绑定」。")
    if not check_permission(event.user_id, MATCH_PERMISSION):
        await bulk_cmd.finish(denied(MATCH_PERMISSION))
    if time.time() > matcher.state["group_binding_expires"]:
        await bulk_cmd.finish("批量绑定确认已过期，请重新发送「批量绑定」。")
    if (confirm.extract_plain_text().strip() != "确认全部通过"
            or any(segment.type != "text" for segment in confirm)):
        await bulk_cmd.finish("已取消批量绑定。")
    try:
        results = get_identity_matcher().approve_group_requests(matcher.state["group_binding_snapshot"], event.user_id)
    except ValueError as error:
        await bulk_cmd.finish(str(error))
    await bulk_cmd.finish(f"批量绑定完成，已通过 {len(results)} 项申请。")


async def deliver_notices():
    requests = group_bindings()
    for bot in list(get_bots().values()):
        if isinstance(bot, QQBot):
            for _ in range(20):
                row = await asyncio.to_thread(requests.claim_result_notice, bot.self_id)
                if row is None:
                    break
                member = row["member_openid"] or requests.identities.lookup(
                    bot.self_id, f"member:{row['group_openid']}", row["applicant"],
                )
                group_id = requests.identities.resolve("group", row["source"])
                push = GroupPush(bot, row["group_openid"], group_id, requests.identities, "群绑定审核")
                result = "审核已通过！" if row["status"] == "approved" else "审核未通过。"
                fallback = Message(MessageSegment.text(f"申请人 QQ：{row['applicant']} {result}"))
                # 明确使用 Markdown 消息发送 @；普通文字回退不包含协议标签或 OpenID。
                message = Message(MessageSegment.text(f'<qqbot-at-user id="{member}" /> {result}')) if member else fallback
                # 每次领取都使用独立投递键，失败后的重试不会被主动消息去重吞掉。
                if await push.send(message, "", markdown = bool(member), fallback_message = fallback if member else None,
                                   delivery_key = f"group-binding:{row['id']}:{row['next_delivery']}"):
                    await asyncio.to_thread(requests.delivered, row["id"], row["status"])
                elif push.permission_denied:
                    await asyncio.to_thread(requests.defer_denied_result_notice, row["id"], row["status"])
            continue
        if not isinstance(bot, Bot):
            continue
        for _ in range(20):
            row = await asyncio.to_thread(requests.claim_notice, bot.self_id, bot_groups)
            if row is None:
                break
            number = row["id"]
            warning = "\n目标群号与其他绑定或申请冲突，请先处理冲突。" if row["target_conflict"] else ""
            if row["already_matched"]:
                warning += "\n这组 ID 已完成匹配，批准时会跳过重复归并。"
            message = (f"群匹配申请 #{number}\n申请人 QQ：{row['applicant']}\n官号群聊 ID：{row['source']}\n"
                       f"目标群号：{row['target']}{warning}\n\n"
                       f"审核命令（复制发送，需群绑定审核权限）：\n通过群匹配 {number}\n拒绝群匹配 {number}")
            try:
                await bot.send_group_msg(group_id = row["user_group"], message = message)
            except AdapterException:
                logger.warning("群绑定通知发送失败，将重试")
            else:
                await asyncio.to_thread(requests.delivered, number, row["status"])


group_bindings()
scheduler.add_job(deliver_notices, "interval", seconds = 5, max_instances = 1)
