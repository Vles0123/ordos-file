"""Signed, opt-in, inbound-only Feishu gateway. No app credentials in the web process."""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import io
import json
import os
import re
import time
from datetime import datetime

from fastapi import APIRouter, Request
from starlette.concurrency import run_in_threadpool

from . import intake_cloud
from .config import MIB, Settings
from .intake import (MAX_BYTES, annotate, can_review, confirm, defer, inspect_input, lookup,
                     fetch, match_key, place, reader_enabled, review_text)
from .intake_match import KIND, catalog, suggest
from .objects import require_verified, safe_name, temporary, write_file
from .store import (DB, Row, User, audit, authorized, canonical, columns, digest, fail, get, transaction)

router = APIRouter(prefix="/api/intake")
PAIR = "请直接回复对应的附件，或在收件助手核对。"
EXPIRED = "确认已过期或信息已变化，请在收件助手重新核对。"
COMMAND = re.compile(r"(确认归档|暂不归档) ([a-f0-9]{10})")


def forbidden() -> None:
    fail("连接器未启用或来源不在允许范围内", 403)


def _key() -> bytes:
    key = os.getenv("NEXUS_FEISHU_SECRET", "").encode()
    if len(key) < 32:
        forbidden()
    return key


def field(value: object, optional: bool = False) -> str:
    if not isinstance(value, str) or not value and not optional or len(value) > 240 or any(
            c.isspace() or not c.isprintable() for c in value):
        fail("飞书消息字段格式错误")
    return value


def policy(data: Row, cfg: Settings) -> tuple[str, Row, bool]:
    """The trusted process supplies external IDs. Only the server maps them to a user and project."""
    try:
        r = json.loads(os.environ.get("NEXUS_FEISHU_BINDINGS", ""))
        if (not isinstance(r, dict) or r.get("tenant") != data["tenant"] or
                (cfg.demo and r.get("allow_demo") is not True)):
            forbidden()
        actor = r["users"][data["sender"]]
        if actor not in ("ops", "sales", "boss"):
            forbidden()
        label, locked = "飞书私聊", ""
        if data["mode"] == "direct":
            if (data["chat"] in r.get("groups", {}) or not isinstance(r.get("direct_users"), list)
                    or data["sender"] not in r["direct_users"]):
                forbidden()
            if "direct_chats" in r and r["direct_chats"].get(data["sender"]) != data["chat"]:
                forbidden()
            source = "feishu_dm"
        elif data["mode"] == "group":
            rule = r["groups"][data["chat"]]
            if (rule["mode"] not in ("mention", "auto") or not isinstance(rule["users"], list)
                    or data["sender"] not in rule["users"] or
                    (rule["mode"] == "mention" and not data["mentioned"])):
                forbidden()
            locked = field(rule["project"])
            label = review_text(rule, "label", 80) or "飞书项目群"
            source = "feishu_group"
        else:
            forbidden()
    except (KeyError, TypeError, ValueError, AttributeError, RecursionError):
        forbidden()
    return actor, dict(source=source, identity_hash=match_key(source, data["tenant"], data["sender"],
                  data["chat"], actor), source_name=label, message_id=data["id"], part=data["part"],
                  sent_at=data["sent_at"], message_text=data["text"], locked_project_id=locked), (
                  source == "feishu_dm" and r.get("confirm_private") is True)


def user_for(db: DB, actor: str, event: Row) -> User:
    user = get(db, "users", actor)
    if event["locked_project_id"]:
        authorized(db, user, "projects", event["locked_project_id"], active=True)
    return user


def challenge(item: Row, proposal: Row) -> str:
    """A short-lived confirmation is bound to this user's attachment and current evidence."""
    if not proposal["project_id"] or proposal["kind"] not in ("invoice", "delivery") or proposal["warnings"]:
        return ""
    if proposal["difference"] or proposal["same"]:
        return ""
    if not re.search(r"[A-Za-z0-9]{3}$", proposal["contract"]):
        return ""
    if not item["message_text"] and not item["notes"]:
        return ""
    payload = [item["identity_hash"], item["id"], item["revision"], item["sha256"],
               proposal["kind"], proposal["project_id"], proposal["contract"], proposal["entry"]]
    return hmac.new(_key(), b"receipt-v1." + canonical(payload).encode(), "sha256").hexdigest()[:10]


def response(db: DB, user: User, item: Row, allowed: bool, *, duplicate: bool = False) -> Row:
    if not can_review(db, user, item):
        forbidden()
    reply = ""
    if not duplicate and item["source"] == "feishu_dm":
        if item["status"] == "archived":
            reply = "原件已归档，未改动台账。"
        elif item["status"] == "dismissed":
            reply = "已暂存，不会归入项目。"
        else:
            p = suggest(db, user, item)
            code = challenge(item, p) if allowed else ""
            if code:
                reply = (f'建议将{KIND[p["kind"]]}存到合同尾号 {p["contract"][-3:]} 的项目。请核对原件，'
                         f'10 分钟内回复“确认归档 {code}”或“暂不归档 {code}”。仅存文件，不改账。')
            elif allowed and p["entry"] and not p["entry"]["match"]:
                reply = "票号已登记，金额未能核对一致。请在收件助手查看原件，台账未改动。"
            elif allowed and p["difference"] and p["entry"] and p["entry"]["match"] and not p["warnings"]:
                reply = "票号和金额与台账相符，关联的交付清单已有变化。请在收件助手核对两版差异，台账未改动。"
            elif allowed and p["same"] and not p["warnings"]:
                reply = "该项目已有相同文件。请在收件助手核对，确认后可复用原件。"
            elif not p["project_id"] and not p["conflict"]:
                reply = "已收到材料。请补充公司名称和材料类型，或在收件助手核对。"
            else:
                reply = "已收到材料。请在收件助手核对归属后再归档。"
    return dict(id=item["id"], status=item["status"], duplicate=duplicate, reply=reply)


def ignored(event: Row, reply: str = "") -> Row:
    return dict(status="ignored", id="", duplicate=False, reply=reply if event["source"] == "feishu_dm" else "")


def handle_note(db: DB, cfg: Settings, user: User, event: Row, data: Row, allowed: bool) -> Row:
    caption, ident = data["text"], event["identity_hash"]
    seen = db.execute("SELECT intake_id,outcome FROM intake_commands WHERE identity_hash=? AND message_id=?",
                      (ident, data["id"])).fetchone()
    if seen:
        if not can_review(db, user, get(db, "intake", seen[0])):
            forbidden()
        return dict(id=seen[0], status=seen[1], duplicate=True, reply="")
    old = db.execute("SELECT i.* FROM intake_notes n JOIN intake i ON n.intake_id=i.id "
                     "WHERE n.identity_hash=? AND n.message_id=?", (ident, data["id"])).fetchone()
    if old:
        return response(db, user, columns(old), allowed, duplicate=True)
    cmd = COMMAND.fullmatch(caption)
    if cmd:
        if not allowed:
            return ignored(event)
        for r in db.execute("""SELECT * FROM intake WHERE identity_hash=? AND status='pending'
                              AND source='feishu_dm' ORDER BY updated_at DESC LIMIT 30""", (ident,)):
            item = columns(r)
            if not can_review(db, user, item):
                continue
            age = time.time() - datetime.fromisoformat(item["updated_at"]).timestamp()
            if not 0 <= age <= 600 or data["sent_at"] < item["sent_at"]:
                continue
            p = suggest(db, user, item)
            if not hmac.compare_digest(cmd[2], challenge(item, p)):
                continue
            if cmd[1] == "确认归档":
                confirm(db, cfg, user, item, dict(revision=item["revision"], kind=p["kind"], project_id=p["project_id"]))
            else:
                defer(db, user, item)
            processed = get(db, "intake", item["id"])
            # Keep the receipt identity, never the confirmation code or the message text.
            db.execute("INSERT INTO intake_commands VALUES(?,?,?,?)",
                       (ident, data["id"], item["id"], processed["status"]))
            return response(db, user, processed, allowed)
        return ignored(event, EXPIRED)
    if not caption or caption.startswith(("确认归档", "暂不归档")):
        return ignored(event)
    if not re.search(r"客户|供应商|采购|收货|付款|开票|发票|票据|合同|协议|交付|出库|入库|项目|商机|订单|回单|凭证|"
                     r"收据|回款|收款|退款|对账|结算|验收|运单|磅单|报价|账单|交货|签收|收件|归档|公司|送货|装车|卸车|到货|牧业|"
                     r"农牧|牧场|草业|饲草|[a-zA-Z]+-\d+|contract|invoice|receipt|payment|project|delivery", caption, re.I):
        return ignored(event)
    if data["reply_to"]:
        q = db.execute("""SELECT * FROM intake WHERE identity_hash=? AND message_id=? AND status='pending'
            AND sent_at BETWEEN ? AND ? ORDER BY sent_at DESC LIMIT 2""",
                       (ident, data["reply_to"], data["sent_at"] - 86400, data["sent_at"]))
    else:
        if data["mode"] != "direct" or not re.search(
                r"票|合同|客户|公司|项目|交[货付]|送货|牧业|农牧|牧场|草业|饲草|收货|签收|装车|到货|卸车|[a-zA-Z]+-\d+", caption):
            return ignored(event)
        q = db.execute("""SELECT * FROM intake WHERE identity_hash=? AND status='pending'
             AND sent_at BETWEEN ? AND ? ORDER BY sent_at DESC LIMIT 2""",
                       (ident, data["sent_at"] - 300, data["sent_at"]))
    hits = list(q)
    if len(hits) != 1:
        return ignored(event, PAIR)
    item = columns(hits[0])
    if item["locked_project_id"] != event["locked_project_id"] or not can_review(db, user, item):
        forbidden()
    return response(db, user, annotate(db, user, item, caption, data["id"]), allowed)


def strict_object(pairs: list[tuple]) -> dict:
    result = dict(pairs)
    if len(pairs) != len(result):
        raise ValueError("duplicate key")
    return result


def _review_receipt(cfg: Settings, data: Row, actor: str, event: Row, allowed: bool, result: Row) -> Row:
    """Enhance only eligible, fixed notices. A submitted attachment is already committed.
    Groups have no outbound reply. No AI call sits between a challenge and its confirmation.
    """
    if (result["status"] != "pending" or result["duplicate"] or not allowed or
            event["source"] != "feishu_dm" or not result["reply"].startswith(
                ("票号和金额与台账相符，", "该项目已有相同文件。")) or
            not reader_enabled(cfg) or not intake_cloud.active()):
        return result
    silent = dict(result, reply="")
    if policy(data, cfg) != (actor, event, allowed):
        return silent
    key = result["id"]
    with transaction(cfg.db, write=False) as db:
        user = user_for(db, actor, event)
        item = fetch(db, user, key)
        if (item["status"] != "pending" or item["source"] != event["source"] or
                item["owner_id"] != actor or item["identity_hash"] != event["identity_hash"] or
                response(db, user, item, allowed) != result):
            return silent
        require_verified(cfg, item)
        opts = catalog(db, user)
        proposal = suggest(db, user, item, opts)
    advice = intake_cloud.evidence(item, proposal, list(opts["projects"].values()))
    with transaction(cfg.db) as db:
        if policy(data, cfg) != (actor, event, allowed):
            return silent
        fresh_user = user_for(db, actor, event)
        fresh = fetch(db, fresh_user, key)
        if (fresh != item or fresh_user != user or catalog(db, fresh_user) != opts or
                suggest(db, fresh_user, fresh) != proposal or response(db, fresh_user, fresh, allowed) != result):
            return silent
        require_verified(cfg, fresh)
        if advice:
            audit(db, fresh_user, "云端分析脱敏线索", "intake", key, "飞书私聊核对提示，台账未改动")
        return dict(result, reply=intake_cloud.reply_text(result["reply"], advice, proposal))


def process(cfg: Settings, body: bytes, stamp: str, sig: str) -> Row:
    if not re.fullmatch(r"[0-9]{10}", stamp) or abs(time.time() - int(stamp)) > 300:
        forbidden()
    expected = hmac.new(_key(), stamp.encode() + b"." + body, hashlib.sha256).hexdigest()
    if not re.fullmatch("[a-f0-9]{64}", sig) or not hmac.compare_digest(expected, sig):
        forbidden()
    try:
        data = json.loads(body.decode(), object_pairs_hook=strict_object)
    except (ValueError, UnicodeError, RecursionError):
        fail("消息格式无效")
    if not isinstance(data, dict) or data.get("channel") != "feishu":
        forbidden()
    if set(data) - {"channel","tenant","sender","chat","mode","id","part","mentioned","sent_at","reply_to","text","file"}:
        fail("不支持的消息字段")
    for k in ("tenant", "chat", "sender", "id", "part", "mode"):
        field(data.get(k))
    data["reply_to"] = field(data.get("reply_to", ""), True)
    raw_text = data.get("text", "")
    data["text"] = review_text(data, "text")
    if data["text"].startswith(("确认归档", "暂不归档")) and (raw_text != data["text"] or "file" in data):
        data["text"] = ""
    if (type(data.get("mentioned")) is not bool or type(data.get("sent_at")) is not int
            or not int(time.time())-86400 <= data["sent_at"] <= int(time.time())+300):
        fail("消息标记或发送时间不符合要求")
    actor, event, allowed = policy(data, cfg)
    if "file" not in data:
        if data["part"] != "text":
            fail("缺少附件")
        with transaction(cfg.db) as db:
            result = handle_note(db, cfg, user_for(db, actor, event), event, data, allowed)
        return _review_receipt(cfg, data, actor, event, allowed, result)
    f = data["file"]
    if not isinstance(f, dict) or set(f) != {"name", "data"} or data["part"] == "text":
        fail("一次仅接收一份完整附件")
    name = safe_name(f["name"])
    if not isinstance(f["data"], str) or len(f["data"]) > 16 * MIB:
        fail("单份附件不能超过 12 MiB", 413)
    with transaction(cfg.db, write=False) as db:
        user_for(db, actor, event)
    try:
        raw = base64.b64decode(f["data"], validate=True)
    except (binascii.Error, ValueError):
        fail("附件编码不正确")
    with temporary(cfg) as tmp:
        sha, size = write_file(tmp, io.BytesIO(raw), min(cfg.max_file_bytes, MAX_BYTES))
        with transaction(cfg.db, write=False) as db:
            user = user_for(db, actor, event)
            old = lookup(db, event)
            if old:
                if old["sha256"] != sha or old["locked_project_id"] != event["locked_project_id"]:
                    fail("该消息的附件或项目绑定不一致", 409)
                return response(db, user, old, allowed, duplicate=True)
        checked = inspect_input(tmp, name)
        if policy(data, cfg) != (actor, event, allowed):
            forbidden()
        with transaction(cfg.db) as db:
            user = user_for(db, actor, event)
            item, duplicate = place(db, cfg, user, event, tmp, sha, size, checked)
            result = response(db, user, item, allowed, duplicate=duplicate)
    return _review_receipt(cfg, data, actor, event, allowed, result)


@router.post("/bridge")
async def bridge(request: Request):
    if request.headers.get("x-nexus-channel") != "feishu":
        forbidden()
    _key()  # reject a disabled endpoint before accepting a large body
    return await run_in_threadpool(process, request.app.state.cfg, await request.body(),
                                   request.headers.get("x-nexus-time", ""), request.headers.get("x-nexus-signature", ""))
