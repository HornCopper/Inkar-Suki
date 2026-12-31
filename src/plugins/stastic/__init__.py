import asyncio
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import sqlite3
from pathlib import Path
from jinja2 import Template
from datetime import datetime

from nonebot.params import CommandArg
from nonebot.adapters.onebot.v11 import (
    Bot,
    Message,
    MessageEvent,
    GroupMessageEvent,
)

from src.utils.command import on_command
from src.utils.message import message_universal
from src.utils.database import cache_db
from src.utils.database.classes import GroupMessageRecord
from src.utils.time import Time
from src.utils.generate import generate
from src.utils.permission import check_permission, denied
from src.templates import HTMLSourceCode

from .utils import get_date_timestamp
from ._template import template_body, table_head
from .command_statistics import render_command_statistics
from .analyzer_statistics import render_analyzer_statistics

COMMAND_STATISTICS_PERMISSION_NODE = "bot.statistics.command"
_MESSAGE_STATISTICS_EXECUTOR = ThreadPoolExecutor(max_workers = 1, thread_name_prefix = "message-statistics")

command_statistics_matcher = on_command(
    "command_statistics",
    command_key = None,
    aliases = {"命令统计"},
    force_whitespace = True,
    priority = 5,
)

@command_statistics_matcher.handle()
async def _(event: MessageEvent, args: Message = CommandArg()):
    if not check_permission(event.user_id, COMMAND_STATISTICS_PERMISSION_NODE):
        await command_statistics_matcher.finish(
            denied(COMMAND_STATISTICS_PERMISSION_NODE),
        )
    await command_statistics_matcher.finish(
        await render_command_statistics(args.extract_plain_text()),
    )

analyzer_statistics_matcher = on_command(
    "analyzer_statistics",
    command_key = None,
    aliases = {"分析器统计"},
    force_whitespace = True,
    priority = 5,
)

@analyzer_statistics_matcher.handle()
async def _(event: MessageEvent, args: Message = CommandArg()):
    if not check_permission(event.user_id, COMMAND_STATISTICS_PERMISSION_NODE):
        await analyzer_statistics_matcher.finish(
            denied(COMMAND_STATISTICS_PERMISSION_NODE),
        )
    await analyzer_statistics_matcher.finish(
        await render_analyzer_statistics(args.extract_plain_text()),
    )

today_message_count = on_command("today_message_count", command_key = None, aliases = {"本群发言统计"}, priority = 5)

def get_group_message_counts(group_id: int, start: int, end: int) -> tuple[Counter[int], bool]:
    path = Path(cache_db.db_name).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(path, uri = True, timeout = 5)) as conn:
        conn.execute("BEGIN")
        counts = Counter(dict(conn.execute(
            "SELECT user_id, COUNT(*) FROM group_message_record "
            "WHERE group_id = ? AND timestamp BETWEEN ? AND ? GROUP BY user_id", (group_id, start, end),
        )))
        legacy = conn.execute(
            "SELECT user_id, PICKLE_BYTES_messages FROM group_message WHERE group_id = ?", (group_id,),
        ).fetchall()
        has_history = bool(legacy or counts or conn.execute(
            "SELECT 1 FROM group_message_record WHERE group_id = ? LIMIT 1", (group_id,),
        ).fetchone())
    for user_id, data in legacy:
        messages = cache_db._load({"PICKLE_BYTES_messages": data}).get("messages", [])
        counts[user_id] += sum(start <= message.get("timestamp", 0) <= end for message in messages)
    return counts, has_history

@today_message_count.handle()
async def _(bot: Bot, event: GroupMessageEvent, args: Message = CommandArg()):
    start, end = get_date_timestamp(args.extract_plain_text())
    if args.extract_plain_text() == "all":
        start, end = (0, int(datetime.now().timestamp()))
    counts, has_history = await asyncio.to_thread(get_group_message_counts, event.group_id, start, end)
    if not has_history:
        await today_message_count.finish("唔……目前没有任何发言记录！")
    if not any(counts.values()):
        await today_message_count.finish("唔……没有该时间段的发言记录！")
    group_member_data: list[dict] = await bot.call_api("get_group_member_list", group_id = event.group_id)
    num = 0
    table = []
    for user_id, msg_count in counts.most_common():
        if msg_count == 0:
            continue
        member_data: list[dict] = [g for g in group_member_data if g["user_id"] == user_id]
        if len(member_data) != 1:
            continue
        nickname: str = member_data[0]["card"] or member_data[0]["nickname"]
        num += 1
        table.append(
            Template(
                template_body,
            ).render(
                rank = str(num),
                avatar = f"https://q.qlogo.cn/headimg_dl?dst_uin={user_id}&spec=100&img_type=jpg",
                nickname = nickname,
                user_id = user_id,
                count = msg_count,
            ),
        )
        if num == 50:
            break
    html = str(
        HTMLSourceCode(
            application_name = f"发言统计 · {event.group_id}",
            table_head = table_head,
            table_body = "\n".join(table),
        ),
    )
    image = await generate(html, ".container", segment = True)
    await today_message_count.finish(image)

@message_universal.handle()
async def _(event: GroupMessageEvent):
    await asyncio.get_running_loop().run_in_executor(
        _MESSAGE_STATISTICS_EXECUTOR, cache_db.save,
        GroupMessageRecord(group_id = event.group_id, user_id = event.user_id, timestamp = Time().raw_time),
    )
