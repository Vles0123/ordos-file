"""Relational records, session checks and chain-of-custody events.

One short SQLite transaction per operation. All money in SQLite is integer fen.
Record IDs and SQL names never share the same namespace.
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

from argon2 import PasswordHasher
from fastapi import HTTPException, Request

from .config import Settings

BUSINESS = (
    "customers", "contacts", "opportunities", "followups", "contracts", "projects",
    "entries", "deliveries", "documents",
)
NAMES = {
    "customers": "客户档案", "contacts": "联系人", "opportunities": "商机",
    "followups": "跟进", "contracts": "合同", "projects": "项目",
    "entries": "票款", "deliveries": "交付", "documents": "文件", "shares": "分享",
    "users": "账号", "versions": "文件版本", "backups": "备份", "resources": "机会资料",
}
WORKFLOW = ("work_tasks", "payment_plans", "entry_allocations", "acceptance_events", "lead_paths", "workflow_requests")
TABLES = set(BUSINESS) | set(WORKFLOW) | {"users", "versions", "shares", "annotations", "audit", "uploads", "sync_refs", "intake", "intake_notes",
                          "surveys", "classifications", "resources", "resource_actions"}
LISTS = {"grant_ids", "version_ids", "keywords"}
TZ = timezone(timedelta(hours=8))
SCHEMA = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
PH = PasswordHasher(time_cost=3, memory_cost=32*1024, parallelism=2)
GENESIS = "0" * 64
COOKIE = "nexus_research13_session"
User = dict[str, str]
DB = sqlite3.Connection
Row = dict[str, Any]


def now() -> str:
    return datetime.now(TZ).isoformat(timespec="milliseconds")


def uid() -> str:
    return secrets.token_hex(16)


def canonical(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def fail(message: str, status: int = 400) -> None:
    raise HTTPException(status, message)


def denied() -> None:
    fail("当前账号无权访问或操作这项记录", 403)


def missing() -> None:
    fail("记录不存在或没有访问权限", 404)


def connect(path: Path) -> DB:
    db = sqlite3.connect(path, timeout=30, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA busy_timeout=30000")
    db.execute("PRAGMA synchronous=FULL")
    db.execute("PRAGMA trusted_schema=OFF")
    return db


@contextmanager
def transaction(path: Path, *, write: bool = True) -> Iterator[DB]:
    db = connect(path)
    try:
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def columns(row: dict | sqlite3.Row) -> Row:
    out = dict(row)
    for k in LISTS.intersection(out):
        out[k] = json.loads(out[k])
    for k, v in out.items():
        if v is None:
            out[k] = ""
    if "archived" in out:
        out["archived"] = bool(out["archived"])
    if "amount" in out:
        out["amount"] = float(Decimal(out["amount"]) / 100)
    for k in ("seq", "password_hash", "eml_sha256", "pending"):
        out.pop(k, None)
    return out


def encode(fields: Row) -> Row:
    out = fields.copy()
    for k, v in fields.items():
        if k in LISTS:
            out[k] = canonical(v)
        elif k == "amount":
            out[k] = int(Decimal(str(v)) * 100)
        elif k.endswith("_id") and v == "" and k not in ("entity_id", "last_version_id", "message_id"):
            out[k] = None
    return out


def _validate_sql_names(table: str, fields: Row) -> None:
    if table not in TABLES or any(not k.isidentifier() for k in fields):
        raise ValueError("unexpected SQL identifier")


def insert(db: DB, table: str, fields: Row, when: str = "") -> str:
    _validate_sql_names(table, fields)
    data = encode(fields)
    if table not in ("annotations", "sync_refs"):
        data.setdefault("id", uid())
    if table in BUSINESS or table in ("work_tasks", "payment_plans"):
        data.setdefault("created_at", when or now())
        data.setdefault("updated_at", data["created_at"])
    elif table in {"versions", "shares", "audit"}:
        data.setdefault("created_at", when or now())
    db.execute(f"INSERT INTO {table} ({','.join(data)}) VALUES ({','.join('?' for _ in data)})",
               list(data.values()))
    return data.get("id", "")


def update(db: DB, table: str, key: str, fields: Row, when: str = "") -> None:
    _validate_sql_names(table, fields)
    data = encode(fields)
    if table in BUSINESS or table in ("work_tasks", "payment_plans"):
        stamp = when or now()
        if not when:
            previous = raw(db, table, key)["updated_at"]
            if stamp <= previous:
                stamp = (datetime.fromisoformat(previous) + timedelta(milliseconds=1)).isoformat(timespec="milliseconds")
        data["updated_at"] = stamp
    if data:
        db.execute(f"UPDATE {table} SET {','.join(k+'=?' for k in data)} WHERE id=?",
                   [*data.values(), key])


def raw(db: DB, table: str, key: str) -> sqlite3.Row:
    _validate_sql_names(table, {})
    if not isinstance(key, str):
        fail("关联编号须为字符串")
    row = db.execute(f"SELECT * FROM {table} WHERE id=?", (key,)).fetchone()
    if row is None:
        missing()
    return row


def get(db: DB, table: str, key: str) -> Row:
    return columns(raw(db, table, key))


def may_access(user: User, customer: Row) -> bool:
    return user["role"] in ("ops", "boss") or user["id"] in (
        customer["owner_id"], *customer["grant_ids"]
    )


def require_manager(user: User) -> None:
    if user["role"] not in ("boss", "ops"):
        denied()


def require_boss(user: User) -> None:
    if user["role"] != "boss":
        denied()


def customer_for(db: DB, user: User, key: str, *, active: bool = False) -> Row:
    c = get(db, "customers", key)
    if not may_access(user, c):
        missing()
    if active and c["archived"]:
        fail("该客户已归档，请先恢复客户", 409)
    return c


def authorized(db: DB, user: User, table: str, key: str, *,
               active: bool = False, parents_active: bool = False) -> Row:
    if table == "customers":
        return customer_for(db, user, key, active=active)
    item = get(db, table, key)
    if table == "versions":
        authorized(db, user, "documents", item["document_id"], active=active or parents_active)
        return item
    customer_for(db, user, item["customer_id"], active=active or parents_active)
    if active or parents_active:
        # A signed agreement points back to its project. Traverse the parent
        # relationship only from project to agreement to avoid a cycle.
        if table == "projects" and get(db, "contracts", item["contract_id"])["archived"]:
            fail("关联合同已归档，请先恢复合同", 409)
        if item.get("project_id") and table != "contracts":
            authorized(db, user, "projects", item["project_id"], active=True)
        if item.get("opportunity_id"):
            opp = get(db, "opportunities", item["opportunity_id"])
            if opp["archived"]:
                fail("关联商机已归档，请先恢复商机", 409)
    if active and item.get("archived"):
        fail(f"{NAMES[table]}已归档，请先恢复", 409)
    return item


def audit_head(db: DB) -> str:
    row = db.execute("SELECT hash FROM audit ORDER BY seq DESC LIMIT 1").fetchone()
    return row["hash"] if row else GENESIS


def audit(db: DB, user: User | str, action: str, entity: str, key: str,
          detail: str, when: str = "") -> str:
    event = dict(id=uid(), created_at=when or now(), user_id=user if isinstance(user, str) else user["id"],
                 action=action, entity=entity, entity_id=key, detail=detail,
                 prev_hash=audit_head(db))
    event["hash"] = digest(canonical(event).encode())
    insert(db, "audit", event)
    return event["hash"]


def verify_audit(db: DB, anchor: str | None = None) -> Row:
    previous = GENESIS
    first_failure = ""
    found = False
    count = 0
    for row in db.execute("SELECT * FROM audit ORDER BY seq"):
        count += 1
        event = dict(row)
        seq = event.pop("seq")
        recorded = event.pop("hash")
        if not first_failure and (seq != count or event["prev_hash"] != previous
                                  or recorded != digest(canonical(event).encode())):
            first_failure = event["id"] or f"seq-{seq}"
        if recorded == anchor:
            found = True
        previous = recorded
    sequence = db.execute("SELECT seq FROM sqlite_sequence WHERE name='audit'").fetchone()
    if not count or not sequence or sequence[0] != count:
        first_failure = first_failure or "audit-length"
    result: Row = dict(ok=not first_failure, count=count, head=previous)
    if first_failure:
        result["failed_id"] = first_failure
    if anchor:
        result["anchor_found"] = found
        result["ok"] = result["ok"] and found
    return result


def session_cookie(request: Request) -> str:
    # Cookies are shared between ports. Keep the temporary NAS rehearsal separate.
    return "nexus_nas_rehearsal" if getattr(request.app.state, "nas_trial", False) else COOKIE


def token_hash(request: Request) -> str:
    return digest(request.cookies.get(session_cookie(request), "").encode())


def session_user(db: DB, request: Request) -> User:
    user = db.execute(
        "SELECT u.id,u.username,u.name,u.role FROM users u JOIN sessions s "
        "ON s.user_id=u.id WHERE s.token=? AND s.expires_at>?",
        (token_hash(request), int(time.time())),
    ).fetchone()
    if not user:
        fail("登录已过期，请重新登录", 401)
    return dict(user)


@contextmanager
def workspace(request: Request, *, write: bool = False, boss: bool = False,
              manager: bool = False) -> Iterator[tuple[DB, User]]:
    with transaction(request.app.state.cfg.db, write=write) as db:
        user = session_user(db, request)
        if boss:
            require_boss(user)
        if manager:
            require_manager(user)
        yield db, user


def initialize(cfg: Settings) -> None:
    cfg.initialize()
    db = connect(cfg.db)
    try:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript(SCHEMA)
    finally:
        db.close()
    with transaction(cfg.db) as db:
        current = db.execute("SELECT value FROM meta WHERE key='mode'").fetchone()
        mode = "demo" if cfg.demo else "production"
        if current:
            if current["value"] != mode:
                raise RuntimeError("演示和正式环境须使用不同数据目录，请更改 NEXUS_DATA_DIR")
            return
        users = [("boss", "苏和", "Boss@2026"), ("sales", "李娜", "Sales@2026"), ("ops", "陈晨", "Ops@2026")]
        if not cfg.demo:
            labels = {"boss": "负责人", "sales": "销售", "ops": "综合管理"}
            users = [
                (role, os.environ.get(f"NEXUS_{role.upper()}_NAME", "").strip() or labels[role],
                 os.environ.get(f"NEXUS_{role.upper()}_PASSWORD", ""))
                for role, _, _ in users
            ]
            if any(len(name) > 40 or not name.isprintable() for _, name, _ in users):
                raise RuntimeError("正式工作区的账号显示名应为不超过 40 字的可显示文本")
            if any(len(p.strip()) < 12 or len(p) > 256 for _, _, p in users) or len({p for _, _, p in users}) != 3:
                raise RuntimeError("正式初始化需设置三个不同的 12–256 位口令，请检查 NEXUS_BOSS_PASSWORD、"
                                   "NEXUS_SALES_PASSWORD 和 NEXUS_OPS_PASSWORD")
        db.execute("INSERT INTO meta VALUES ('mode',?)", (mode,))
        db.execute("INSERT INTO meta VALUES ('schema','1')")
        for role, name, password in users:
            insert(db, "users", dict(id=role, username=role, role=role, name=name,
                                     password_hash=PH.hash(password)))
        if cfg.demo:
            from .seed import seed
            seed(db, cfg)
        audit(db, "boss", "初始化", "system", "", "已建立演示工作区" if cfg.demo else "已建立正式工作区")
