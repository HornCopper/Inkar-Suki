from nonebot import on_command
from nonebot.params import CommandArg
from nonebot.adapters.onebot.v11 import GroupMessageEvent, Message

from src.adapters.qq_official import QQCompatBot
from src.config import Config
from src.utils.group_binding import group_bindings
from src.utils.qq_official_policy import allow_unmatched_group


identity_matcher = allow_unmatched_group(
    on_command("官号信息", aliases = {"qq身份"}, priority = 5, force_whitespace = True),
)
# 初次引入时群尚未注册，此入口必须允许取得注册验证码。
set_group_matcher = allow_unmatched_group(
    on_command("设置群绑定", priority = 5, force_whitespace = True),
)


@set_group_matcher.handle()
async def set_group_binding(bot: QQCompatBot, event: GroupMessageEvent, args: Message = CommandArg()):
    if not bot.is_group:
        return
    parts = args.extract_plain_text().split()
    if len(parts) != 1 or any(segment.type != "text" for segment in args):
        await set_group_matcher.finish("格式：设置群绑定 <真实群号>")
    try:
        code = group_bindings().set_group(bot.raw_group_id, parts[0], bot.app_id, bot.raw_user_id)
    except ValueError as error:
        await set_group_matcher.finish(str(error))
    await set_group_matcher.finish(
        f"目标群号：{parts[0]}\n验证码：{code}\n"
        f"请前往任意 Inkar Suki 用户群 发送「提交群绑定 {code}」，"
        "验证码一小时内有效，提交后请在群内通知管理员，随后耐心等待即可。",
    )


@identity_matcher.handle()
async def show_identity(bot: QQCompatBot, event: GroupMessageEvent, args: Message = CommandArg()):
    if args.extract_plain_text().strip():
        return
    context = "群聊" if bot.is_group else "单聊上下文"
    status = "本群已完成注册！如出现问题请前往音卡官方群聊联系管理员！"
    if bot.is_group and bot.group_id < 0:
        groups = "、".join(Config.bot_basic.bot_group)
        destination = f"指定群聊（{groups}）" if groups else "机器人用户群"
        status = ("本群尚未注册，请在本群发送「设置群绑定 <真实群号>」获取验证码，"
                  f"再前往{destination}发送「提交群绑定 <验证码>」进入待审核列表。")
    await identity_matcher.finish(
        f"QQ 官方机器人\n用户 ID：{bot.raw_user_id}\n{context} ID：{bot.raw_group_id}\n"
        f"匹配用户：{event.user_id}\n匹配{context}：{event.group_id}\n"
        f"{status}"
    )
