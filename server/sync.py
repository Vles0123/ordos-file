"""Resumable local-folder sync. A path token is namespaced by user and project."""
from __future__ import annotations

import os
import re
import time
from pathlib import Path

from fastapi import APIRouter, Body, Request

from .business import text
from .config import MIB, Settings
from .library import attach, file_target, inspect_file, sync_head
from .objects import HEX, hash_file, publish, safe_name
from .store import (
    DB,
    Row,
    User,
    authorized,
    fail,
    get,
    insert,
    missing,
    transaction,
    update,
    workspace,
)

router = APIRouter(prefix="/api/sync")
CHUNK_MAX = 8 * MIB
LIFETIME = 7 * 86400


def stage_path(cfg: Settings, key: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{32}", key):
        missing()
    return cfg.spool / ("sync-" + key)


def clean_staging(cfg: Settings) -> None:
    """Discard abandoned partial files. Only our explicitly named temporary files qualify."""
    cutoff = time.time() - LIFETIME
    with transaction(cfg.db) as db:
        db.execute("DELETE FROM uploads WHERE updated_at<?", (cutoff,))
        active = {f"sync-{r[0]}" for r in db.execute("SELECT id FROM uploads")}
        for p in cfg.spool.iterdir():
            if (p.name.startswith(("sync-", "nexus-")) and p.name not in active
                    and p.is_file() and p.stat().st_mtime < cutoff):
                p.unlink(missing_ok=True)


def current(db: DB, user: User, key: str) -> Row:
    row = get(db, "uploads", key)
    if row["user_id"] != user["id"]:
        missing()
    authorized(db, user, "projects", row["project_id"], active=True)
    return row


def verify_base(head: Row, base: str) -> None:
    if base != head.get("version_id", ""):
        fail("远端版本已变化，确认当前版本后再上传", 409)


@router.get("/status")
def status(request: Request, project_id: str, sync_key: str):
    with workspace(request) as (db, user):
        head = sync_head(db, user, project_id, sync_key)
        return {"exists": bool(head), **head}


@router.post("/begin")
def begin(request: Request, data: dict):
    cfg = request.app.state.cfg
    with workspace(request, write=True) as (db, user):
        project_id = text(data, "project_id", True)
        sync_key = text(data, "sync_key", True, 180)
        name = safe_name(data.get("name"))
        sha = text(data, "sha256", True, 64).lower()
        if not HEX.fullmatch(sha):
            fail("请提供有效的 SHA-256 文件指纹")
        size = data.get("size")
        if type(size) is not int or size < 1:
            fail("同步文件大小须为正整数")
        if size > cfg.max_file_bytes:
            fail(f"文件超过 {cfg.max_file_bytes // MIB} MB 限制", 413)
        head = sync_head(db, user, project_id, sync_key)
        if head and head["sha256"] == sha:
            return dict(complete=True, **head)
        last_version_id = text(data, "last_version_id")
        verify_base(head, last_version_id)
        values = dict(user_id=user["id"], project_id=project_id, name=name, sync_key=sync_key,
                      size=size, sha256=sha, last_version_id=last_version_id)
        row = db.execute("SELECT * FROM uploads WHERE user_id=? AND project_id=? AND sync_key=?",
                         (user["id"], project_id, sync_key)).fetchone()
        timestamp = int(time.time())
        if row:
            path = stage_path(cfg, row["id"])
            if all(row[k] == v for k, v in values.items()):
                offset = path.stat().st_size if path.is_file() else 0
                if offset <= size:
                    update(db, "uploads", row["id"], dict(updated_at=timestamp))
                    return dict(id=row["id"], offset=offset, complete=False)
            path.unlink(missing_ok=True)
            db.execute("DELETE FROM uploads WHERE id=?", (row["id"],))
        key = insert(db, "uploads", dict(**values, updated_at=timestamp))
        return dict(id=key, offset=0, complete=False)


@router.post("/{key}/chunk")
def chunk(request: Request, key: str, offset: int, body: bytes = Body(media_type="application/octet-stream")):
    if not 0 < len(body) <= CHUNK_MAX:
        fail("分块大小应在 1 字节至 8 MB 之间", 413)
    with workspace(request, write=True) as (db, user):
        row = current(db, user, key)
        path = stage_path(request.app.state.cfg, key)
        total = path.stat().st_size if path.exists() else 0
        if offset != total:
            fail(f"分块偏移不匹配，已接收 {total} 字节，请重新获取进度", 409)
        if offset + len(body) > row["size"]:
            fail("分块超过声明的文件大小", 413)
        with path.open("ab") as f:
            f.write(body)
            f.flush()
            os.fsync(f.fileno())
        update(db, "uploads", key, dict(updated_at=int(time.time())))
        return dict(id=key, offset=total + len(body), complete=False)


@router.post("/{key}/finish")
def finish(request: Request, key: str):
    cfg = request.app.state.cfg
    with workspace(request) as (db, user):
        item = current(db, user, key)
        path = stage_path(cfg, key)
        if not path.is_file() or path.stat().st_size != item["size"]:
            fail("尚有分块未上传，请续传", 409)
    # Hash and index outside the writer transaction. The private staging path
    # cannot receive more bytes once full. Replacement always assigns a new ID.
    if hash_file(path) != item["sha256"]:
        with workspace(request, write=True) as (db, user):
            current(db, user, key)
            path.unlink(missing_ok=True)
            db.execute("DELETE FROM uploads WHERE id=?", (key,))
        fail("分块拼接后的文件指纹不符，请重新上传", 409)
    info = inspect_file(path, item["name"])
    with workspace(request, write=True) as (db, user):
        row = current(db, user, key)
        head = sync_head(db, user, row["project_id"], row["sync_key"])
        if head.get("sha256") == row["sha256"]:
            path.unlink(missing_ok=True)
            result = head
        else:
            verify_base(head, row["last_version_id"])
            target = file_target(db, user, project_id=row["project_id"], sync_key=row["sync_key"])
            publish(cfg, path, row["sha256"])
            path.unlink(missing_ok=True)
            result = attach(db, cfg, user, target, row["name"], row["sha256"], row["size"],
                            info, note="桌面目录自动同步")
        db.execute("DELETE FROM uploads WHERE id=?", (key,))
        return dict(complete=True, **result)
