from typing import ClassVar

from src.utils.database.lib import LiteModel, BaseModel

class Account(LiteModel):
    TABLE_NAME: ClassVar[str] = "accounts"
    user_id: int = 0
    checkin_counts: int = 0
    coins: int = 0
    permission_nodes: list[str] = []
    last_checkin: int = 0

class CheckinPrize(LiteModel):
    TABLE_NAME: ClassVar[str] = "checkin_prizes"
    name: str = ""
    probability: int = 0  # 百万分比，100% = 1_000_000
    remaining: int = -1  # -1 表示不限量
    enabled: bool = True
    creator_id: int = 0
    created_at: int = 0
    permission_scope: str = ""  # 空值为人工兑付；user / group 为自助权限奖品
    permission_node: str = ""

class CheckinPrizeAward(LiteModel):
    TABLE_NAME: ClassVar[str] = "checkin_prize_awards"
    user_id: int = 0
    prize_id: int = 0
    prize_name: str = ""
    provider_id: int = 0
    awarded_at: int = 0
    delivered_at: int = 0
    delivered_by: int = 0
    permission_scope: str = ""
    permission_node: str = ""
    delivered_target: int = 0  # 权限实际授予的 QQ 号或群号

class Affections(LiteModel):
    TABLE_NAME: ClassVar[str] = "affections"
    server: str = ""
    uin_1: int = 0
    uin_2: int = 0
    name_1: str = ""
    name_2: str = ""
    time: int = 0
    school_1: str = ""
    school_2: str = ""

class Applicationslist(LiteModel):
    TABLE_NAME: ClassVar[str] = "applications"
    applications_list: list = []

class BannedUser(LiteModel):
    TABLE_NAME: ClassVar[str] = "ban"
    user_id: int = 0
    reason: str = ""

class BanRecord(LiteModel):
    TABLE_NAME: ClassVar[str] = "ban_record"
    user_id: int = 0
    group_id: int = 0
    expire: int = 0

class GroupSettings(LiteModel):
    TABLE_NAME: ClassVar[str] = "settings"
    server: str = ""
    group_id: str = ""
    subscribe: list[str] = []
    additions: list[str] = []
    permission_nodes: list[str] = []
    welcome: str = "欢迎入群！"
    blacklist: list[dict[str, str]] = []
    wiki: dict = {"startwiki": "", "interwiki": []}
    webhook: list[str] = []
    opening: list = []
    expire: int = 0
    invitor: int = 0

class RaidTeamHealth(LiteModel):
    TABLE_NAME: ClassVar[str] = "raid_team_health"
    creator_id: int = 0
    group_id: int = 0
    team_name: str = ""
    feature_code: str = ""
    members: list = []
    create_time: int = 0
    update_time: int = 0

class ItemKeywordMap(LiteModel):
    TABLE_NAME: ClassVar[str] = "item_keyword"
    map_name: str = ""
    raw_name: str = ""

class JX3APIWSData(LiteModel):
    TABLE_NAME: ClassVar[str] = "jx3api_wsdata"
    action: int = 0
    event: str = ""
    data: dict = {}
    timestamp: int = 0

class PersonalSetting(BaseModel):
    attribute: str = "v4"
    theme: str = "浅色"
    ui_color: str = "默认"
    trade: str = "v3"
    serendipity: str = "v3"
    jcl_analysis: str = "禁用"
    anonymous: str = "开启"
    calculate_source: str = "公用"
    income: str = "无增益"
    formation: str = "无阵眼"
    random_loot_display: str = "横向"

class PersonalSettings(LiteModel):
    TABLE_NAME: ClassVar[str] = "personal_settings"
    user_id: int = 0
    roles: list["RoleData"] = []
    setting: PersonalSetting = PersonalSetting()

class Population(LiteModel):
    TABLE_NAME: ClassVar[str] = "population"
    populations: dict = {}

class PlayerEquipsCache(LiteModel):
    TABLE_NAME: ClassVar[str] = "player_equip"
    equips_data: list = []
    talents_data: list = []
    global_role_id: int = 0
    kungfu_id: int = 0
    tag: str = ""
    timestamp: int = 0

class EquipmentRatingCache(LiteModel):
    TABLE_NAME: ClassVar[str] = "equipment_rating"
    equip_hash: str = ""
    global_role_id: int = 0
    role_name: str = ""
    server_name: str = ""
    kungfu_id: int = 0
    loop_name: str = ""
    income_name: str = ""
    formation_name: str = ""
    raw_equips_data: list = []
    ratings: list = []
    timestamp: int = 0

class RequestData(LiteModel):
    TABLE_NAME: ClassVar[str] = "request_data"
    url: str = ""
    headers: dict = {}
    params: dict = {}
    response_data: str = ""
    timestamp: int = 0

class EquipmentRatingRaceEventCache(LiteModel):
    TABLE_NAME: ClassVar[str] = "equipment_rating_race_event"
    source_key: str = ""
    event_id: int = 0
    event_name: str = ""
    boss_map: list = []
    timestamp: int = 0

class EquipmentRatingRaceBossCache(LiteModel):
    TABLE_NAME: ClassVar[str] = "equipment_rating_race_boss"
    source_key: str = ""
    event_id: int = 0
    achievement_id: int = 0
    boss_name: str = ""
    records: list = []
    timestamp: int = 0

class EquipmentRatingRaceRoleCache(LiteModel):
    TABLE_NAME: ClassVar[str] = "equipment_rating_race_role"
    source_key: str = ""
    event_id: int = 0
    guid: str = ""
    resolved_achievement_ids: list = []
    results: list = []
    timestamp: int = 0

class RoleData(LiteModel):
    TABLE_NAME: ClassVar[str] = "role_data"
    bodyName: str = ""
    campName: str = ""
    forceName: str = ""
    globalRoleId: str = ""
    roleName: str = ""
    roleId: str = ""
    serverName: str = ""

    def __eq__(self, other):
        if not isinstance(other, RoleData):
            return False
        return (
            self.serverName == other.serverName and self.roleName == other.roleName and self.roleId == other.roleId
            and self.globalRoleId == other.globalRoleId
        )

    def __hash__(self):
        return hash((self.serverName, self.roleName, self.roleId, self.globalRoleId))

    def __repr__(self):
        return (
            f"RoleData(serverName={self.serverName}, "
            f"roleName={self.roleName}, roleId={self.roleId}, "
            f"globalRoleId={self.globalRoleId})"
        )

class SerendipityData(LiteModel):
    TABLE_NAME: ClassVar[str] = "serendipities"
    roleName: str = ""
    roleId: str = ""
    level: int = 0
    server: str = ""
    serendipityName: str = ""
    time: int = 0

class MemberMessage(LiteModel):
    timestamp: int = 0

class GroupMessage(LiteModel):
    TABLE_NAME: ClassVar[str] = "group_message"
    group_id: int = 0
    user_id: int = 0
    messages: list[MemberMessage] = []

class GroupMessageRecord(LiteModel):
    TABLE_NAME: ClassVar[str] = "group_message_record"
    group_id: int = 0
    user_id: int = 0
    timestamp: int = 0

class CQCRank(LiteModel):
    TABLE_NAME: ClassVar[str] = "cqc_rank"
    role_name: str = ""
    server_name: str = ""
    kungfu_id: int = 0
    damage_per_second: int = 0
    total_damage: int = 0
    health_per_second: int = 0
    total_health: int = 0

class THRRank(LiteModel):
    TABLE_NAME: ClassVar[str] = "thr_rank"
    role_name: str = ""
    server_name: str = ""
    kungfu_id: int = 0
    damage_per_second: int = 0
    total_damage: int = 0
    health_per_second: int = 0
    total_health: int = 0

class TCSRank(LiteModel):
    TABLE_NAME: ClassVar[str] = "tcs_rank"
    role_name: str = ""
    server_name: str = ""
    kungfu_id: int = 0
    damage_per_second: int = 0
    total_damage: int = 0
    health_per_second: int = 0
    total_health: int = 0

class EquipmentRatingDpsRank(LiteModel):
    TABLE_NAME: ClassVar[str] = "equipment_rating_dps_rank"
    role_name: str = ""
    server_name: str = ""
    role_id: str = ""
    global_role_id: int = 0
    kungfu_id: int = 0
    jcl_key: str = ""
    jcl_name: str = ""
    dps: int = 0
    timestamp: int = 0

class RandomAffectionRecord(LiteModel):
    TABLE_NAME: ClassVar[str] = "random_affection_record"
    user_id: int = 0
    group_id: int = 0
    target_id: int = 0
    timestamp: int = 0

class EquipReplacementLog(LiteModel):
    TABLE_NAME: ClassVar[str] = "equip_replacement_log"
    user_id: int = 0
    message: str = ""
    global_role_id: int = 0

class CommandUsage(LiteModel):
    TABLE_NAME: ClassVar[str] = "command_usage"
    command_key: str = ""
    timestamp: int = 0

class AnalyzerUsage(LiteModel):
    TABLE_NAME: ClassVar[str] = "analyzer_usage"
    prefix: str = ""
    timestamp: int = 0

class RandomImageRecord(LiteModel):
    TABLE_NAME: ClassVar[str] = "random_image_record"
    user_id: int = 0
    group_id: int = 0
    server: str = ""
    box_name: str = ""
    box_item_id: str = ""
    box_price: int = 0
    result_name: str = ""
    result_item_id: str = ""
    result_price: int = 0
    profit: int = 0
    timestamp: int = 0
