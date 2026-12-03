"""群授权申请和通知保存在官方身份库中，批准时与身份归并一起提交。"""

import re
import secrets
import sqlite3
import time
from functools import cache

from src.utils.identity import IdentityStore, get_identity_store

FORM_PATH = "/group-authorization"
FORM_TTL = 3600


class GroupRequests:
    def __init__(self, identities: IdentityStore):
        self.identities = identities
        with identities.connect() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS group_request_proofs (
                    source INTEGER PRIMARY KEY, code TEXT NOT NULL, expires INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS group_requests (
                    id INTEGER PRIMARY KEY, applicant INTEGER NOT NULL, user_group INTEGER NOT NULL,
                    review_group INTEGER NOT NULL, bot_id TEXT NOT NULL, status TEXT NOT NULL,
                    expires INTEGER NOT NULL, source INTEGER, target INTEGER, operator INTEGER,
                    next_delivery INTEGER NOT NULL DEFAULT -1, warned_shared INTEGER NOT NULL DEFAULT 0
                );
                CREATE UNIQUE INDEX IF NOT EXISTS group_request_form ON group_requests(applicant, user_group, review_group)
                    WHERE status IN ('open', 'draft');
                CREATE INDEX IF NOT EXISTS group_request_delivery ON group_requests(next_delivery)
                    WHERE next_delivery >= 0;
            """)
            conn.execute("BEGIN IMMEDIATE")
            if "form_token" not in {row[1] for row in conn.execute("PRAGMA table_info(group_requests)")}:
                conn.execute("ALTER TABLE group_requests ADD COLUMN form_token TEXT")
            conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS group_request_token ON group_requests(form_token) "
                         "WHERE form_token IS NOT NULL")

    def proof(self, source: int) -> str:
        now = int(time.time())
        with self.identities.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT code FROM group_request_proofs WHERE source = ? AND expires > ?",
                               (source, now)).fetchone()
            if row:
                return row[0]
            code = secrets.token_urlsafe(16)
            conn.execute("INSERT OR REPLACE INTO group_request_proofs VALUES (?, ?, ?)", (source, code, now + FORM_TTL))
            return code

    def open_form(self, applicant: int, user_group: int, review_group: int, bot_id: str, reset: bool = False,
                  scoped_link: bool = False) -> str:
        now = int(time.time())
        with self.identities.connect() as conn:
            conn.execute("DELETE FROM group_requests WHERE status IN ('open','draft') AND expires <= ?", (now,))
            if reset:
                conn.execute("DELETE FROM group_requests WHERE applicant = ? AND user_group = ? AND review_group = ? "
                             "AND status IN ('open','draft')", (applicant, user_group, review_group))
            conn.execute("INSERT OR IGNORE INTO group_requests(applicant,user_group,review_group,bot_id,status,expires) "
                         "VALUES (?,?,?,?,'open',?)", (applicant, user_group, review_group, bot_id, now + FORM_TTL))
            if not scoped_link:
                return ""
            number, token = conn.execute(
                "SELECT id, form_token FROM group_requests WHERE applicant = ? AND user_group = ? AND review_group = ? "
                "AND status IN ('open','draft')", (applicant, user_group, review_group),
            ).fetchone()
            if not token:
                token = secrets.token_urlsafe(24)
                conn.execute("UPDATE group_requests SET form_token = ? WHERE id = ?", (token, number))
            return token

    def fill(self, applicant: str, info: str, target: str, user_groups: tuple[int, ...], review_group: int,
             token: str = ""):
        if not token and len(user_groups) != 1:
            raise ValueError("请在发起申请的用户群发送「授权申请」，打开返回的完整链接。")
        if not all(re.fullmatch(r"[1-9][0-9]{0,18}", value) and int(value) < 2**63 for value in (applicant, target)):
            raise ValueError("请检查申请 QQ 和目标群号。")
        ids = re.findall(r"^群聊 ID[：:][ \t]*(-[1-9][0-9]{0,18})[ \t]*$", info.replace("\r", ""), re.M)
        codes = re.findall(r"^申请码[：:][ \t]*([\w-]+)[ \t]*$", info.replace("\r", ""), re.M)
        if len(ids) != 1 or len(codes) != 1 or int(ids[0]) < -(2**63):
            raise ValueError("请重新获取并完整粘贴原群的官号信息。")
        source, now = int(ids[0]), int(time.time())
        with self.identities.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if not conn.execute("SELECT 1 FROM group_request_proofs WHERE source = ? AND code = ? AND expires > ?",
                                (source, codes[0], now)).fetchone():
                raise ValueError("官号信息已失效，请在原群重新获取。")
            if conn.execute("SELECT 1 FROM identity_bindings WHERE scope = 'group' AND source_id = ?", (source,)).fetchone():
                raise ValueError("请在原群重新获取官号信息，确认注册状态。")
            column, key = ("form_token", token) if token else ("user_group", user_groups[0])
            row = conn.execute("SELECT id, status, source, target, user_group FROM group_requests WHERE applicant = ? "
                               f"AND {column} = ? AND review_group = ? AND status IN ('open','draft') AND expires > ?",
                               (int(applicant), key, review_group, now)).fetchone()
            if not row or row[4] not in user_groups:
                raise ValueError("请核对申请人 QQ，或到发起申请的用户群重新领取链接。")
            if row[1] == "draft" and row[2:4] != (source, int(target)):
                raise ValueError("已有其他待确认资料。请回用户群发送「授权申请 重填」，再重新填写。")
            conn.execute("UPDATE group_requests SET status = 'draft', source = ?, target = ? WHERE id = ?",
                         (source, int(target), row[0]))

    def submit(self, applicant: int, user_group: int, review_group: int, bot_id: str) -> bool:
        with self.identities.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            # 再次领链接、填入同一份资料时，沿用该申请人已经送审的记录。
            conn.execute("DELETE FROM group_requests AS d WHERE d.applicant = ? AND d.user_group = ? "
                         "AND d.review_group = ? AND d.status = 'draft' AND EXISTS (SELECT 1 FROM group_requests p "
                         "WHERE p.applicant = d.applicant AND p.user_group = d.user_group AND p.review_group = d.review_group "
                         "AND p.status = 'pending' AND p.source = d.source AND p.target = d.target)",
                         (applicant, user_group, review_group))
            changed = conn.execute(
                "UPDATE group_requests SET status = 'pending', next_delivery = 0, bot_id = ? WHERE applicant = ? "
                "AND user_group = ? AND review_group = ? AND status = 'draft' AND expires > ?",
                (bot_id, applicant, user_group, review_group, int(time.time())),
            ).rowcount
            return bool(changed or conn.execute(
                "SELECT 1 FROM group_requests WHERE applicant = ? AND user_group = ? AND review_group = ? AND status = 'pending'",
                (applicant, user_group, review_group),
            ).fetchone())

    def reject(self, number: int, operator: int, review_group: int) -> bool:
        with self.identities.connect() as conn:
            return bool(conn.execute("UPDATE group_requests SET status = 'rejected', operator = ?, next_delivery = -1 "
                                     "WHERE id = ? AND review_group = ? AND status = 'pending'",
                                     (operator, number, review_group)).rowcount)

    def claim_notice(self, bot_id: str, user_groups: tuple[int, ...], review_group: int):
        now = int(time.time())
        placeholders = ",".join("?" for _ in user_groups)
        with self.identities.connect() as conn:
            conn.row_factory = sqlite3.Row
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT r.*, EXISTS(SELECT 1 FROM identity_bindings b WHERE b.scope = 'group' AND b.target_id = r.target "
                "AND b.source_id != r.source) AS shared, EXISTS(SELECT 1 FROM identity_bindings b WHERE b.scope = 'group' "
                "AND b.source_id = r.source AND b.target_id = r.target) AS already_matched "
                f"FROM group_requests r WHERE bot_id = ? AND user_group IN ({placeholders}) "
                "AND review_group = ? AND next_delivery BETWEEN 0 AND ? ORDER BY next_delivery, id LIMIT 1",
                (bot_id, *user_groups, review_group, now),
            ).fetchone()
            if row:
                conn.execute("UPDATE group_requests SET next_delivery = ? WHERE id = ?", (now + 120, row["id"]))
            return row

    def delivered(self, number: int, status: str, shared: bool):
        with self.identities.connect() as conn:
            conn.execute("UPDATE group_requests SET next_delivery = -1, warned_shared = ? WHERE id = ? AND status = ?",
                         (shared, number, status))


@cache
def group_requests() -> GroupRequests:
    return GroupRequests(get_identity_store())
