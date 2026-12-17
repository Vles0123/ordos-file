"""One-way, opt-in archival of an encrypted Nexus backup to a mounted volume.

No UNC credentials, remote login, arbitrary paths or user-selected filenames.
A transfer never holds a database transaction during network filesystem I/O.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterator

from fastapi import APIRouter, Request

from . import backup
from .config import MIB, Settings
from .store import audit, fail, now, transaction, uid, workspace

router = APIRouter(prefix="/api/nas")
MARKER = ".nexus-volume"
ID = re.compile(r"[0-9a-f]{32}")
BLOCK = 512 * 1024


class VolumeError(Exception):
    """Only fixed public messages may reach the browser."""


class Paused(Exception):
    pass


@dataclass(frozen=True)
class Target:
    path: Path
    volume: str
    rate: int


def target_from_env() -> Target | None:
    raw = os.getenv("NEXUS_NAS_DIR", "")
    volume = os.getenv("NEXUS_NAS_VOLUME_ID", "")
    speed = os.getenv("NEXUS_NAS_MIB_PER_SEC", "8") or "8"
    if not raw and not volume:
        return None
    if (os.name != "posix" or not hasattr(os, "O_NOFOLLOW") or not Path(raw).is_absolute()
            or ".." in Path(raw).parts or not ID.fullmatch(volume)
            or not re.fullmatch(r"[0-9]{1,3}", speed) or not 1 <= int(speed) <= 512):
        raise VolumeError("请核对挂载目录、卷标识和限速设置，使用 Linux 或 macOS 服务。")
    return Target(Path(raw), volume, int(speed))


@contextmanager
def directory(path: str | Path, parent: int | None = None) -> Iterator[int]:
    fd = os.open(path, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY, dir_fd=parent)
    try:
        yield fd
    finally:
        os.close(fd)


def exists(parent: int, name: str) -> bool:
    try:
        os.stat(name, dir_fd=parent, follow_symlinks=False)
    except FileNotFoundError:
        return False
    return True


def regular(parent: int, name: str, *, create: bool = False, append: bool = False):
    flags = os.O_RDWR if create or append else os.O_RDONLY
    if create:
        flags |= os.O_CREAT | os.O_EXCL
    fd = os.open(name, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600, dir_fd=parent)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise VolumeError("检测到非独立常规文件，已停止转存。")
        return os.fdopen(fd, "r+b" if create or append else "rb", buffering=0)
    except BaseException:
        os.close(fd)
        raise


@contextmanager
def mount(cfg: Settings, dst: Target):
    raw = dst.path
    if (len(raw.parts) < 3 or raw.resolve(strict=True) != raw or
            any(raw.is_relative_to(p) or p.is_relative_to(raw) for p in (cfg.data, cfg.static))):
        raise VolumeError("请指定独立的 NAS 专用目录，不能使用链接、业务数据目录或站点目录。")
    with directory(raw) as root:
        try:
            with regular(root, MARKER) as token:
                v = token.read(65)
        except OSError:
            raise VolumeError("未找到卷标识。请先核对共享目录是否仍已挂载。") from None
        if v not in (dst.volume.encode(), (dst.volume + "\n").encode()):
            raise VolumeError("共享目录与登记的卷标识不一致。")
        yield root


def write_block(f, data: bytes) -> None:
    remaining = memoryview(data)
    while remaining:
        size = f.write(remaining)
        if not size:
            raise VolumeError("共享目录写入未完成，可恢复挂载后重试。")
        remaining = remaining[size:]


def transfer(cfg: Settings, dst: Target, key: str, expected_size: int, expected_sha: str,
             stop: threading.Event, progress: Callable[[str, int], None]) -> tuple[str, bool]:
    """Verify partial prefixes before continuing; publish a complete directory atomically."""
    if not ID.fullmatch(key) or expected_size <= len(backup.MAGIC):
        raise VolumeError("备份编号或大小无效。")
    source = backup.local_path(cfg, key)
    final, partial = "nexus-" + key, ".nexus-" + key + ".partial"
    name, checksum = final + ".nxb", "SHA256SUMS.txt"

    def check():
        if stop.is_set():
            raise Paused

    def throttle(start: float, size: int):
        delay = size / (dst.rate * MIB) - (time.monotonic() - start)
        if delay > 0 and stop.wait(delay):
            raise Paused

    with source.open("rb") as origin, mount(cfg, dst) as root:
        if origin.read(len(backup.MAGIC)) != backup.MAGIC or os.fstat(origin.fileno()).st_size != expected_size:
            raise VolumeError("本机加密备份与登记信息不一致。")
        origin.seek(0)
        ready = exists(root, final)
        pending = final if ready else partial
        if not ready and not exists(root, partial):
            os.mkdir(partial, 0o700, dir_fd=root)
        with directory(pending, root) as dest:
            if set(os.listdir(dest)) - {name, checksum}:
                raise VolumeError("目标内存在其他文件，请由管理员核对，未覆盖原内容。")
            if ready and (not exists(dest, name) or not exists(dest, checksum)):
                raise VolumeError("已有目标不完整，请在 NAS 上单独核对。")
            fresh = not exists(dest, name)
            with regular(dest, name, create=fresh, append=not ready) as out:
                prior = os.fstat(out.fileno()).st_size
                if prior > expected_size or ready and prior != expected_size:
                    raise VolumeError("已有副本长度异常，未覆盖原内容。")
                digest = hashlib.sha256()
                size = 0
                while size < expected_size:
                    check()
                    t = time.monotonic()
                    k = min(BLOCK, (prior if size < prior else expected_size) - size)
                    chunk = origin.read(k)
                    if len(chunk) != k:
                        raise VolumeError("读取本机备份失败，请重新校验。")
                    phase = "checking" if size < prior else "copying"
                    if phase == "checking":
                        if out.read(k) != chunk:
                            raise VolumeError("已写入内容与本机备份不符，未覆盖原内容。")
                    else:
                        write_block(out, chunk)
                    digest.update(chunk)
                    size += k
                    progress(phase, size)
                    throttle(t, k)
                if origin.read(1):
                    raise VolumeError("本机备份在传输中发生变化。")
                if not ready:
                    os.fsync(out.fileno())
            sha = digest.hexdigest()
            if sha != expected_sha:
                raise VolumeError("本机备份与生成时的摘要不一致，未标记为完成。")
            if not ready:
                progress("verifying", 0)
                readback = hashlib.sha256()
                verified = 0
                with regular(dest, name) as copy:
                    while verified < expected_size:
                        check()
                        t = time.monotonic()
                        block = copy.read(min(BLOCK, expected_size - verified))
                        if not block:
                            break
                        readback.update(block)
                        verified += len(block)
                        progress("verifying", verified)
                        throttle(t, len(block))
                    if copy.read(1) or verified != expected_size or sha != readback.hexdigest():
                        raise VolumeError("NAS 副本回读校验失败，未标记为完成。")
            check()
            data = f"{sha}  {name}\n".encode()
            if exists(dest, checksum):
                with regular(dest, checksum) as previous:
                    if previous.read(len(data)+1) != data:
                        raise VolumeError("校验清单不一致，未覆盖原内容。")
            else:
                with regular(dest, checksum, create=True) as verification:
                    write_block(verification, data)
                    os.fsync(verification.fileno())
            # Reopen the path so a dropped or switched mount cannot silently redirect publication.
            with mount(cfg, dst) as current:
                if (not os.path.samestat(os.fstat(current), os.fstat(root)) or
                        not os.path.samestat(os.stat(pending, dir_fd=root, follow_symlinks=False), os.fstat(dest))):
                    raise VolumeError("转存期间共享目录发生变化。")
                if not ready:
                    if exists(root, final):
                        raise VolumeError("同名目标已经存在，未覆盖原内容。")
                    check()
                    os.rename(partial, final, src_dir_fd=root, dst_dir_fd=root)
            return sha, ready


class ArchiveJobs:
    """One job per service. Files remain recoverable across restarts, not browser sessions."""
    def __init__(self, cfg: Settings):
        self.cfg = cfg
        self.error = ""
        try:
            self.dst = target_from_env()
        except VolumeError as exc:
            self.dst = None
            self.error = str(exc)
        self.lock = threading.Lock()
        self.thread: threading.Thread | None = None
        self.stop = threading.Event()
        self.job: dict = {}

    def status(self):
        with self.lock:
            return {"configured": self.dst is not None, "error": self.error,
                    "rate": self.dst.rate if self.dst else 0, "job": self.job.copy() or None}

    def start(self, request: Request, key: str, data: dict):
        cfg = self.cfg
        with self.lock:
            with workspace(request, boss=True, write=True) as (db, user):
                if data != {"confirm": True} or data["confirm"] is not True:
                    fail("请明确确认转存该加密备份。")
                if not self.dst:
                    fail(self.error or "尚未配置 NAS 专用目录。", 409)
                if self.job.get("running"):
                    fail("已有转存任务，请等待完成或暂停后重试。", 409)
                path = backup.local_path(cfg, key)
                meta = path.with_suffix(".json")
                try:
                    info = json.loads(meta.read_text("utf-8")) if not meta.is_symlink() else None
                    size = path.stat().st_size
                    if (not isinstance(info, dict) or info.get("id") != key or info.get("size") != size
                            or info.get("verified") is not True or size <= len(backup.MAGIC)):
                        raise ValueError
                    sha = info.get("sha256")
                    if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{64}", sha):
                        fail("备份没有有效的文件摘要，请重新创建备份或导入原加密包。", 409)
                except (OSError, ValueError):
                    fail("备份信息不完整或原数据异常，请先核对。", 409)
                token = uid()
                audit(db, user, "开始 NAS 转存", "backups", key, f"任务 {token} · {size} 字节")
            self.stop = threading.Event()
            self.job = dict(id=token, backup_id=key, phase="starting", running=True, bytes=0,
                            total=size, message="", started=now(), sha256="", reused=False)
            self.thread = threading.Thread(target=self.run, args=(key, size, sha, user["id"], token, self.dst),
                                           name="nexus-nas-copy", daemon=True)
            try:
                self.thread.start()
            except RuntimeError:
                self.job.update(running=False, phase="failed", message="无法启动转存任务。")
                self.thread = None
                fail("无法启动转存任务。", 503)
            return self.job.copy()

    def cancel(self, token: str):
        with self.lock:
            if not self.job.get("running") or token != self.job["id"]:
                fail("该任务已结束或发生更新。", 409)
            self.stop.set()
            return {"requested": True}

    def step(self, phase: str, size: int):
        with self.lock:
            self.job.update(phase=phase, bytes=size)

    def shutdown(self):
        with self.lock:
            thread = self.thread
            self.stop.set()
        if thread:
            thread.join(2)

    def run(self, key: str, size: int, expected_sha: str, user: str, token: str, dst: Target):
        sha, reused = "", False
        try:
            sha, reused = transfer(self.cfg, dst, key, size, expected_sha, self.stop, self.step)
            phase = "done"
            message = "已有副本与本机一致，未重复写入。" if reused else "加密包已转存，回读校验一致。"
        except Paused:
            phase, message = "paused", "转存已暂停。重新转存同一份备份可核对并续传。"
        except VolumeError as exc:
            phase, message = "failed", str(exc)
        except Exception:
            # Do not leak mount points, hostnames or operating system errors.
            phase, message = "failed", "转存中断。请核对挂载状态、目录权限和剩余空间，恢复后重试。"
        try:
            with transaction(self.cfg.db) as db:
                label = {"done": "完成 NAS 转存", "paused": "暂停 NAS 转存", "failed": "NAS 转存失败"}[phase]
                audit(db, user, label, "backups", key, f"任务 {token} · {message}" + (f" SHA-256 {sha}" if sha else ""))
        except Exception:
            message += " 操作结果未写入审计，请联系管理员核对。"
        finally:
            with self.lock:
                self.job.update(phase=phase, message=message, running=False, sha256=sha, reused=reused, ended=now())


@router.get("/status")
def status(request: Request):
    with workspace(request, boss=True):
        pass
    return request.app.state.nas.status()


@router.post("/backups/{key}", status_code=202)
def create(request: Request, key: str, data: dict):
    return request.app.state.nas.start(request, key, data)


@router.post("/jobs/{token}/pause")
def pause(request: Request, token: str):
    with workspace(request, boss=True):
        pass
    return request.app.state.nas.cancel(token)
