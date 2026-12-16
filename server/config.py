"""Runtime settings. No external services are enabled without explicit opt-in."""
from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
MIB = 1 << 20


def _number(env: Mapping[str, str], key: str, default: int, lo: int, hi: int) -> int:
    try:
        value = int(env.get(key, "") or default)
        if not lo <= value <= hi:
            raise ValueError
        return value
    except ValueError:
        raise ValueError(f"{key} 需为 {lo} 至 {hi} 的整数") from None


@dataclass(frozen=True)
class Settings:
    data: Path
    static: Path
    demo: bool
    max_file_bytes: int
    max_mail_bytes: int
    session_hours: int
    trusted_hosts: tuple[str, ...]
    archive_email: str
    from_email: str
    mail_mode: str
    smtp_host: str
    smtp_port: int
    smtp_tls: str
    smtp_username: str
    smtp_password: str
    cookie_secure: bool
    ai_enabled: bool

    @property
    def db(self) -> Path:
        return self.data / "nexus.sqlite3"

    @property
    def spool(self) -> Path:
        return self.data / "staging"

    @property
    def blobs(self) -> Path:
        return self.data / "objects"

    @property
    def backups(self) -> Path:
        return self.data / "backups"

    @classmethod
    def read(cls, app_dir: str | Path | None = None, env: Mapping[str, str] | None = None) -> Settings:
        e = os.environ if env is None else env
        data = Path(app_dir or e.get("NEXUS_DATA_DIR") or BASE / "data").resolve()
        static = Path(e.get("NEXUS_STATIC_DIR") or BASE / "web" / "dist").resolve()
        if data.is_relative_to(static) or static.is_relative_to(data):
            raise RuntimeError("数据目录和静态资源目录不能相同或嵌套")
        mode = e.get("NEXUS_MAIL_MODE", "local").lower()
        tls = e.get("NEXUS_SMTP_TLS", "ssl").lower()
        if mode not in {"local", "smtp"}:
            raise ValueError("NEXUS_MAIL_MODE 仅支持 local 或 smtp")
        if tls not in {"ssl", "starttls"}:
            raise ValueError("NEXUS_SMTP_TLS 仅支持 ssl 或 starttls")
        if mode == "smtp" and not all(e.get(k, "").strip() for k in (
            "NEXUS_SMTP_HOST", "NEXUS_MAIL_FROM", "NEXUS_ARCHIVE_EMAIL"
        )):
            raise RuntimeError("启用 SMTP 时必须明确指定主机、发送邮箱和留档邮箱")
        hosts = tuple(dict.fromkeys(
            x.strip().lower() for x in e.get(
                "NEXUS_ALLOWED_HOSTS", "localhost,127.0.0.1,[::1],testserver"
            ).split(",") if x.strip()
        ))
        if not hosts:
            raise ValueError("请配置 NEXUS_ALLOWED_HOSTS")
        return cls(
            data=data,
            static=static,
            demo=e.get("NEXUS_DEMO", "1").lower() in {"1", "true", "on", "yes"},
            max_file_bytes=_number(e, "NEXUS_MAX_FILE_MB", 1024, 1, 65536) * MIB,
            max_mail_bytes=_number(e, "NEXUS_MAX_MAIL_MB", 18, 1, 100) * MIB,
            session_hours=_number(e, "NEXUS_SESSION_HOURS", 12, 1, 168),
            trusted_hosts=hosts,
            archive_email=e.get("NEXUS_ARCHIVE_EMAIL", "archive@example.test").strip(),
            from_email=e.get("NEXUS_MAIL_FROM", "delivery@example.test").strip(),
            mail_mode=mode,
            smtp_host=e.get("NEXUS_SMTP_HOST", "").strip(),
            smtp_port=_number(e, "NEXUS_SMTP_PORT", 465 if tls == "ssl" else 587, 1, 65535),
            smtp_tls=tls,
            smtp_username=e.get("NEXUS_SMTP_USERNAME", ""),
            smtp_password=e.get("NEXUS_SMTP_PASSWORD", ""),
            ai_enabled=e.get("NEXUS_AI_ENABLED", "0").lower() in {"1", "true", "on", "yes"},
            cookie_secure=e.get("NEXUS_SECURE_COOKIES", "0").lower() in {"1", "true", "on", "yes"},
        )

    def initialize(self) -> None:
        for path in (self.data, self.blobs, self.spool, self.backups):
            path.mkdir(mode=0o700, parents=True, exist_ok=True)
