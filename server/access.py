"""Session management and the access-filtered single-workspace read model."""
from __future__ import annotations

import secrets
import threading
import time
from collections import deque

from argon2.exceptions import VerificationError
from fastapi import APIRouter, Request, Response

from .business import text
from .config import MIB
from .library import visible_customers
from .store import (
    BUSINESS,
    PH,
    audit,
    columns,
    digest,
    fail,
    raw,
    session_cookie,
    token_hash,
    transaction,
    update,
    workspace,
)

router = APIRouter(prefix="/api")


class LoginLimiter:
    """Short per-origin throttling appropriate to a single-process intranet server."""
    def __init__(self):
        self.attempts: dict[str, deque[float]] = {}
        self.lock = threading.Lock()

    def start(self, address: str) -> None:
        now = time.monotonic()
        with self.lock:
            if len(self.attempts) > 4096:
                self.attempts = {k: q for k, q in self.attempts.items() if q and q[-1] > now - 60}
            attempts = self.attempts.setdefault(address, deque())
            while attempts and attempts[0] < now - 60:
                attempts.popleft()
            if len(attempts) >= 10:
                fail("登录尝试过多，请稍后重试", 429)
            attempts.append(now)

    def success(self, address: str) -> None:
        with self.lock:
            self.attempts.pop(address, None)


def password_value(data: dict, key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value or len(value) > 256:
        fail("请填写有效的账号密码")
    try:
        value.encode("utf-8")
    except UnicodeError:
        fail("密码格式无效")
    return value


def matches(stored: str, password: str) -> bool:
    try:
        return PH.verify(stored, password)
    except VerificationError:
        return False


@router.post("/login")
def login(request: Request, response: Response, data: dict):
    cfg = request.app.state.cfg
    address = request.client.host if request.client else "local"
    limiter = request.app.state.limiter
    limiter.start(address)
    username = text(data, "username", True, 80)
    password = password_value(data, "password")
    with transaction(cfg.db, write=False) as db:
        row = db.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
        stored = row["password_hash"] if row else raw(db, "users", "boss")["password_hash"]
    if not matches(stored, password) or not row:
        fail("账号或密码错误", 401)
    token = secrets.token_urlsafe(36)
    user = columns(row)
    lifetime = cfg.session_hours * 3600
    with transaction(cfg.db) as db:
        if raw(db, "users", user["id"])["password_hash"] != stored:
            fail("密码已变更，请重新登录", 401)
        now = int(time.time())
        db.execute("DELETE FROM sessions WHERE expires_at<=? OR token=?", (now, token_hash(request)))
        db.execute("INSERT INTO sessions VALUES (?,?,?)", (digest(token.encode()), user["id"], now + lifetime))
        audit(db, user, "登录", "users", user["id"], user["name"])
    limiter.success(address)
    response.set_cookie(session_cookie(request), token, max_age=lifetime, httponly=True, secure=cfg.cookie_secure, samesite="strict")
    return {"user": user}


@router.post("/logout")
def logout(request: Request, response: Response):
    with transaction(request.app.state.cfg.db) as db:
        db.execute("DELETE FROM sessions WHERE token=?", (token_hash(request),))
    response.delete_cookie(session_cookie(request), httponly=True, secure=request.app.state.cfg.cookie_secure, samesite="strict")
    return {}


@router.post("/password")
def password(request: Request, data: dict):
    old, new = password_value(data, "current_password"), password_value(data, "new_password")
    if len(new.strip()) < 10 or old == new:
        fail("新密码至少 10 个字符且需区别于当前密码")
    with workspace(request) as (db, user):
        stored = raw(db, "users", user["id"])["password_hash"]
    if not matches(stored, old):
        fail("当前密码不正确", 403)
    new_hash = PH.hash(new)
    with workspace(request, write=True) as (db, user):
        if raw(db, "users", user["id"])["password_hash"] != stored:
            fail("密码已被修改，请重新登录", 409)
        update(db, "users", user["id"], {"password_hash": new_hash})
        db.execute("DELETE FROM sessions WHERE user_id=? AND token<>?", (user["id"], token_hash(request)))
        audit(db, user, "修改密码", "users", user["id"], "已撤销该账号其他登录会话")
        return {"id": user["id"]}


@router.get("/state")
def state(request: Request):
    cfg = request.app.state.cfg
    with workspace(request) as (db, user):
        customers = visible_customers(db, user)
        cids = {item["id"] for item in customers}
        data = dict(user=user, customers=customers, config=dict(
            demo=cfg.demo, mail_mode=cfg.mail_mode, cc_email=cfg.archive_email,
            max_file_mb=cfg.max_file_bytes // MIB, ai_enabled=cfg.ai_enabled,
        ))
        data["users"] = [dict(r) for r in db.execute("SELECT id,username,name,role FROM users ORDER BY rowid")]
        if user["role"] == "boss":
            data["config"]["nas_api"] = True
        if cfg.demo and getattr(request.app.state, "nas_trial", False):
            data["config"]["nas_trial"] = True
        for table in BUSINESS[1:]:
            data[table] = [columns(r) for r in db.execute(
                f"SELECT * FROM {table} ORDER BY updated_at DESC,rowid DESC"
            ) if r["customer_id"] in cids]
        docs = {d["id"] for d in data["documents"]}
        data["versions"] = [columns(v) for v in db.execute(
            "SELECT v.*,a.engine,a.summary,a.keywords FROM versions v "
            "JOIN annotations a ON a.version_id=v.id ORDER BY v.created_at DESC,v.version DESC"
        ) if v["document_id"] in docs]
        vids = {v["id"] for v in data["versions"]}
        data["shares"] = [columns(s) for s in db.execute(
            "SELECT * FROM shares WHERE sender_id=? OR user_id=? ORDER BY created_at DESC",
            (user["id"], user["id"]),
        ) if s["version_id"] in vids]
        data["audit"] = [columns(r) for r in db.execute(
            "SELECT * FROM audit ORDER BY seq DESC"
        )] if user["role"] == "boss" else []
        from . import research, radar, workflow
        data.update(workflow.read_state(db, data, cids))
        data.update(research.read_state(db,customers))
        data["radar"] = radar.highlights(db,user,customers,data["profiles"])
        return data
