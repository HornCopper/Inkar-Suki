import json
from pathlib import Path

from fastapi import Request
from fastapi.responses import FileResponse, JSONResponse
from nonebot import get_app, get_bots
from nonebot.adapters.onebot.v11 import Bot, GroupMessageEvent, Message, MessageSegment
from nonebot.exception import AdapterException
from nonebot.log import logger
from nonebot.params import CommandArg
from nonebot.rule import Rule

from src.config import Config
from src.const.path import TEMPLATES
from src.utils.command import on_command
from src.utils.database.identity import MATCH_PERMISSION, get_identity_matcher
from src.utils.group_authorization import FORM_PATH, group_requests
from src.utils.nonebot_plugins import scheduler
from src.utils.permission import check_permission, denied

settings = Config.group_authorization
applicant_groups = settings.applicant_groups
headers = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff",
           "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
                                      "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"}


async def form_page():
    return FileResponse(Path(TEMPLATES) / "group_authorization.html", headers = headers)


async def fill_form(request: Request):
    try:
        if request.headers.get("content-type", "").split(";")[0] != "application/json":
            raise ValueError("请通过申请页面提交。")
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 16384:
                raise ValueError("提交内容过长，请仅粘贴官号信息。")
            body.extend(chunk)
        try:
            data = json.loads(body)
        except (ValueError, RecursionError):
            raise ValueError("申请表格式无效。") from None
        if not isinstance(data, dict) or not all(isinstance(data.get(k), str) for k in ("qq", "info", "target")):
            raise ValueError("请填写全部三项。")
        token = data.get("token", "")
        if not isinstance(token, str):
            raise ValueError("请重新打开领取的申请链接。")
        group_requests().fill(data["qq"].strip(), data["info"].strip(), data["target"].strip(),
                              applicant_groups, settings.review_group, token)
    except ValueError as exc:
        return JSONResponse({"message": str(exc)}, status_code = 400, headers = headers)
    return JSONResponse({"message": "请回到领取链接的用户群发送「授权审核」。"}, headers = headers)


def in_group(*group_ids: int):
    async def check(event: GroupMessageEvent) -> bool:
        return (settings.enabled and event.message_type == "group" and event.group_id in group_ids
                and not getattr(event, "qq_official", False))
    return Rule(check)


apply_cmd = on_command("授权申请", rule = in_group(*applicant_groups), priority = 5)
submit_cmd = on_command("授权审核", rule = in_group(*applicant_groups), priority = 5)
approve_cmd = on_command("通过群匹配", rule = in_group(settings.review_group), force_whitespace = True, priority = 5)
reject_cmd = on_command("拒绝群匹配", rule = in_group(settings.review_group), force_whitespace = True, priority = 5)


@apply_cmd.handle()
async def open_application(bot: Bot, event: GroupMessageEvent, args: Message = CommandArg()):
    option = args.extract_plain_text().strip()
    if option in ("", "重填"):
        token = group_requests().open_form(event.user_id, event.group_id, settings.review_group, bot.self_id,
                                           reset = option == "重填", scoped_link = len(applicant_groups) > 1)
        url = settings.public_base_url.rstrip("/") + FORM_PATH
        await apply_cmd.finish(f"{url}#{token}" if token else url)


@submit_cmd.handle()
async def submit_application(bot: Bot, event: GroupMessageEvent, args: Message = CommandArg()):
    if not args:
        if group_requests().submit(event.user_id, event.group_id, settings.review_group, bot.self_id):
            await submit_cmd.finish("已提交审核")
        await submit_cmd.finish("请先完成申请表")


def request_number(text: str) -> int:
    if text.isascii() and text.isdecimal() and len(text) <= 19 and 0 < int(text) < 2**63:
        return int(text)
    raise ValueError("请输入有效的申请编号。")


@approve_cmd.handle()
async def approve_application(event: GroupMessageEvent, args: Message = CommandArg()):
    if not check_permission(event.user_id, MATCH_PERMISSION):
        await approve_cmd.finish(denied(MATCH_PERMISSION))
    parts = args.extract_plain_text().split()
    if not parts or parts[1:] not in ([], ["确认共用"]):
        await approve_cmd.finish("格式：通过群匹配 申请编号")
    try:
        get_identity_matcher().approve_group_request(request_number(parts[0]), event.user_id, event.group_id,
                                                     confirm_shared = len(parts) == 2)
    except ValueError as exc:
        await approve_cmd.finish(str(exc))
    await approve_cmd.finish("审核已通过")


@reject_cmd.handle()
async def reject_application(event: GroupMessageEvent, args: Message = CommandArg()):
    if not check_permission(event.user_id, MATCH_PERMISSION):
        await reject_cmd.finish(denied(MATCH_PERMISSION))
    try:
        number = request_number(args.extract_plain_text().strip())
    except ValueError as exc:
        await reject_cmd.finish(str(exc))
    changed = group_requests().reject(number, event.user_id, event.group_id)
    await reject_cmd.finish("已拒绝申请" if changed else "该申请不在待审核列表中。")


async def deliver_notices():
    requests = group_requests()
    for bot in list(get_bots().values()):
        if not isinstance(bot, Bot):
            continue
        for _ in range(20):
            row = requests.claim_notice(bot.self_id, applicant_groups, settings.review_group)
            if row is None:
                break
            number = row["id"]
            if row["status"] == "approved":
                group = row["user_group"]
                message = MessageSegment.at(row["applicant"]) + " 审核已通过"
            else:
                group = row["review_group"]
                warning = "\n目标群号已有其他绑定，通过后将共用群数据。" if row["shared"] else ""
                if row["already_matched"]:
                    warning += "\n这组 ID 已完成匹配，批准时会跳过重复归并。"
                message = (f"群匹配申请 #{number}\n申请人 QQ：{row['applicant']}\n官号群聊 ID：{row['source']}\n"
                           f"目标群号：{row['target']}{warning}\n通过群匹配 {number}\n拒绝群匹配 {number}")
            try:
                await bot.send_group_msg(group_id = group, message = message)
            except AdapterException:
                logger.warning("群授权通知发送失败，将重试")
            else:
                requests.delivered(number, row["status"], row["shared"])


if settings.enabled:
    group_requests()
    app = get_app()
    app.add_api_route(FORM_PATH, form_page, methods = ["GET"], include_in_schema = False)
    app.add_api_route(FORM_PATH, fill_form, methods = ["POST"], include_in_schema = False)
    scheduler.add_job(deliver_notices, "interval", seconds = 5, max_instances = 1)
