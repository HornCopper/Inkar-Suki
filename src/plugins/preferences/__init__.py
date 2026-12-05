from nonebot.matcher import Matcher
from nonebot.params import CommandArg, Arg
from nonebot.typing import T_State
from nonebot.adapters.onebot.v11 import Message, GroupMessageEvent

from src.utils.command import on_command
from src.utils.analyze import check_number
from src.utils.database import db
from src.utils.database.classes import PersonalSettings
from src.utils.permission import check_permission, denied
from src.utils.identity import resolve_user_id
from src.utils.qq_official_policy import allow_official_private

from .app import Preference

personal_preferences = on_command("偏好", command_key = None, priority = 5, force_whitespace = True)
allow_official_private(personal_preferences)

@personal_preferences.handle()
async def _(event: GroupMessageEvent, msg: Message = CommandArg()):
    args = msg.extract_plain_text().split()
    if len(args) not in [0, 1, 2]:
        await personal_preferences.finish("格式错误，请参考下面的格式：\n查询目前偏好：偏好\n查询某项偏好：偏好 偏好项\n设置偏好：偏好 偏好项 设定值")
    if len(args) == 0:  # 查询
        image = await Preference(event.user_id, "", "").query()
        await personal_preferences.finish(image)
    elif len(args) == 1:  # 查询 偏好项
        reply = Preference(event.user_id, args[0], "").get()
        await personal_preferences.finish(reply)
    else:
        reply = Preference(event.user_id, args[0], args[1]).set()
        await personal_preferences.finish(reply)

reset_preferences = on_command("重置偏好", command_key = None, priority = 5, force_whitespace = True)
allow_official_private(reset_preferences)

@reset_preferences.handle()
async def _(event: GroupMessageEvent, state: T_State, matcher: Matcher, msg: Message = CommandArg()):
    user_id = msg.extract_plain_text().strip()
    if not check_number(user_id):
        matcher.stop_propagation()
        return
    else:
        if not user_id:
            user_id = event.user_id
        else:
            user_id = int(user_id)
        state["user_id"] = user_id
    await reset_preferences.send("确定要重置您的个人偏好吗？如果是，请发送“是”。\n注意：您绑定的角色和偏好会一并丢失。")

@reset_preferences.got("reply")
async def _(event: GroupMessageEvent, state: T_State, reply: Message = Arg()):
    if reply.extract_plain_text() == "是":
        target_user_id = resolve_user_id(state["user_id"])
        if event.user_id != target_user_id:
            if not check_permission(event.user_id, "preferences.reset_other"):
                await reset_preferences.finish(denied("preferences.reset_other"))
        db.delete(PersonalSettings(), "user_id = ?", str(target_user_id))
        await reset_preferences.finish("清除成功！您可以重新开始设置偏好以及绑定角色了！")
