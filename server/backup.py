"""Authenticated, streaming, application-level archives for a single Nexus workspace.

Each frame is encrypted with AES-256-GCM under a per-archive scrypt-derived key,
a random 64-bit nonce prefix and a monotonically increasing 32-bit counter.
Header, sequence and length are authenticated. An empty final frame is mandatory.
Only values are imported; SQLite schema and all SQL come from this installation.
Sessions, password hashes, abandoned uploads and backups are never backed up.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import sqlite3
import struct
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager, nullcontext
from datetime import datetime
from pathlib import Path
from typing import Annotated, BinaryIO

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse

from .business import validate_email
from .config import MIB, Settings
from .objects import (
    HEX,
    object_path,
    publish,
    safe_name,
    temporary,
    write_file,
)
from .store import (
    BUSINESS,
    WORKFLOW,
    DB,
    SCHEMA,
    Row,
    audit,
    audit_head,
    canonical,
    connect,
    fail,
    missing,
    now,
    uid,
    verify_audit,
    workspace,
)

router = APIRouter(prefix="/api/backups")
MAGIC = b"NEXUS01\n"
V1_TABLES = (*BUSINESS, "versions", "annotations", "shares", "sync_refs", "audit")
V2_TABLES = (*V1_TABLES, "intake", "intake_notes", "intake_commands")
V3_TABLES = (*V2_TABLES, "surveys", "classifications", "resources", "resource_actions")
TABLES = (*V3_TABLES, *WORKFLOW)
SNAPSHOTS = {"nexus.backup.v1": V1_TABLES, "nexus.backup.v2": V2_TABLES, "nexus.backup.v3": V3_TABLES,
             "nexus.backup.v4": TABLES}
MAX_FRAME = 4 * MIB
MAX_IMPORT = 128 * 1024 * MIB


def password(value: object) -> bytes:
    if not isinstance(value, str) or not 8 <= len(value.strip()) <= 256 or len(value) > 256:
        fail("备份口令请使用 8 至 256 个字符")
    try:
        return value.encode()
    except UnicodeError:
        fail("备份口令格式错误")


def invalid() -> None:
    fail("口令错误、备份不完整或内容校验未通过，请核对后重试", 422)


class Frames:
    def __init__(self, stream: BinaryIO, key: bytes, *, writing: bool):
        self.file = stream
        self.seq = 0
        if writing:
            self.header = MAGIC + secrets.token_bytes(24)
            self.digest = hashlib.sha256(self.header)
            stream.write(self.header)
        else:
            self.header = stream.read(len(MAGIC) + 24)
            if len(self.header) != len(MAGIC) + 24 or not self.header.startswith(MAGIC):
                invalid()
        kdf = Scrypt(salt=self.header[-24:-8], length=32, n=2**15, r=8, p=1)
        self.cipher = AESGCM(kdf.derive(key))

    def params(self, length: bytes) -> tuple[bytes, bytes]:
        count = struct.pack(">I", self.seq)
        self.seq += 1
        return self.header[-8:] + count, self.header + count + length

    def write(self, data: bytes) -> None:
        if len(data) > MAX_FRAME:
            fail("单条记录过大，无法建立备份", 413)
        length = struct.pack(">I", len(data))
        nonce, aad = self.params(length)
        encrypted = self.cipher.encrypt(nonce, data, aad)
        self.file.write(length)
        self.file.write(encrypted)
        self.digest.update(length)
        self.digest.update(encrypted)

    def write_json(self, data: object) -> None:
        self.write(canonical(data).encode())

    def read(self) -> bytes:
        length = self.file.read(4)
        if len(length) != 4:
            invalid()
        size = struct.unpack(">I", length)[0]
        if size > MAX_FRAME:
            invalid()
        nonce, aad = self.params(length)
        raw = self.file.read(size + 16)
        if len(raw) != size + 16:
            invalid()
        return self.cipher.decrypt(nonce, raw, aad)

    def read_json(self):
        return json.loads(self.read())


def object_keys(db: DB) -> list[str]:
    return [r[0] for r in db.execute(
        "SELECT sha256 FROM versions UNION SELECT sha256 FROM intake UNION SELECT sha256 FROM resources WHERE sha256<>'' UNION SELECT eml_sha256 FROM deliveries WHERE eml_sha256<>'' ORDER BY 1"
    )]


def no_inflight(db: DB) -> None:
    if db.execute("SELECT 1 FROM deliveries WHERE status='sending'").fetchone():
        fail("有交付正在发送，请完成后再备份或恢复", 409)


def write_snapshot(db: DB, cfg: Settings, file: BinaryIO, key: bytes, *, rescue: bool = False) -> Row:
    no_inflight(db)
    chain = verify_audit(db)
    if not chain["ok"] and not rescue:
        fail("审计链未通过校验，请先核对现有数据", 409)
    frames = Frames(file, key, writing=True)
    manifest = dict(format="nexus.backup.v4", created_at=now(), head=chain["head"], demo=cfg.demo,
                    counts={t: db.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in TABLES})
    frames.write_json(manifest)
    for table in TABLES:
        for row in db.execute(f"SELECT * FROM {table} ORDER BY rowid"):
            frames.write_json(list(row))
    healthy = bool(chain["ok"])
    for sha in object_keys(db):
        path = object_path(cfg, sha)
        if not path.is_file():
            if not rescue:
                fail("现有文件缺失，无法生成完整备份", 409)
            healthy = False
            frames.write_json(dict(sha256=sha, size=-1))
            continue
        frames.write_json(dict(sha256=sha, size=path.stat().st_size))
        h = hashlib.sha256()
        with path.open("rb") as src:
            while block := src.read(MIB):
                h.update(block)
                frames.write(block)
        if h.hexdigest() != sha:
            if not rescue:
                fail("现有文件指纹异常，无法生成完整备份", 409)
            healthy = False
    frames.write(b"")
    file.flush()
    os.fsync(file.fileno())
    return dict(created_at=manifest["created_at"], head=chain["head"], verified=healthy,
                sha256=frames.digest.hexdigest())


def local_path(cfg: Settings, key: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{32}", key):
        missing()
    path = cfg.backups / (key + ".nxb")
    if not path.is_file() or path.is_symlink():
        missing()
    return path


def register(cfg: Settings, path: Path, info: Row, prefix: str) -> str:
    key = uid()
    name = f"nexus-{prefix}-{info['created_at'][:10]}-{key[:8]}.nxb"
    meta = dict(id=key, name=name, size=path.stat().st_size, **info)
    with temporary(cfg) as record:
        with record.open("wb") as fp:
            fp.write(canonical(meta).encode())
            fp.flush()
            os.fsync(fp.fileno())
        os.replace(path, cfg.backups / (key + ".nxb"))
        os.replace(record, cfg.backups / (key + ".json"))
    return key


def capture(db: DB, cfg: Settings, secret: bytes, *, rescue: bool = False) -> tuple[str, Row]:
    with temporary(cfg) as path:
        with path.open("wb") as fp:
            info = write_snapshot(db, cfg, fp, secret, rescue=rescue)
        return register(cfg, path, info, "before-restore" if rescue else "backup"), info


def valid_rows(db: DB) -> None:
    """Validate invariants beyond SQL FKs before promoting a restored snapshot."""
    if db.execute("PRAGMA foreign_key_check").fetchone() or db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
        invalid()
    if db.execute("SELECT 1 FROM deliveries WHERE status='sending'").fetchone():
        invalid()
    for table in BUSINESS:
        if db.execute(f"SELECT 1 FROM {table} WHERE archived NOT IN (0,1)").fetchone():
            invalid()
    for table in ("contacts", "opportunities", "contracts", "projects", "entries", "deliveries", "documents", "followups"):
        columns = {x[1] for x in db.execute(f"PRAGMA table_info({table})")}
        for column, other in (("project_id", "projects"), ("opportunity_id", "opportunities"),
                              ("contract_id", "contracts")):
            if column in columns:
                if db.execute(
                    f"SELECT 1 FROM {table} a JOIN {other} b ON a.{column}=b.id WHERE a.customer_id<>b.customer_id"
                ).fetchone():
                    invalid()
    for table in ("contracts", "documents"):
        if db.execute(
            f"SELECT 1 FROM {table} t JOIN projects p ON t.project_id=p.id "
            "WHERE t.opportunity_id IS NOT p.opportunity_id"
        ).fetchone():
            invalid()
    if db.execute(
        "SELECT 1 FROM contracts c LEFT JOIN projects p ON c.project_id=p.id "
        "WHERE (c.status='signed')<>(c.project_id IS NOT NULL) OR (p.id IS NOT NULL AND p.contract_id<>c.id)"
    ).fetchone():
        invalid()
    if db.execute("SELECT 1 FROM projects p JOIN contracts c ON p.contract_id=c.id WHERE c.project_id IS NOT p.id").fetchone():
        invalid()
    if db.execute(
        "SELECT 1 FROM documents d LEFT JOIN versions v ON d.latest_version_id=v.id "
        "WHERE v.id IS NULL OR v.document_id<>d.id OR "
        "v.version<>(SELECT max(version) FROM versions z WHERE z.document_id=d.id)"
    ).fetchone():
        invalid()
    if db.execute(
        "SELECT 1 FROM sync_refs s JOIN documents d ON d.id=s.document_id WHERE s.project_id IS NOT d.project_id"
    ).fetchone():
        invalid()
    if db.execute("SELECT 1 FROM versions v LEFT JOIN annotations a ON a.version_id=v.id WHERE a.version_id IS NULL").fetchone():
        invalid()
    if db.execute("""
        SELECT 1 FROM intake i LEFT JOIN versions v ON v.id=i.version_id
        LEFT JOIN documents d ON d.id=v.document_id LEFT JOIN entries e ON e.id=i.entry_id
        WHERE (i.status='archived' AND (i.project_id IS NOT d.project_id OR i.sha256<>v.sha256 OR i.size<>v.size))
        OR (i.entry_id IS NOT NULL AND (e.project_id IS NOT i.project_id OR e.kind<>'invoice'
            OR NOT EXISTS(SELECT 1 FROM json_each(e.version_ids) j WHERE j.value=i.version_id)))
        OR (i.locked_project_id IS NOT NULL AND i.scoped_customer_id IS NOT
            (SELECT customer_id FROM projects WHERE id=i.locked_project_id))
        OR i.size>12582912""").fetchone():
        invalid()
    if db.execute("SELECT 1 FROM intake_notes n JOIN intake i ON n.intake_id=i.id WHERE n.identity_hash<>i.identity_hash").fetchone():
        invalid()
    if db.execute("""SELECT 1 FROM intake_commands c JOIN intake i ON c.intake_id=i.id
                     WHERE c.identity_hash<>i.identity_hash OR i.source<>'feishu_dm'
                       OR (c.outcome='archived' AND i.status<>'archived')""").fetchone():
        invalid()
    for row in db.execute("SELECT * FROM intake"):
        if not HEX.fullmatch(row["sha256"]) or not HEX.fullmatch(row["identity_hash"]):
            invalid()
        safe_name(row["name"])
    user_ids = {r[0] for r in db.execute("SELECT id FROM users")}
    for r in db.execute("SELECT grant_ids FROM customers"):
        grants = json.loads(r[0])
        if not isinstance(grants, list) or any(k not in user_ids for k in grants):
            invalid()
    vids = {}
    for row in db.execute("SELECT v.*,d.customer_id FROM versions v JOIN documents d ON d.id=v.document_id"):
        safe_name(row["name"])
        if not HEX.fullmatch(row["sha256"]) or row["size"] <= 0:
            invalid()
        vids[row["id"]] = row["customer_id"]
    for table in ("followups", "deliveries", "entries", "contracts"):
        for item in db.execute(f"SELECT * FROM {table}"):
            linked = [item["version_id"]] if table == "contracts" else json.loads(item["version_ids"])
            if not isinstance(linked, list) or any(vids.get(k) != item["customer_id"] for k in linked):
                invalid()
            if table == "deliveries":
                validate_email(item["to_email"])
                validate_email(item["cc_email"])
                if (not linked or (item["status"] == "sent" and not HEX.fullmatch(item["eml_sha256"]))
                        or item["mode"] not in ("local", "smtp")):
                    invalid()


def load_snapshot(db: DB, cfg: Settings, source: Path, secret: bytes, dest: Path | None) -> Row:
    """Build an isolated trusted-schema database and validate every referenced object."""
    db.executescript(SCHEMA)
    db.execute("BEGIN")
    db.execute("PRAGMA defer_foreign_keys=ON")
    for role in ("sales", "ops", "boss"):
        db.execute("INSERT INTO users VALUES(?,?,?,?,?)", (role, role, role, role, ""))
    with source.open("rb") as fp:
        frames = Frames(fp, secret, writing=False)
        manifest = frames.read_json()
        if manifest["format"] not in SNAPSHOTS or not HEX.fullmatch(manifest["head"]):
            invalid()
        if manifest["demo"] is not cfg.demo:
            fail("演示数据和正式数据不能互相恢复，请使用对应模式的工作区", 409)
        if datetime.fromisoformat(manifest["created_at"]).tzinfo is None:
            invalid()
        for table in SNAPSHOTS[manifest["format"]]:
            count = manifest["counts"][table]
            if type(count) is not int or not 0 <= count <= 10_000_000:
                invalid()
            shape = list(db.execute(f"PRAGMA table_info({table})"))
            sql = f"INSERT INTO {table} VALUES ({','.join('?' for _ in shape)})"
            for _ in range(count):
                record = frames.read_json()
                if not isinstance(record, list) or len(record) != len(shape):
                    invalid()
                for field, value in zip(shape, record, strict=True):
                    if value is None:
                        if field["pk"] or field["notnull"]:
                            invalid()
                    elif field["type"] == "TEXT":
                        if not isinstance(value, str):
                            invalid()
                        if field["name"] == "id" and not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", value):
                            invalid()
                    elif type(value) is not int:
                        invalid()
                db.execute(sql, record)
        db.commit()
        valid_rows(db)
        from . import research, radar, workflow
        if not research.valid_snapshot(db) or not radar.valid_snapshot(db) or not workflow.valid_snapshot(db):
            invalid()
        verification = verify_audit(db)
        if not verification["ok"] or verification["head"] != manifest["head"]:
            invalid()
        keys = object_keys(db)
        total = 0
        for sha in keys:
            item = frames.read_json()
            size = item["size"]
            if (not HEX.fullmatch(sha) or item["sha256"] != sha or type(size) is not int
                    or not 0 < size <= MAX_IMPORT):
                invalid()
            if db.execute("SELECT 1 FROM versions WHERE sha256=? AND size<>? UNION ALL SELECT 1 FROM intake WHERE sha256=? AND size<>? UNION ALL SELECT 1 FROM resources WHERE sha256=? AND size<>?", (sha, size, sha, size, sha, size)).fetchone():
                invalid()
            total += size
            h = hashlib.sha256()
            destination = (dest / sha).open("xb") if dest is not None else nullcontext()
            with destination as output:
                while size:
                    block = frames.read()
                    if not block or len(block) > size:
                        invalid()
                    h.update(block)
                    if output is not None:
                        output.write(block)
                    size -= len(block)
                if output is not None:
                    output.flush()
                    os.fsync(output.fileno())
            if h.hexdigest() != sha:
                invalid()
        if frames.read() != b"" or fp.read(1):
            invalid()
        return dict(**verification, objects=len(keys), bytes=total, created_at=manifest["created_at"])


@contextmanager
def checked(cfg: Settings, archive: Path, secret: bytes, *, restore: bool = False) -> Iterator[tuple[DB, Row, Path]]:
    with tempfile.TemporaryDirectory(prefix="restore-", dir=cfg.spool) as folder:
        root = Path(folder)
        db = connect(root / "snapshot.db")
        try:
            try:
                info = load_snapshot(db, cfg, archive, secret, root if restore else None)
            except (InvalidTag, ValueError, IndexError, KeyError, TypeError, RecursionError,
                    OverflowError, sqlite3.IntegrityError, struct.error):
                invalid()
            yield db, info, root
        finally:
            db.close()


def replace_rows(current: DB, candidate: DB) -> None:
    """Atomic restore: intentionally bypass only delete triggers, inside one transaction.

    A failure rolls back both data and DDL. Existing passwords stay local and every
    session and interrupted upload is invalidated before the transaction commits.
    """
    current.execute("PRAGMA defer_foreign_keys=ON")
    for trigger in ("immutable_versions_delete", "immutable_audit_delete", "immutable_surveys_delete"):
        current.execute(f"DROP TRIGGER IF EXISTS {trigger}")
    for table in ("uploads", "sessions", *reversed(TABLES)):
        current.execute(f"DELETE FROM {table}")
    current.execute("DELETE FROM sqlite_sequence WHERE name='audit'")
    for table in TABLES:
        marks = ",".join("?" for _ in candidate.execute(f"PRAGMA table_info({table})"))
        current.executemany(f"INSERT INTO {table} VALUES ({marks})", candidate.execute(
            f"SELECT * FROM {table} ORDER BY rowid"
        ))
    for trigger in ("immutable_versions_delete", "immutable_audit_delete", "immutable_surveys_delete"):
        sql = candidate.execute("SELECT sql FROM sqlite_master WHERE type='trigger' AND name=?", (trigger,)).fetchone()[0]
        current.execute(sql)
    if current.execute("PRAGMA foreign_key_check").fetchone() or not verify_audit(current)["ok"]:
        invalid()


@router.get("")
def list_archives(request: Request):
    cfg = request.app.state.cfg
    with workspace(request, boss=True):
        items = []
        for path in sorted(cfg.backups.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
            if not re.fullmatch(r"[0-9a-f]{32}", path.stem) or path.is_symlink():
                continue
            try:
                info = json.loads(path.read_text("utf-8"))
                if info["id"] == path.stem:
                    info["size"] = local_path(cfg, path.stem).stat().st_size
                    items.append(info)
            except (KeyError, ValueError, TypeError, OSError, HTTPException):
                continue
    return {"items": items}


@router.post("")
def create(request: Request, data: dict):
    cfg = request.app.state.cfg
    with workspace(request, boss=True) as (db, _):
        key, info = capture(db, cfg, password(data.get("passphrase")))
    with workspace(request, write=True, boss=True) as (db, user):
        audit(db, user, "创建加密备份", "backups", key, f"快照摘要 {info['head']}")
    return {"id": key}


@router.get("/{key}/download")
def download(request: Request, key: str):
    cfg = request.app.state.cfg
    with workspace(request, write=True, boss=True) as (db, user):
        path = local_path(cfg, key)
        audit(db, user, "下载备份", "backups", key, "导出加密快照")
    return FileResponse(path, media_type="application/octet-stream", filename=f"nexus-{key}.nxb")


@router.post("/{key}/check")
def check(request: Request, key: str, data: dict):
    cfg = request.app.state.cfg
    with workspace(request, boss=True):
        path = local_path(cfg, key)
    with checked(cfg, path, password(data.get("passphrase"))) as (_, info, _):
        with workspace(request, write=True, boss=True) as (db, user):
            audit(db, user, "隔离恢复校验", "backups", key, f"验证通过 · {info['objects']} 个实体")
        return info


@router.post("/import")
def import_backup(request: Request, file: Annotated[UploadFile, File()], passphrase: Annotated[str, Form()]):
    cfg = request.app.state.cfg
    with workspace(request, boss=True):
        secret = password(passphrase)
    with temporary(cfg) as path:
        sha, _ = write_file(path, file.file, MAX_IMPORT)
        with checked(cfg, path, secret) as (_, info, _):
            with workspace(request, write=True, boss=True) as (db, user):
                key = register(cfg, path, dict(created_at=info["created_at"], head=info["head"], verified=True, sha256=sha), "import")
                audit(db, user, "导入加密备份", "backups", key, f"快照摘要 {info['head']}")
                return {"id": key}


@router.post("/{key}/restore")
def restore(request: Request, key: str, data: dict):
    cfg = request.app.state.cfg
    with workspace(request, boss=True):
        if data.get("confirm") != "恢复":
            fail("请明确输入“恢复”以覆盖当前业务数据")
        secret = password(data.get("passphrase"))
        path = local_path(cfg, key)
    with checked(cfg, path, secret, restore=True) as (candidate, info, root):
        with workspace(request, write=True, boss=True) as (db, user):
            no_inflight(db)
            prior = audit_head(db)
            safety, extra = capture(db, cfg, secret, rescue=True)
            for sha in object_keys(candidate):
                publish(cfg, root / sha, sha, restore=True)
            replace_rows(db, candidate)
            detail = f"恢复到 {info['head']} · 恢复前摘要 {prior} · 安全备份 {safety}"
            if not extra["verified"]:
                detail += " · 原数据已有损坏，安全备份仅作留存"
            audit(db, user, "恢复工作区", "backups", key, detail)
    return {"id": key, "safety_id": safety, "safety_complete": extra["verified"]}
