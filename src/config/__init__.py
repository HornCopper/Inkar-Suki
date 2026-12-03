from pydantic import BaseModel, Field, PositiveInt

from src.const.path import CONFIG, build_path
from src.utils.qq_official_config import QQOfficialConfig

import yaml

class BotBasic(BaseModel):
    bot_name: str
    bot_name_argument: str
    bot_owner: list[str]
    bot_repo: str
    bot_notice: dict[str, str]
    proxy: str = ""
    allow_private_commands: bool = False
    private_command_group_id: int = 0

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

class GroupAuthorization(BaseModel):
    user_group: int = Field(default = 0, ge = 0)
    user_groups: list[PositiveInt] = Field(default_factory = list)
    review_group: int = Field(default = 0, ge = 0)
    public_base_url: str = ""

    @property
    def applicant_groups(self) -> tuple[int, ...]:
        groups = [self.user_group, *self.user_groups] if self.user_group else self.user_groups
        return tuple(dict.fromkeys(groups))

    @property
    def enabled(self) -> bool:
        return (bool(self.applicant_groups) and self.review_group > 0 and self.review_group not in self.applicant_groups
                and self.public_base_url.startswith(("https://", "http://")))

class config(BaseModel):
    bot_basic: BotBasic
    github: GitHubConfig
    jx3: Jx3Config
    weather: QWeather
    hidden: Hidden
    group_authorization: GroupAuthorization = Field(default_factory = GroupAuthorization)
    qq_official: QQOfficialConfig = Field(default_factory = QQOfficialConfig)

    @classmethod
    def from_yaml(cls, yaml_str: str) -> "config":
        config_data = yaml.safe_load(yaml_str)
        return cls(**config_data)

with open(build_path(CONFIG, ["config.yml"]), "r", encoding = "utf8") as f:
    Config = config.from_yaml(f.read())
