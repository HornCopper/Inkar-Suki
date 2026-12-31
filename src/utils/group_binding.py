"""官方群验证码与共用待审列表；归并由身份数据库事务完成。"""

import re
import secrets
import sqlite3
import string
import time
from functools import cache

from src.utils.identity import IdentityStore, get_identity_store

CODE_TTL = 3600
REQUEST_SELECT = (
    "SELECT r.*, (EXISTS(SELECT 1 FROM identity_bindings b WHERE b.scope = 'group' "
    "AND b.target_id = r.target AND b.source_id != r.source) OR EXISTS(SELECT 1 FROM group_binding_requests p "
    "WHERE p.status = 'pending' AND p.target = r.target AND p.source != r.source)) AS target_conflict, "
    "EXISTS(SELECT 1 FROM identity_bindings b WHERE b.scope = 'group' AND b.source_id = r.source "
    "AND b.target_id = r.target) AS already_matched, g.app_id, g.openid AS group_openid, "
    "u.openid AS member_openid FROM group_binding_requests r "
    "LEFT JOIN identities g ON g.id = r.source AND g.scope = 'group' "
    "LEFT JOIN identities u ON u.id = r.requester AND u.app_id = g.app_id AND u.scope = 'member:' || g.openid "
)


class GroupBindings:
    def __init__(self, identities: IdentityStore):
        self.identities = identities
        with identities.connect() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS group_binding_verifications (
                    source INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, target INTEGER NOT NULL,
                    app_id TEXT NOT NULL, expires INTEGER NOT NULL, request_id INTEGER, requester INTEGER
                );
                CREATE TABLE IF NOT EXISTS group_binding_requests (
                    id INTEGER PRIMARY KEY, applicant INTEGER NOT NULL, user_group INTEGER NOT NULL,
                    bot_id TEXT NOT NULL, status TEXT NOT NULL, source INTEGER NOT NULL, target INTEGER NOT NULL,
                    operator INTEGER, next_delivery INTEGER NOT NULL DEFAULT 0, requester INTEGER
                );
                CREATE INDEX IF NOT EXISTS group_binding_delivery ON group_binding_requests(next_delivery)
                    WHERE next_delivery >= 0;
                CREATE TABLE IF NOT EXISTS group_binding_migrations (name TEXT PRIMARY KEY);
            """)
            conn.execute("BEGIN IMMEDIATE")
            for table in ("group_binding_verifications", "group_binding_requests"):
                columns = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
                if "requester" not in columns:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN requester INTEGER")
            if not conn.execute("SELECT 1 FROM group_binding_migrations WHERE name = 'legacy_requests'").fetchone():
                tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
                if "group_requests" in tables:
                    # 保留原编号、审核状态和通知状态；旧表不删除。
                    conn.execute(
                        "INSERT INTO group_binding_requests(id,applicant,user_group,bot_id,status,source,target,operator,"
                        "next_delivery) SELECT id,applicant,user_group,bot_id,status,source,target,operator,"
                        "next_delivery FROM group_requests WHERE user_group > 0 AND source IS NOT NULL "
                        "AND target IS NOT NULL AND status IN ('pending','approved','rejected')",
                    )
                if "group_binding_codes" in tables:
                    conn.execute(
                        "INSERT INTO group_binding_verifications(source,code,target,app_id,expires,request_id) "
                        "SELECT source,code,target,app_id,expires,request_id FROM group_binding_codes",
                    )
                conn.execute("INSERT INTO group_binding_migrations VALUES ('legacy_requests')")

    def set_group(self, source: int, target: str, app_id: str, requester: int | None = None) -> str:
        """任何未绑定的官方群均可设置；生成验证码不会创建候选。"""
        if not re.fullmatch(r"[1-9][0-9]{0,18}", target) or int(target) >= 2**63:
            raise ValueError("请输入有效的真实群号。")
        with self.identities.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            group = conn.execute("SELECT openid FROM identities WHERE id = ? AND scope = 'group' AND app_id = ?",
                                 (source, app_id)).fetchone()
            if not group:
                raise ValueError("请在待绑定的官方群内设置。")
            if requester is not None and not conn.execute(
                "SELECT 1 FROM identities WHERE id = ? AND app_id = ? AND scope = ?",
                (requester, app_id, f"member:{group[0]}"),
            ).fetchone():
                raise ValueError("找不到本群对应的申请人身份，请在原群重新设置。")
            self._require_unbound(conn, source, int(target))
            alphabet = string.ascii_uppercase + string.digits
            while True:
                code = "".join(secrets.choice(alphabet) for _ in range(6))
                if (any(char in string.ascii_uppercase for char in code) and any(char in string.digits for char in code)
                        and not conn.execute("SELECT 1 FROM group_binding_verifications WHERE code = ?", (code,)).fetchone()):
                    break
            conn.execute(
                "INSERT INTO group_binding_verifications(source,code,target,app_id,expires,requester) VALUES (?,?,?,?,?,?) "
                "ON CONFLICT(source) DO UPDATE SET code = excluded.code, target = excluded.target, "
                "app_id = excluded.app_id, expires = excluded.expires, request_id = NULL, requester = excluded.requester",
                (source, code, int(target), app_id, int(time.time()) + CODE_TTL, requester),
            )
            return code

    def submit_code(self, applicant: int, user_group: int, bot_id: str, code: str, bot_groups: tuple[int, ...]) -> int:
        if applicant <= 0:
            raise ValueError("仅支持通过 OneBot 端提交，请使用真实 QQ 账号。")
        if user_group <= 0 or user_group not in bot_groups:
            raise ValueError("请在 bot_basic.bot_group 指定的群聊提交验证码。")
        if not re.fullmatch(r"[A-Z0-9]{6}", code):
            raise ValueError("验证码应为六位大写字母和数字。")
        with self.identities.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT source, target, request_id, requester FROM group_binding_verifications "
                               "WHERE code = ? AND expires > ?", (code, int(time.time()))).fetchone()
            if row is None:
                raise ValueError("验证码无效或已过期，请在原群重新发送「设置群绑定 <真实群号>」。")
            source, target, used, requester = row
            if used is not None:
                raise ValueError(f"验证码已使用，对应申请 #{used}，请勿重复提交。")
            self._require_unbound(conn, source, target)
            cursor = conn.execute(
                "INSERT INTO group_binding_requests(applicant,user_group,bot_id,status,source,target,requester) "
                "VALUES (?,?,?,'pending',?,?,?)", (applicant, user_group, bot_id, source, target, requester),
            )
            number = cursor.lastrowid
            assert number is not None
            conn.execute("UPDATE group_binding_verifications SET request_id = ? WHERE source = ?", (number, source))
            return number

    @staticmethod
    def _require_unbound(conn, source: int, target: int) -> None:
        bound = conn.execute("SELECT target_id FROM identity_bindings WHERE scope = 'group' AND source_id = ?",
                             (source,)).fetchone()
        if bound:
            raise ValueError(f"本群已绑定真实群号 {bound[0]}，无需重复提交，也不能直接改绑。")
        pending = conn.execute("SELECT id, target FROM group_binding_requests WHERE source = ? AND status = 'pending'",
                               (source,)).fetchone()
        if pending:
            raise ValueError(f"本群已有待审核申请 #{pending[0]}，目标群号 {pending[1]}，请联系管理员处理。")
        if conn.execute("SELECT 1 FROM identity_bindings WHERE scope = 'group' AND target_id = ? AND source_id != ?",
                        (target, source)).fetchone():
            raise ValueError(f"目标群号 {target} 已绑定其他官方群，不能重复绑定。")
        if conn.execute("SELECT 1 FROM group_binding_requests WHERE target = ? AND source != ? AND status = 'pending'",
                        (target, source)).fetchone():
            raise ValueError(f"目标群号 {target} 已有其他待审核申请，请联系管理员处理。")

    def pending(self) -> list[dict]:
        with self.identities.connect() as conn:
            conn.row_factory = sqlite3.Row
            return [dict(row) for row in conn.execute(REQUEST_SELECT + "WHERE r.status = 'pending' ORDER BY r.id")]

    def reject(self, number: int, operator: int) -> tuple[int, int] | None:
        with self.identities.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            mapping = conn.execute("SELECT source, target FROM group_binding_requests WHERE id = ? AND status = 'pending'",
                                   (number,)).fetchone()
            if mapping is not None:
                conn.execute("UPDATE group_binding_requests SET status = 'rejected', operator = ?, "
                             "next_delivery = 0 WHERE id = ? AND status = 'pending'", (operator, number))
            return mapping

    def claim_notice(self, bot_id: str, bot_groups: tuple[int, ...]):
        if not bot_groups:
            return None
        placeholders = ",".join("?" for _ in bot_groups)
        return self._claim_delivery(
            f"r.status = 'pending' AND r.bot_id = ? AND r.user_group IN ({placeholders})", (bot_id, *bot_groups),
        )

    def claim_result_notice(self, app_id: str):
        return self._claim_delivery(
            "r.status IN ('approved', 'rejected') AND g.app_id = ? "
            "AND NOT EXISTS (SELECT 1 FROM qq_group_delivery d WHERE d.app_id = g.app_id "
            "AND d.openid = g.openid AND (d.joined = 0 OR d.allowed = 0))", (app_id,),
        )

    def _claim_delivery(self, condition: str, params: tuple[str | int, ...]) -> sqlite3.Row | None:
        now = int(time.time())
        query = REQUEST_SELECT + (
            f"WHERE {condition} AND r.next_delivery BETWEEN 0 AND ? ORDER BY r.next_delivery, r.id LIMIT 1"
        )
        values = (*params, now)
        with self.identities.connect() as conn:
            conn.row_factory = sqlite3.Row
            # 轮询大多没有待发通知。只有找到候选时才申请写锁，并在锁内重新读取候选。
            if conn.execute(query, values).fetchone() is None:
                return None
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(query, values).fetchone()
            if row:
                conn.execute("UPDATE group_binding_requests SET next_delivery = ? WHERE id = ?", (now + 120, row["id"]))
            return row

    def delivered(self, number: int, status: str):
        with self.identities.connect() as conn:
            conn.execute("UPDATE group_binding_requests SET next_delivery = -1 WHERE id = ? AND status = ?",
                         (number, status))

    def defer_denied_result_notice(self, number: int, status: str) -> None:
        retry_at = int(time.time()) + 3600
        with self.identities.connect() as conn:
            conn.execute("UPDATE group_binding_requests SET next_delivery = ? WHERE id = ? AND status = ? "
                         "AND next_delivery BETWEEN 0 AND ?", (retry_at, number, status, retry_at))


@cache
def group_bindings() -> GroupBindings:
    return GroupBindings(get_identity_store())
