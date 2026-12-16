"""Attach an original, explain its project, and require an explicit decision.

Local uploads can never impersonate an authenticated Feishu delivery. Originals stay
outside the file library until a reviewer with current access approves them.
"""
from __future__ import annotations

import os
import re
import time
import warnings
from pathlib import Path

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import FileResponse
from PIL import Image, UnidentifiedImageError

from . import indexer, intake_cloud
from .business import text, versions
from .config import MIB, Settings
from .intake_match import KIND, SOURCES, catalog, suggest
from .library import MODEL_LOCK, attach, file_target, inspect_file, result
from .objects import available, preview_type, publish, require_verified, safe_name, temporary, write_file
from .store import (DB, Row, User, audit, authorized, canonical, columns, customer_for, digest, fail,
                    get, insert, may_access, missing, now, require_manager, uid, update, workspace)

router = APIRouter(prefix="/api/intake")
MAX_BYTES = 12 * MIB
MAX_PIXELS = 24_000_000
ALLOWED = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".webp": "WEBP", ".pdf": "PDF"}
REVIEW_FIELDS = ("id", "source", "source_name", "name", "size", "sha256", "message_text", "notes", "engine",
                 "sent_at", "created_at", "updated_at", "status", "revision", "owner_id", "kind",
                 "locked_project_id", "project_id", "entry_id", "version_id", "reviewed_by", "reason")


def review_text(data: Row, key: str, maximum: int = 1500) -> str:
    value = text(data, key, maximum=maximum)
    if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u202a-\u202e\u2066-\u2069]", value):
        fail("说明中含有不支持的控制字符")
    return value


def inspect_input(path: Path, rawname: str) -> tuple[str, str, str]:
    name = safe_name(rawname)
    fmt = ALLOWED.get(Path(name).suffix.lower())
    if not fmt or len(name) > 180:
        fail("请使用 PDF、JPG、PNG 或 WebP 原件，文件名不超过 180 字", 415)
    preview_type(path, name)
    body, engine = "", "none"
    if fmt == "PDF":
        with path.open("rb") as f:
            f.seek(max(0, path.stat().st_size - 4096))
            if b"%%EOF" not in f.read():
                fail("PDF 可能没有传完整，请重新导出后再发", 415)
        info = inspect_file(path, name)
        body = info["text"][:32000]
        if body.strip():
            engine = "extract"
    else:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(path, formats=[fmt]) as im:
                    if im.format != fmt or im.width * im.height > MAX_PIXELS or getattr(im, "n_frames", 1) != 1:
                        fail("仅接收 2400 万像素以内的单张静态图片", 415)
                    im.verify()
                with Image.open(path, formats=[fmt]) as im:
                    im.load()
        except (UnidentifiedImageError, Image.DecompressionBombError, Image.DecompressionBombWarning,
                OSError, SyntaxError, ValueError, EOFError, OverflowError):
            fail("图片损坏，或格式与文件名不符", 415)
    if not body and os.getenv("NEXUS_INTAKE_OCR") == "1":
        try:
            from .intake_ocr import read_text
            body = indexer._clean(read_text(path, name))[:32000]
            if body:
                engine = "ocr"
        except Exception:
            # No outbound fallbacks. The original can still be reviewed by hand.
            body = ""
    return name, body, engine


def can_review(db: DB, user: User, row: Row) -> bool:
    if user["role"] in {"boss", "ops"}:
        return True
    if row["owner_id"] != user["id"]:
        return False
    cid = row["scoped_customer_id"]
    if row["project_id"]:
        cid = get(db, "projects", row["project_id"])["customer_id"]
    return not cid or may_access(user, get(db, "customers", cid))


def fetch(db: DB, user: User, key: str) -> Row:
    row = get(db, "intake", key)
    if not can_review(db, user, row):
        missing()
    return row


def match_key(source: str, tenant: str, sender: str, chat: str, owner: str) -> str:
    return digest(canonical([source, tenant, sender, chat, owner]).encode())


def lookup(db: DB, event: Row) -> Row | None:
    existing = db.execute("SELECT * FROM intake WHERE source=? AND identity_hash=? AND message_id=? AND part=?",
                          (event["source"], event["identity_hash"], event["message_id"], event["part"])).fetchone()
    return columns(existing) if existing else None


def place(db: DB, cfg: Settings, user: User, event: Row, path: Path, sha: str, size: int,
          inspected: tuple[str, str, str]) -> tuple[Row, bool]:
    """Called inside an IMMEDIATE transaction, after parsing outside the writer lock."""
    name, body, engine = inspected
    locked = event["locked_project_id"]
    if locked:
        authorized(db, user, "projects", locked, active=True)
    before = lookup(db, event)
    if before:
        if not can_review(db, user, before):
            missing()
        if before["sha256"] != sha or before["locked_project_id"] != locked:
            fail("该消息已有其他原件或群绑定已改变，请核对来源", 409)
        return before, True
    record = dict(**event, id=uid(), created_at=now(), owner_id=user["id"], name=name,
                  sha256=sha, size=size, content=body, notes="", engine=engine)
    record["updated_at"] = record["created_at"]
    match = suggest(db, user, record)
    scoped = get(db, "projects", locked)["customer_id"] if locked else match["customer_id"]
    record.update(scoped_customer_id=scoped)
    publish(cfg, path, sha)
    insert(db, "intake", record)
    audit(db, user, "接收待核材料", "intake", record["id"],
          f'{SOURCES[record["source"]]} · 消息 {digest(record["message_id"].encode())[:12]} · SHA-256 {sha}')
    return get(db, "intake", record["id"]), False


def receipt(db: DB, user: User, row: Row, idx: Row | None = None, *, detail: bool = False) -> Row:
    out = {key: row[key] for key in REVIEW_FIELDS}
    out["source_label"] = SOURCES[row["source"]]
    out["message_ref"] = digest(row["message_id"].encode())[:12]
    if detail:
        out["content"] = row["content"][:8000]
        out["proposal"] = suggest(db, user, row, idx)
        out["evidence"] = digest(canonical(out["proposal"]).encode())
        out["comments"] = [dict(r) for r in db.execute(
            "SELECT owner_id,created_at,content FROM intake_notes WHERE intake_id=? ORDER BY rowid", (row["id"],))]
    else:
        for key in ("message_text", "notes", "reason"):
            out.pop(key)
    return out


def valid_revision(item: Row, data: Row) -> None:
    if type(data.get("revision")) is not int or data["revision"] != item["revision"]:
        fail("材料已经更新，请刷新后重新核对", 409)


def annotate(db: DB, user: User, item: Row, caption: str, mid: str) -> Row:
    if item["status"] != "pending":
        fail("这份材料不在待核对列表中", 409)
    if not caption or len(item["notes"]) + len(caption) > 4900:
        fail("请填写补充说明，累计不超过 4900 字")
    notes = (item["notes"] + "\n" + caption).strip()
    insert(db, "intake_notes", dict(created_at=now(), intake_id=item["id"], owner_id=user["id"],
                                     identity_hash=item["identity_hash"], message_id=mid, content=caption))
    change = dict(notes=notes, updated_at=now(), revision=item["revision"]+1)
    if not item["scoped_customer_id"]:
        change["scoped_customer_id"] = suggest(db, user, dict(item, notes=notes))["customer_id"]
    update(db, "intake", item["id"], change)
    audit(db, user, "补充收件说明", "intake", item["id"], "说明指纹 " + digest(caption.encode()))
    return fetch(db, user, item["id"])


def defer(db: DB, user: User, item: Row, *, reopen: bool = False) -> Row:
    if item["status"] != ("dismissed" if reopen else "pending"):
        fail("收件状态已经变化", 409)
    update(db, "intake", item["id"], dict(status="pending" if reopen else "dismissed",
           reviewed_by=None if reopen else user["id"], revision=item["revision"]+1, updated_at=now()))
    audit(db, user, "恢复待核材料" if reopen else "暂存收件", "intake", item["id"], "保留原件和来源")
    return fetch(db, user, item["id"])


def confirm(db: DB, cfg: Settings, user: User, item: Row, data: Row) -> Row:
    """Re-evaluate ACL, duplicate files, project and invoice inside the write transaction."""
    if item["status"] != "pending":
        fail("材料已经处理，请刷新收件列表", 409)
    valid_revision(item, data)
    kind = text(data, "kind", True)
    pid = text(data, "project_id", True)
    if kind not in KIND:
        fail("请选择资料类型")
    if item["locked_project_id"] and item["locked_project_id"] != pid:
        fail("项目群的材料只能归入已绑定的项目，若发错请暂存", 409)
    target = file_target(db, user, project_id=pid)
    proposal = suggest(db, user, item)
    if "evidence" in data and data["evidence"] != digest(canonical(proposal).encode()):
        fail("项目、票据或交付清单有更新，请刷新后核对", 409)
    override = (proposal["conflict"] or (proposal["project_id"] and proposal["project_id"] != pid)
                or (proposal["customer_id"] and proposal["customer_id"] != target["customer_id"])
                or (proposal["kind"] not in (kind, "other"))
                or any("合同号无法" in s for s in proposal["warnings"]))
    reason = review_text(data, "reason", 240)
    if override and len(reason) < 4:
        fail("资料和所选归属不一致，请写明人工核对原因（至少 4 字）", 409)
    entry_id = text(data, "entry_id")
    entry = None
    if entry_id:
        require_manager(user)
        check = proposal["entry"]
        if (override or kind != "invoice" or not check or check["id"] != entry_id or not check["match"]
                or pid != proposal["project_id"] or proposal["multiple"] or check["updated_at"] != data.get("entry_updated_at")):
            fail("原票号、金额或台账记录已经变化，请重新核对", 409)
        entry = authorized(db, user, "entries", entry_id, active=True)
        if entry["kind"] != "invoice" or entry["project_id"] != pid:
            fail("仅能为同一项目的开票记录补存原件", 409)
    require_verified(cfg, item)
    same = db.execute("""SELECT v.* FROM versions v JOIN documents d ON d.id=v.document_id
                         WHERE v.sha256=? AND d.project_id=? AND d.archived=0
                         ORDER BY v.created_at DESC LIMIT 1""", (item["sha256"], pid)).fetchone()
    ref = f'{SOURCES[item["source"]]} · {KIND[kind]} · 收件 {item["id"][:8]}'
    if same:
        saved = result(columns(same))
    else:
        excerpt, tags = indexer._digest(item["content"])
        info = dict(text=item["content"], summary=excerpt, keywords=list(dict.fromkeys([KIND[kind], *tags])),
                    engine="ocr:local" if item["engine"] == "ocr" else item["engine"])
        saved = attach(db, cfg, user, target, item["name"], item["sha256"], item["size"], info, note=ref)
    vid = saved["version_id"]
    if entry and vid not in entry["version_ids"]:
        ids = versions(db, user, entry["customer_id"], [*entry["version_ids"], vid])
        update(db, "entries", entry_id, {"version_ids": ids})
        audit(db, user, "补存发票原件", "entries", entry_id,
              f'{saved["id"]} · 版本 {vid} · 金额、开票日期及票号未改动')
    update(db, "intake", item["id"], dict(status="archived", project_id=pid, version_id=vid, kind=kind,
           reason=reason, entry_id=entry_id, updated_at=now(), revision=item["revision"]+1, reviewed_by=user["id"]))
    audit(db, user, "复用已存原件" if same else "确认收件归档", "intake", item["id"],
          f'{ref} · 项目 {pid} · 版本 {vid} · SHA-256 {item["sha256"]}' +
          (f" · 人工复核 {reason}" if reason else ""))
    return dict(id=item["id"], version_id=vid, reused=bool(same), entry_id=entry_id, project_id=pid)


@router.get("")
def inbox(request: Request, status: str = "pending", offset: int = 0):
    if status not in ("pending", "archived", "dismissed") or offset < 0:
        fail("收件筛选无效")
    with workspace(request) as (db, user):
        counts = {"pending": 0, "archived": 0, "dismissed": 0}
        items = []
        for r in db.execute("SELECT " + ",".join(REVIEW_FIELDS) +
                ",scoped_customer_id,message_id FROM intake ORDER BY updated_at DESC,rowid DESC"):
            item = columns(r)
            if not can_review(db, user, item):
                continue
            counts[item["status"]] += 1
            if item["status"] == status and offset < counts[status] <= offset+40:
                items.append(receipt(db, user, item))
        return dict(items=items, counts=counts, projects=list(catalog(db, user)["projects"].values()),
                    reader=reader_enabled(request.app.state.cfg),
                    **({"cloud_model": model} if reader_enabled(request.app.state.cfg)
                       and (model := intake_cloud.active()) else {}), ocr=os.getenv("NEXUS_INTAKE_OCR") == "1", configured=bool(os.getenv("NEXUS_FEISHU_SECRET")
                    and os.getenv("NEXUS_FEISHU_BINDINGS")))


@router.post("/upload")
def upload(request: Request, file: UploadFile = File(...), caption: str = Form(""),
           source: str = Form("upload"), message: str = Form(""), group_project: str = Form("")):
    cfg = request.app.state.cfg
    if source != "upload" and (not cfg.demo or source not in ("demo_dm", "demo_group")):
        fail("真实飞书来源仅可由已授权的连接器提交", 403)
    if message and not re.fullmatch(r"[a-zA-Z0-9_-]{6,100}", message):
        fail("收件标识无效")
    caption = review_text({"caption": caption}, "caption")
    if (source == "demo_group") != bool(group_project):
        fail("请指定这个演示群对应的项目")
    with workspace(request) as (db, user):
        actor = user["id"]
        if group_project:
            authorized(db, user, "projects", group_project, active=True)
    with temporary(cfg) as tmp:
        sha, size = write_file(tmp, file.file, min(MAX_BYTES, cfg.max_file_bytes))
        checked = inspect_input(tmp, file.filename or "")
        with workspace(request, write=True) as (db, user):
            if user["id"] != actor:
                missing()
            label = SOURCES[source]
            if group_project:
                label = authorized(db, user, "projects", group_project, active=True)["title"] + "群 · 演示"
            event = dict(source=source, identity_hash=match_key(source, "local", actor, group_project, actor),
                         source_name=label, message_id=message or uid(), part="1", sent_at=int(time.time()),
                         message_text=caption, locked_project_id=group_project)
            row, duplicate = place(db, cfg, user, event, tmp, sha, size, checked)
            return dict(item=receipt(db, user, row, detail=True), duplicate=duplicate)


@router.get("/pulse")
def pulse(request: Request):
    with workspace(request) as (db, user):
        if user["role"] in {"ops", "boss"}:
            pending = db.execute("SELECT count(*) FROM intake WHERE status='pending'").fetchone()[0]
        else:
            rows = db.execute("""SELECT owner_id,scoped_customer_id,project_id FROM intake
                                  WHERE status='pending' AND owner_id=?""", (user["id"],))
            pending = sum(can_review(db, user, columns(r)) for r in rows)
        return dict(pending=pending)


@router.get("/origins/{version_id}")
def origins(request: Request, version_id: str):
    with workspace(request) as (db, user):
        authorized(db, user, "versions", version_id)
        result = []
        for r in db.execute("""SELECT * FROM intake WHERE version_id=? AND status='archived'
                            ORDER BY updated_at DESC""", (version_id,)):
            item = columns(r)
            if can_review(db, user, item):
                out = receipt(db, user, item)
                result.append({k:out[k] for k in ("id","source_name","source_label","message_ref","kind",
                         "created_at","updated_at","reviewed_by","owner_id","entry_id","sha256")})
                if len(result) == 20:
                    break
        return result


def reader_enabled(cfg: Settings) -> bool:
    return bool(cfg.ai_enabled and (not cfg.demo or os.getenv("NEXUS_DEMO_ANALYZE") == "1")
                and re.fullmatch(r"http://(?:127\.0\.0\.1|localhost|\[::1\])(?::[0-9]{1,5})?/?",
                    os.getenv("NEXUS_OLLAMA_URL", "http://127.0.0.1:11434").strip()))


@router.post("/{key}/read")
def read_attachment(request: Request, key: str, data: dict):
    cfg = request.app.state.cfg
    if not reader_enabled(cfg):
        fail("此工作区未启用本机模型", 409)
    with workspace(request) as (db, user):
        item = fetch(db, user, key)
        valid_revision(item, data)
        if item["status"] != "pending":
            fail("仅能核对未处理的材料", 409)
        options = catalog(db, user)
        proposal = suggest(db, user, item, options)
        require_verified(cfg, item)
    from .intake_reader import read_evidence
    # No SQLite transaction or local model lock spans a remote request.
    subjects = list(options["projects"].values())
    evidence = intake_cloud.evidence(item, proposal, subjects)
    if evidence is None:
        if not MODEL_LOCK.acquire(timeout=15):
            fail("本机正在处理另一份文件，原件仍可查看，请稍后再试", 503)
        try:
            evidence = read_evidence(item, proposal, subjects)
        except (ValueError, TypeError, KeyError, OSError, RuntimeError):
            fail("本机模型未返回可核对的原文，请直接查看原件", 503)
        finally:
            MODEL_LOCK.release()
    # Do not hold the write lock across inference. Recheck the actor and scope before returning.
    with workspace(request, write=True) as (db, fresh):
        current = fetch(db, fresh, key)
        valid_revision(current, data)
        if fresh["id"] != user["id"] or current["sha256"] != item["sha256"] or catalog(db, fresh) != options or (
                suggest(db, fresh, current) != proposal):
            fail("资料或授权已变动，请刷新后重试", 409)
        require_verified(cfg, current)
        action = "云端分析脱敏线索" if evidence.get("channel") == "masked" else "本机模型摘录收件依据"
        audit(db, fresh, action, "intake", key, "只供核对，未改变项目与金额")
        return evidence


@router.get("/{key}")
def detail(request: Request, key: str):
    with workspace(request) as (db, user):
        return receipt(db, user, fetch(db, user, key), detail=True)


@router.get("/{key}/preview")
def preview(request: Request, key: str):
    cfg = request.app.state.cfg
    with workspace(request, write=True) as (db, user):
        item = fetch(db, user, key)
        require_verified(cfg, item)
        path = available(cfg, item["sha256"])
        content_type = preview_type(path, item["name"])
        audit(db, user, "预览收件原件", "intake", key, item["name"])
    return FileResponse(path, media_type=content_type, filename=item["name"], content_disposition_type="inline",
                        headers={"Content-Security-Policy": "default-src 'none'; frame-ancestors 'self'"})


@router.post("/{key}/review")
def review(request: Request, key: str, data: dict):
    action = text(data, "action", True)
    with workspace(request, write=True) as (db, user):
        item = fetch(db, user, key)
        valid_revision(item, data)
        if action == "archive":
            return confirm(db, request.app.state.cfg, user, item, data)
        if action == "comment":
            if item["status"] != "pending":
                fail("只能补充待核资料", 409)
            updated = annotate(db, user, item, review_text(data, "caption"), uid())
        elif action in ("dismiss", "reopen"):
            updated = defer(db, user, item, reopen=action == "reopen")
        else:
            fail("不支持的复核动作")
        return dict(item=receipt(db, user, updated, detail=True))
