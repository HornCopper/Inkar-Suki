from pydantic import BaseModel, Field, field_validator

from src.const.path import CONFIG, build_path
from src.utils.qq_official_config import QQOfficialConfig

import yaml

class BotBasic(BaseModel):
    bot_name: str
    bot_name_argument: str
    bot_owner: list[str]
    bot_repo: str
    bot_notice: dict[str, str]
    bot_group: list[str] = Field(default_factory = list)
    proxy: str = ""
    allow_private_commands: bool = False
    private_command_group_id: int = 0

    @field_validator("bot_group")
    @classmethod
    def validate_bot_group(cls, values: list[str]) -> list[str]:
        for value in values:
            if (not value.isascii() or not value.isdecimal() or len(value) > 19
                    or not 0 < int(value) < 2**63):
                raise ValueError("bot_basic.bot_group 必须是有效群号字符串的列表。")
        return list(dict.fromkeys(str(int(value)) for value in values))

class GitHubConfig(BaseModel):
    web_path: str
    github_personal_token: str = ""

class Jx3API(BaseModel):
    token: str
    token_v2: str = ""
    ticket: str
    url: str
    xsk_secret: str = ""
    sign_secret: str = ""
    enable: bool = False
    calculator_url: str = ""
    bla_url: str = ""
    cqc_url: str = ""

class Jx3WS(BaseModel):
    url: str
    token: str = ""
    enable: bool = False

class Jx3RaceRank(BaseModel):
    enabled: bool = True
    event_id: int = 24
    event_api: str = "https://team.jx3box.com/api/team/rank/events/{event_id}"
    boss_rank_api: str = (
        "https://team.jx3box.com/api/team/race/achieve/{achievement_id}/top100"
        "?server={server}&event_id={event_id}"
    )
    cache_version: int = 1

class Jx3Config(BaseModel):
    api: Jx3API
    ws: Jx3WS
    race_rank: Jx3RaceRank = Jx3RaceRank()

class QWeather(BaseModel):
    url: str
    token: str

class Hidden(BaseModel):
    offcial_token: str = ""

class config(BaseModel):
    bot_basic: BotBasic
    github: GitHubConfig
    jx3: Jx3Config
    weather: QWeather
    hidden: Hidden
    qq_official: QQOfficialConfig = Field(default_factory = QQOfficialConfig)

    @classmethod
    def from_yaml(cls, yaml_str: str) -> "config":
        config_data = yaml.safe_load(yaml_str)
        return cls(**config_data)

with open(build_path(CONFIG, ["config.yml"]), "r", encoding = "utf8") as f:
    Config = config.from_yaml(f.read())
