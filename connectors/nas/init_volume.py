"""Check a dedicated, pre-mounted directory. Only --init writes a new volume marker."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import re
import secrets
import stat

MARKER = ".nexus-volume"


def identify(path: Path, *, initialize: bool = False) -> str:
    if os.name != "posix" or not hasattr(os, "O_NOFOLLOW"):
        raise ValueError("请在 Linux 或 macOS 的挂载主机上操作。")
    if (not path.is_absolute() or len(path.parts) < 3 or ".." in path.parts or
            any(ord(c) < 32 for c in str(path)) or path.resolve(strict=True) != path):
        raise ValueError("请使用专用目录的真实绝对路径，禁止使用链接、根目录或上级路径。")
    root = os.open(path, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
    try:
        if initialize:
            with os.scandir(root) as entries:
                if next(entries, None) is not None:
                    raise ValueError("只允许初始化空目录。已登记的目录请去掉 --init 进行只读核对。")
            value = secrets.token_hex(16)
            flags = os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_WRONLY
            with os.fdopen(os.open(MARKER, flags, 0o600, dir_fd=root), "wb") as f:
                f.write((value + "\n").encode())
                f.flush()
                os.fsync(f.fileno())
        read_options = os.O_NOFOLLOW | os.O_RDONLY | os.O_NONBLOCK
        with os.fdopen(os.open(MARKER, read_options, dir_fd=root), "rb") as f:
            info = os.fstat(f.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ValueError("卷标识必须是独立的常规文件。")
            found = f.read(65)
        if not re.fullmatch(rb"[a-f0-9]{32}\n?", found):
            raise ValueError("已有卷标识格式无效。请核对目录，勿覆盖原始标识。")
        current = found.strip().decode("ascii")
        if initialize and current != value:
            raise ValueError("回读与初始化值不符，暂停使用该目录。")
        return current
    finally:
        os.close(root)


def main():
    parser = argparse.ArgumentParser(description="核对已挂载的备份专用目录。默认只读，不连接群晖管理接口。")
    parser.add_argument("directory", type=Path, help="管理员已核对的空目录或已登记目录的绝对路径")
    parser.add_argument("--init", action="store_true", help="在空目录内独占新建 .nexus-volume")
    args = parser.parse_args()
    try:
        token = identify(args.directory, initialize=args.init)
    except (OSError, ValueError, RuntimeError) as exc:
        parser.error(str(exc) if isinstance(exc, ValueError) else "无法核对卷标识，请检查目录、挂载、文件类型和权限。")
    print("卷标识已核对。请另行确认共享目录所属的真实设备。")
    print("NEXUS_NAS_DIR=" + str(args.directory))
    print("NEXUS_NAS_VOLUME_ID=" + token)
    print("NEXUS_NAS_MIB_PER_SEC=8")


if __name__ == "__main__":
    main()
