"""Content-addressed file storage. Request paths never become filesystem paths."""
from __future__ import annotations

import hashlib
import io
import mimetypes
import os
import re
import tempfile
import unicodedata
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import BinaryIO

from .config import MIB, Settings
from .store import Row, fail

HEX = re.compile(r"[a-f0-9]{64}")
SAFE_MIME = {
    ".pdf": "application/pdf", ".txt": "text/plain", ".md": "text/plain",
    ".csv": "text/plain", ".log": "text/plain", ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg", ".png": "image/png", ".gif": "image/gif", ".webp": "image/webp",
}
SIGNATURES = {
    "application/pdf": (b"%PDF-",), "image/jpeg": (b"\xff\xd8\xff",),
    "image/png": (b"\x89PNG\r\n\x1a\n",), "image/gif": (b"GIF89a", b"GIF87a"),
    "image/webp": (b"RIFF",),
}


def safe_name(value: str | None) -> str:
    if not isinstance(value, str) or not value.strip():
        fail("需要文件名")
    name = unicodedata.normalize("NFC", value.strip())
    if (name in (".", "..") or "/" in name or "\\" in name
            or any(unicodedata.category(c) in ("Cc", "Cs", "Cf") for c in name)
            or len(name.encode("utf-8")) > 240):
        fail("文件名不可包含路径、控制字符或超过 240 字节")
    return name


def mime_type(name: str) -> str:
    return SAFE_MIME.get(Path(name).suffix.lower()) or mimetypes.guess_type(name)[0] or "application/octet-stream"


def preview_type(path: Path, name: str) -> str:
    mime = SAFE_MIME.get(Path(name).suffix.lower())
    if not mime:
        fail("暂不支持该格式在线预览，请下载后查看", 415)
    with path.open("rb") as f:
        probe = f.read(32)
    if mime in SIGNATURES and not probe.startswith(SIGNATURES[mime]):
        fail("文件内容与扩展名不符，请核验文件", 415)
    if mime == "image/webp" and probe[8:12] != b"WEBP":
        fail("文件内容与扩展名不符，请核验文件", 415)
    return mime


def object_path(cfg: Settings, sha: str) -> Path:
    if not isinstance(sha, str) or not HEX.fullmatch(sha):
        fail("记录内的文件指纹无效", 409)
    return cfg.blobs / sha[:2] / sha


def available(cfg: Settings, sha: str) -> Path:
    path = object_path(cfg, sha)
    if not path.is_file():
        fail("文件实体缺失，请联系管理员从已验证的备份恢复", 409)
    return path


def require_verified(cfg: Settings, version: Row) -> None:
    path = available(cfg, version["sha256"])
    if path.stat().st_size != version["size"] or hash_file(path) != version["sha256"]:
        fail("文件实体与留档版本不一致，请先核验并恢复原件", 409)


def copy_digest(src: BinaryIO, dest: BinaryIO | None = None, limit: int | None = None) -> tuple[str, int]:
    total = 0
    sha = hashlib.sha256()
    while block := src.read(MIB):
        total += len(block)
        if limit is not None and total > limit:
            fail(f"文件超过 {limit // MIB} MB 限制", 413)
        if dest is not None:
            dest.write(block)
        sha.update(block)
    return sha.hexdigest(), total


def hash_file(path: Path) -> str:
    try:
        with path.open("rb") as f:
            return copy_digest(f)[0]
    except OSError:
        return ""


@contextmanager
def temporary(cfg: Settings) -> Iterator[Path]:
    with tempfile.NamedTemporaryFile(dir=cfg.spool, prefix="nexus-", delete=False) as f:
        path = Path(f.name)
    try:
        yield path
    finally:
        path.unlink(missing_ok=True)


def write_file(path: Path, src: BinaryIO, limit: int) -> tuple[str, int]:
    with path.open("wb") as out:
        sha, size = copy_digest(src, out, limit)
        out.flush()
        os.fsync(out.fileno())
        if not size:
            fail("空文件不能存档")
    return sha, size


def publish(cfg: Settings, path: Path, sha: str, *, restore: bool = False) -> Path:
    """Publish a fully written and hashed temporary file on the same volume."""
    target = object_path(cfg, sha)
    target.parent.mkdir(mode=0o700, exist_ok=True)
    if target.exists():
        if hash_file(target) == sha:
            return target
        if not restore:
            fail("库中已有同指纹文件，但实体核验失败，请先从备份恢复", 409)
    os.replace(path, target)
    if hasattr(os, "O_DIRECTORY"):
        fd = os.open(target.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    return target


def save_bytes(cfg: Settings, body: bytes) -> str:
    with temporary(cfg) as temp:
        sha, _ = write_file(temp, io.BytesIO(body), len(body))
        publish(cfg, temp, sha)
    return sha
