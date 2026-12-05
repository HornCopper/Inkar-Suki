"""QQ 官方群的身份配置入口与私聊可用功能。"""

from nonebot.matcher import Matcher

_setup_matchers: set[type[Matcher]] = set()
_private_matchers: set[type[Matcher]] = set()


def allow_unmatched_group(matcher: type[Matcher]) -> type[Matcher]:
    _setup_matchers.add(matcher)
    return matcher


def allowed_in_unmatched_group(matcher: Matcher) -> bool:
    return type(matcher) in _setup_matchers


def allow_official_private(matcher: type[Matcher]) -> type[Matcher]:
    _private_matchers.add(matcher)
    return matcher


def allowed_in_official_private(matcher: Matcher) -> bool:
    # 临时会话响应器继承原响应器，偏好重置等确认步骤继续可用。
    return any(isinstance(matcher, allowed) for allowed in _private_matchers)
