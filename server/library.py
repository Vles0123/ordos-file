"""File relationships, immutable versions, extracted text and internal sharing."""
from __future__ import annotations

import json
import logging
import re
import threading
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import FileResponse

from .business import text
from .config import Settings
from .objects import (
    available,
    copy_digest,
    hash_file,
    mime_type,
    object_path,
    preview_type,
    publish,
    require_verified,
    safe_name,
    temporary,
    write_file,
)
from .store import (
    DB,
    Row,
    User,
    audit,
    authorized,
    canonical,
    columns,
    customer_for,
    fail,
    get,
    insert,
    may_access,
    missing,
    now,
    transaction,
    update,
    workspace,
)

router = APIRouter(prefix="/api")
log = logging.getLogger("nexus.library")
SYNC_KEY = re.compile(r"[a-zA-Z0-9._-]{1,180}")
# One model request at a time, including manual refresh. Text extraction runs locally.
MODEL_LOCK = threading.Lock()
QUEUE_LIMIT = 100


def inspect_file(path: Path, name: str, *, model: bool = False) -> Row:
    try:
        from . import indexer
        info = indexer.analyze(path, name) if model else indexer.extract(path, name)
        return dict(
            text=str(info.get("text") or "")[:500_000],
            summary=str(info.get("summary") or "")[:4000],
            engine=str(info.get("engine") or "none")[:120],
            keywords=[str(k)[:100] for k in info.get("keywords", [])[:32]],
        )
    except Exception as exc:
        # Parsing a malformed document must not impede its archival, nor disclose it in logs.
        log.warning("Text extraction unavailable (%s)", type(exc).__name__)
        return dict(text="", summary="", engine="none", keywords=[])


def write_analysis(db: DB, version_id: str, info: Row) -> None:
    db.execute("UPDATE annotations SET text=?,summary=?,engine=?,keywords=?,pending=0 WHERE version_id=?",
               (info["text"], info["summary"], info["engine"], canonical(info["keywords"]), version_id))


def process_queue(cfg: Settings, stop: threading.Event) -> None:
    while not stop.wait(2):
        item = None
        try:
            with transaction(cfg.db, write=False) as db:
                item = db.execute(
                    "SELECT v.* FROM versions v JOIN annotations a ON a.version_id=v.id "
                    "WHERE a.pending=1 ORDER BY v.created_at LIMIT 1"
                ).fetchone()
            if not item or not MODEL_LOCK.acquire(blocking=False):
                continue
            try:
                path = object_path(cfg, item["sha256"])
                if hash_file(path) != item["sha256"]:
                    info = None
                else:
                    info = inspect_file(path, item["name"], model=True)
                if stop.is_set():
                    break
                with transaction(cfg.db) as db:
                    queued = db.execute(
                        "SELECT 1 FROM annotations a JOIN versions v ON v.id=a.version_id "
                        "WHERE a.version_id=? AND v.sha256=? AND a.pending=1",
                        (item["id"], item["sha256"]),
                    ).fetchone()
                    if queued:
                        if info and info["engine"] != "none":
                            write_analysis(db, item["id"], info)
                        else:
                            db.execute("UPDATE annotations SET pending=0 WHERE version_id=?", (item["id"],))
            finally:
                MODEL_LOCK.release()
        except Exception as exc:
            log.warning("Background extraction unavailable (%s)", type(exc).__name__)


def result(version: Row) -> Row:
    return dict(id=version["document_id"], version_id=version["id"],
                sha256=version["sha256"], version=version["version"])


def sync_head(db: DB, user: User, project_id: str, sync_key: str) -> Row:
    if not SYNC_KEY.fullmatch(sync_key):
        fail("同步标识仅允许字母、数字、点、连字符、下划线，最长 180 位")
    authorized(db, user, "projects", project_id, active=True)
    row = db.execute(
        "SELECT document_id FROM sync_refs WHERE user_id=? AND project_id=? AND sync_key=?",
        (user["id"], project_id, sync_key),
    ).fetchone()
    if not row:
        return {}
    doc = authorized(db, user, "documents", row["document_id"], active=True)
    if doc["project_id"] != project_id:
        fail("同步记录与关联项目不符", 409)
    return result(get(db, "versions", doc["latest_version_id"]))


def file_target(db: DB, user: User, *, customer_id: str = "", project_id: str = "",
                opportunity_id: str = "", document_id: str = "", sync_key: str = "") -> Row:
    """Resolve the most specific relationship. Never change document ownership or parents."""
    if sync_key:
        if not project_id or document_id:
            fail("同步文件必须指定项目，且不应同时指定文件编号")
        head = sync_head(db, user, project_id, sync_key)
        document_id = head.get("id", "")
    if document_id:
        doc = authorized(db, user, "documents", document_id, active=True)
        if ((project_id and project_id != doc["project_id"])
                or (opportunity_id and opportunity_id != doc["opportunity_id"])
                or (customer_id and customer_id != doc["customer_id"])):
            fail("新版必须保持原文件的项目、客户和商机关联", 409)
        customer_id, project_id, opportunity_id = doc["customer_id"], doc["project_id"], doc["opportunity_id"]
    if project_id:
        project = authorized(db, user, "projects", project_id, active=True)
        if ((customer_id and customer_id != project["customer_id"])
                or (opportunity_id and opportunity_id != project["opportunity_id"])):
            fail("项目与所选客户或商机不符")
        customer_id, opportunity_id = project["customer_id"], project["opportunity_id"]
    if opportunity_id:
        opp = authorized(db, user, "opportunities", opportunity_id, active=True)
        if customer_id and customer_id != opp["customer_id"]:
            fail("商机与所选客户不符")
        customer_id = opp["customer_id"]
    if not customer_id:
        fail("请选择客户或项目")
    customer_for(db, user, customer_id, active=True)
    return dict(customer_id=customer_id, opportunity_id=opportunity_id,
                project_id=project_id, document_id=document_id, sync_key=sync_key)


def attach(db: DB, cfg: Settings, user: User, target: Row, name: str, sha: str,
           size: int, info: Row, *, note: str = "", when: str = "", seed: bool = False,
           queue_analysis: bool = True) -> Row:
    """Create a logical document once, with a sequence of immutable content references."""
    did = target["document_id"]
    number = 1
    timestamp = when or now()
    if did:
        doc = get(db, "documents", did)
        latest = get(db, "versions", doc["latest_version_id"])
        if latest["sha256"] == sha:
            return result(latest)
        number = latest["version"] + 1
    else:
        did = insert(db, "documents", dict(
            customer_id=target["customer_id"], opportunity_id=target["opportunity_id"],
            project_id=target["project_id"], owner_id=user["id"], name=name,
        ), timestamp)
        if target["sync_key"]:
            insert(db, "sync_refs", dict(user_id=user["id"], project_id=target["project_id"],
                   sync_key=target["sync_key"], document_id=did))
    vid = insert(db, "versions", dict(
        document_id=did, user_id=user["id"], name=name, version=number, note=note, size=size,
        sha256=sha, mime=mime_type(name),
    ), timestamp)
    queued = bool(cfg.ai_enabled and queue_analysis and not seed and db.execute(
        "SELECT count(*) FROM annotations WHERE pending=1"
    ).fetchone()[0] < QUEUE_LIMIT)
    insert(db, "annotations", dict(version_id=vid, **info, pending=queued))
    update(db, "documents", did, dict(latest_version_id=vid), timestamp)
    action = "同步版本" if target["sync_key"] else "上传版本" if number > 1 else "收录文件"
    audit(db, user, action, "versions", vid, f"{name} · V{number} · SHA-256 {sha}"
          + (f" · {note}" if note else ""), timestamp)
    return dict(id=did, version_id=vid, version=number, sha256=sha)


@router.post("/files")
def upload(request: Request, file: Annotated[UploadFile, File()], customer_id: str = Form(""),
           project_id: str = Form(""), opportunity_id: str = Form(""), document_id: str = Form(""),
           sync_key: str = Form(""), note: str = Form(""), line: str = Form(""),
           material: str = Form(""), occurred_on: str = Form("")):
    from .research import labels, classify
    marking = labels(dict(line=line,material=material,occurred_on=occurred_on))
    cfg = request.app.state.cfg
    name = safe_name(file.filename)
    note = text({"note": note}, "note")
    opts = dict(customer_id=customer_id, project_id=project_id, opportunity_id=opportunity_id,
                document_id=document_id, sync_key=sync_key)
    with workspace(request) as (db, user):
        file_target(db, user, **opts)
    with temporary(cfg) as tmp:
        sha, size = write_file(tmp, file.file, cfg.max_file_bytes)
        info = inspect_file(tmp, name)
        with workspace(request, write=True) as (db, user):
            target = file_target(db, user, **opts)
            publish(cfg, tmp, sha)
            out = attach(db, cfg, user, target, name, sha, size, info, note=note)
            if any(marking.values()) and not db.execute(
                    "SELECT 1 FROM classifications WHERE version_id=?", (out["version_id"],)).fetchone():
                classify(db,user,"versions",out["version_id"],marking)
            return out


def serve(request: Request, key: str, preview: bool):
    with workspace(request, write=True) as (db, user):
        v = authorized(db, user, "versions", key)
        path = available(request.app.state.cfg, v["sha256"])
        mime = preview_type(path, v["name"]) if preview else "application/octet-stream"
        audit(db, user, "预览文件" if preview else "下载文件", "versions", key,
              f"{v['name']} · V{v['version']}")
    return FileResponse(path, media_type=mime, filename=v["name"],
                        content_disposition_type="inline" if preview else "attachment",
                        headers={"Content-Security-Policy": "default-src 'none'; frame-ancestors 'self'; sandbox",
                                 "X-Content-Type-Options": "nosniff"})


@router.get("/versions/{key}/download")
def download(request: Request, key: str):
    return serve(request, key, False)


@router.get("/versions/{key}/preview")
def preview(request: Request, key: str):
    return serve(request, key, True)


@router.get("/versions/{key}/content")
def content(request: Request, key: str):
    with workspace(request) as (db, user):
        authorized(db, user, "versions", key)
        return dict(db.execute("SELECT text,summary,engine FROM annotations WHERE version_id=?", (key,)).fetchone())


@router.post("/versions/{key}/analyze")
def analyze(request: Request, key: str):
    cfg = request.app.state.cfg
    with workspace(request) as (db, user):
        v = authorized(db, user, "versions", key, active=True)
    path = available(cfg, v["sha256"])
    if hash_file(path) != v["sha256"]:
        fail("文件指纹已变化，请先核验并恢复", 409)
    if not MODEL_LOCK.acquire(blocking=False):
        fail("上个分析任务尚未完成，请稍后重试", 409)
    try:
        info = inspect_file(path, v["name"], model=cfg.ai_enabled)
        with workspace(request, write=True) as (db, user):
            authorized(db, user, "versions", key, active=True)
            write_analysis(db, key, info)
            audit(db, user, "刷新文件解析", "versions", key, f"{v['name']} · {info['engine']}")
            return {k: info[k] for k in ("text", "summary", "engine")}
    finally:
        MODEL_LOCK.release()


@router.post("/versions/{key}/restore")
def restore_as_new_version(request: Request, key: str, data: dict):
    """Append an independently audited version. Referenced prior rows never move."""
    if set(data) != {"latest_version_id"} or not isinstance(data.get("latest_version_id"), str) or not data["latest_version_id"]:
        fail("请先刷新并确认当前最新版本")
    cfg = request.app.state.cfg

    def resolve(db, user):
        source = authorized(db, user, "versions", key, active=True)
        target = file_target(db, user, document_id=source["document_id"])
        doc = get(db, "documents", source["document_id"])
        if doc["latest_version_id"] != data["latest_version_id"]:
            fail("已有新的修订，请刷新并核对后再恢复", 409)
        latest = get(db, "versions", doc["latest_version_id"])
        if latest["sha256"] == source["sha256"]:
            fail("此版原件与最新版本一致，无需恢复", 409)
        return source, latest, target

    with workspace(request) as (db, user):
        source, latest, target = resolve(db, user)
    # Large object verification must not block other writers.
    require_verified(cfg, source)
    with workspace(request, write=True) as (db, fresh):
        if fresh["id"] != user["id"] or resolve(db, fresh) != (source, latest, target):
            fail("文件或授权已变化，请重新核对", 409)
        info = columns(db.execute("SELECT text,summary,engine,keywords FROM annotations WHERE version_id=?",
                                  (key,)).fetchone())
        note = f"从 V{source['version']} 恢复为新版本，恢复前为 V{latest['version']}"
        out = attach(db, cfg, fresh, target, source["name"], source["sha256"], source["size"], info, note=note)
        audit(db, fresh, "恢复历史版本", "versions", out["version_id"],
              f"{source['name']} · V{source['version']} → V{out['version']} · 原版编号 {key}")
        return out


@router.get("/versions/{key}/verify")
def verify(request: Request, key: str):
    with workspace(request) as (db, user):
        v = authorized(db, user, "versions", key)
    sha = hash_file(object_path(request.app.state.cfg, v["sha256"]))
    return {"ok": sha == v["sha256"], "sha256": sha}


def visible_customers(db: DB, user: User) -> list[Row]:
    return [c for row in db.execute("SELECT * FROM customers ORDER BY updated_at DESC, rowid")
            if may_access(user, c := columns(row))]


@router.get("/search")
def search(request: Request, q: str = ""):
    term = text({"q": q}, "q", maximum=200).lower()
    items = []
    if term:
        with workspace(request) as (db, user):
            visible = {c["id"] for c in visible_customers(db, user)}
            for row in db.execute(
                "SELECT a.version_id,a.text,d.customer_id FROM annotations a "
                "JOIN versions v ON v.id=a.version_id JOIN documents d ON d.id=v.document_id "
                "WHERE instr(lower(a.text),lower(?))>0 ORDER BY v.created_at DESC,v.version DESC", (term,),
            ):
                if row["customer_id"] not in visible:
                    continue
                body = row["text"]
                at = max(0, body.lower().find(term))
                excerpt = body[max(0, at - 50):at + len(term) + 70]
                items.append({"version_id": row["version_id"], "excerpt": excerpt.strip()})
                if len(items) == 100:
                    break
    else:
        with workspace(request):
            pass
    return {"items": items}


@router.post("/check-file")
def check_file(request: Request, file: Annotated[UploadFile, File()]):
    with workspace(request):
        pass
    sha, size = copy_digest(file.file, limit=request.app.state.cfg.max_file_bytes)
    if not size:
        fail("请选择非空文件")
    with workspace(request) as (db, user):
        visible = {c["id"] for c in visible_customers(db, user)}
        vids = [r["id"] for r in db.execute(
            "SELECT v.id,d.customer_id FROM versions v JOIN documents d ON d.id=v.document_id WHERE v.sha256=?",
            (sha,),
        ) if r["customer_id"] in visible]
        matches = [r["id"] for r in db.execute(
            "SELECT id,customer_id,version_ids FROM deliveries WHERE status='sent'"
        ) if r["customer_id"] in visible and set(vids).intersection(json.loads(r["version_ids"]))]
    return dict(sha256=sha, size=size, version_ids=vids, delivery_ids=matches)


@router.post("/shares")
def share(request: Request, data: dict):
    with workspace(request, write=True) as (db, user):
        recipient = get(db, "users", text(data, "user_id", True))
        if recipient["id"] == user["id"]:
            fail("请选择其他同事")
        vid = text(data, "version_id", True)
        v = authorized(db, user, "versions", vid, active=True)
        doc = get(db, "documents", v["document_id"])
        if not may_access(recipient, get(db, "customers", doc["customer_id"])):
            fail("对方暂无该客户权限，请先由老板授权", 403)
        require_verified(request.app.state.cfg, v)
        key = insert(db, "shares", dict(version_id=vid, sender_id=user["id"], user_id=recipient["id"],
                     message=text(data, "message")))
        audit(db, user, "内网发送", "versions", vid, f"{v['name']} · V{v['version']} → {recipient['name']}")
        return {"id": key}


@router.post("/shares/{key}/read")
def read(request: Request, key: str):
    with workspace(request, write=True) as (db, user):
        item = get(db, "shares", key)
        if user["id"] != item["user_id"]:
            missing()
        v = authorized(db, user, "versions", item["version_id"])
        if not item["read_at"]:
            update(db, "shares", key, {"read_at": now()})
            audit(db, user, "内网签收", "versions", v["id"], f"{v['name']} · V{v['version']}")
        return {"id": key}
