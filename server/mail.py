"""Delivery evidence. The exact bytes kept in storage are the bytes sent via TLS.

Local mode never opens a network connection. SMTP mode is opt-in only and its
successful state means the configured server accepted every envelope recipient.
"""
from __future__ import annotations

import smtplib
import ssl
from datetime import datetime
from email.message import EmailMessage
from email.parser import BytesParser
from email.policy import SMTP, default
from email.utils import format_datetime, make_msgid

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse

from .business import (
    check_current,
    fields,
    ids,
    same_parent,
    save,
    text,
    validate_email,
    versions,
)
from .config import MIB, Settings
from .objects import available, hash_file, object_path, save_bytes
from .controls import require_unfinished
from .store import (
    DB,
    Row,
    User,
    audit,
    authorized,
    digest,
    fail,
    get,
    now,
    raw,
    transaction,
    update,
    workspace,
)

router = APIRouter(prefix="/api")


def attachments(db: DB, cfg: Settings, user: User, cid: str, keys: object) -> list[Row]:
    items = [get(db, "versions", v) for v in versions(db, user, cid, keys, required=True)]
    if sum(item["size"] for item in items) > cfg.max_mail_bytes:
        fail(f"附件合计不能超过 {cfg.max_mail_bytes // MIB} MB，请拆分批次", 413)
    return items


def compose(cfg: Settings, delivery: Row, items: list[Row], timestamp: str) -> tuple[bytes, str]:
    to, cc = delivery["to_email"], delivery["cc_email"]
    for address in (to, cc, cfg.from_email):
        validate_email(address)
    if to.casefold() == cc.casefold():
        fail("收件人与统一留档邮箱须不同")
    msg = EmailMessage(policy=SMTP)
    mid = make_msgid(domain=cfg.from_email.rsplit("@", 1)[1])
    msg["Message-ID"] = mid
    msg["Date"] = format_datetime(datetime.fromisoformat(timestamp))
    msg["From"] = cfg.from_email
    msg["To"] = to
    msg["Cc"] = cc
    msg["Subject"] = delivery["title"]
    msg["X-Nexus-Delivery"] = delivery["id"]
    msg["X-Nexus-Mode"] = delivery["mode"]
    msg.set_content(delivery["body"] or "请查收随附交付文件。", charset="utf-8")
    for item in items:
        path = available(cfg, item["sha256"])
        if path.stat().st_size != item["size"] or item["size"] > cfg.max_mail_bytes:
            fail("附件大小变化，发送已暂停，请核验文件", 409)
        content = path.read_bytes()
        if digest(content) != item["sha256"]:
            fail("附件指纹变化，发送已暂停，请核验文件", 409)
        mime = item["mime"] if "/" in item["mime"] else "application/octet-stream"
        major, minor = mime.split("/", 1)
        if major in ("message", "multipart"):
            # Treat nested mail/archives as opaque bytes, never as extra MIME parts.
            major, minor = "application", "octet-stream"
        msg.add_attachment(content, maintype=major, subtype=minor, filename=item["name"], cte="base64")
        part = msg.get_payload()[-1]
        part["X-Nexus-Version"] = f"{item['id']}; v={item['version']}"
        part["X-Nexus-SHA256"] = item["sha256"]
    return msg.as_bytes(), mid


def transport(cfg: Settings, body: bytes, to: str, cc: str) -> str:
    """No retries. A partial SMTP success requires human reconciliation."""
    if cfg.mail_mode == "local":
        return ""
    context = ssl.create_default_context()
    if cfg.smtp_tls == "ssl":
        client = smtplib.SMTP_SSL(cfg.smtp_host, cfg.smtp_port, timeout=20, context=context)
    else:
        client = smtplib.SMTP(cfg.smtp_host, cfg.smtp_port, timeout=20)
    try:
        if cfg.smtp_tls == "starttls":
            client.starttls(context=context)
        if cfg.smtp_username:
            client.login(cfg.smtp_username, cfg.smtp_password)
        refused = client.sendmail(cfg.from_email, [to, cc], body)
        if refused:
            return "部分邮箱被拒收，其他邮箱可能已接受，请先人工核对邮件，避免重复发送"
        return ""
    finally:
        # A disconnected QUIT does not invalidate an already accepted message.
        try:
            client.quit()
        except (OSError, smtplib.SMTPException):
            client.close()


def send_detail(item: Row, files: list[Row], mid: str, sha: str) -> str:
    descriptions = "、".join(f"{f['name']} V{f['version']} ({f['id']})" for f in files)
    return (f"{item['title']} · {item['to_email']} · 抄送 {item['cc_email']} · {descriptions}"
            f" · Message-ID {mid} · EML SHA-256 {sha}")


@router.post("/deliveries")
@router.post("/deliveries/{key}")
def delivery(request: Request, data: dict, key: str = ""):
    cfg = request.app.state.cfg
    with workspace(request, write=True, manager=True) as (db, user):
        old = authorized(db, user, "deliveries", key, active=True) if key else {}
        if old:
            check_current(old, data)
            same_parent(data, old, "customer_id", "project_id")
            if old["status"] not in ("draft", "failed"):
                fail("已发送或正在发送的交付不能更改，请另建批次", 409)
        pid = old.get("project_id") or text(data, "project_id", True)
        cid = authorized(db, user, "projects", pid, active=True)["customer_id"]
        require_unfinished(db, pid)
        values = fields(data, "title to_email body due_date", "title to_email", creating=not old)
        if (values.get("to_email") or old.get("to_email", "")).casefold() == cfg.archive_email.casefold():
            fail("收件人与统一留档邮箱须不同")
        if not old or "version_ids" in data:
            values["version_ids"] = [v["id"] for v in attachments(db, cfg, user, cid, data.get("version_ids"))]
        if not old:
            values.update(customer_id=cid, project_id=pid)
        values.update(status="draft", cc_email=cfg.archive_email, user_id=user["id"],
                      mode=cfg.mail_mode, message_id="", eml_sha256="", error="")
        return save(db, user, "deliveries", old, values, values.get("title") or old["title"])


@router.post("/deliveries/{key}/send")
def send(request: Request, key: str, data: dict):
    cfg = request.app.state.cfg
    with workspace(request, write=True, manager=True) as (db, user):
        item = authorized(db, user, "deliveries", key)
        if ids(data.get("version_ids")) != item["version_ids"]:
            fail("交付附件已变更，请重新核对版本", 409)
        if item["status"] == "sent":
            return {"id": key}
        authorized(db, user, "deliveries", key, active=True)
        require_unfinished(db, item["project_id"])
        check_current(item, data)
        if item["status"] == "sending":
            fail("交付正在发送，请勿重复操作", 409)
        if item["status"] == "failed":
            fail("请先核对上次投递结果，确认未发出后编辑并保存草稿再试", 409)
        if item["mode"] != cfg.mail_mode or item["cc_email"] != cfg.archive_email:
            fail("发件配置已变化，请重新核对并保存草稿", 409)
        files = attachments(db, cfg, user, item["customer_id"], item["version_ids"])
        body, mid = compose(cfg, item, files, now())
        sha = save_bytes(cfg, body)
        update(db, "deliveries", key, dict(status="sending", message_id=mid, eml_sha256=sha,
               user_id=user["id"], error=""))
        audit(db, user, "锁定交付版本", "deliveries", key, send_detail(item, files, mid, sha))
    # Never hold the SQLite writer during a network call. An interrupted
    # process leaves a sending record, which is reconciled on next startup.
    try:
        error = transport(cfg, body, item["to_email"], item["cc_email"])
    except smtplib.SMTPRecipientsRefused:
        error = "邮件服务器拒绝了所有收件人，请检查地址或发件配置"
    except smtplib.SMTPAuthenticationError:
        error = "邮件服务器认证失败，请检查发件配置"
    except Exception:
        error = "邮件投递未确认，请核对发件服务和留档邮箱，避免重复发送"
    with transaction(cfg.db) as db:
        current = get(db, "deliveries", key)
        if current["message_id"] != mid or current["status"] != "sending":
            fail("交付状态变化，请人工核对发送结果", 409)
        if error:
            update(db, "deliveries", key, dict(status="failed", error=error))
            audit(db, user, "交付未确认", "deliveries", key, error + f" · {mid}")
        else:
            update(db, "deliveries", key, dict(status="sent", sent_at=now()))
            action = "本地模拟发送" if cfg.mail_mode == "local" else "邮件服务已接受"
            audit(db, user, action, "deliveries", key, send_detail(item, files, mid, sha))
    if error:
        fail(error, 502)
    return {"id": key}


@router.get("/deliveries/{key}/eml")
def eml(request: Request, key: str):
    with workspace(request, write=True) as (db, user):
        item = authorized(db, user, "deliveries", key)
        if item["status"] != "sent":
            fail("尚无已发送的邮件凭证", 409)
        sha = raw(db, "deliveries", key)["eml_sha256"]
        path = available(request.app.state.cfg, sha)
        if hash_file(path) != sha:
            fail("邮件凭证文件指纹不符，请从备份恢复", 409)
        audit(db, user, "下载邮件凭证", "deliveries", key, item["message_id"])
    return FileResponse(path, media_type="message/rfc822", filename=f"交付凭证-{key[:12]}.eml",
                        headers={"Content-Security-Policy": "sandbox; default-src 'none'"})


def reconcile(cfg: Settings) -> None:
    """The service runs as a single instance for a given data directory."""
    with transaction(cfg.db) as db:
        for item in db.execute("SELECT * FROM deliveries WHERE status='sending'").fetchall():
            error = "服务中断，邮件最终状态未确认，请核对留档邮箱，避免重复发送"
            update(db, "deliveries", item["id"], dict(status="failed", error=error))
            audit(db, item["user_id"], "投递中断", "deliveries", item["id"], error)


def verify_message(cfg: Settings, delivery: Row, sha: str, files: list[Row]) -> Row:
    """Compare original MIME bytes with the pinned version records, never the latest file."""
    checks = [dict(version_id=f["id"], name=f["name"], sha256="", ok=False) for f in files]
    result = dict(ok=False, eml_ok=False, headers_ok=False, attachments=checks)
    path = object_path(cfg, sha)
    try:
        # An installation can lower its current limit after earlier, larger deliveries.
        # Bound parsing to the largest supported historical envelope (100 MiB raw).
        if not path.is_file() or not 0 < path.stat().st_size <= 160 * MIB:
            return result
        raw_message = path.read_bytes()
        result["eml_ok"] = digest(raw_message) == sha
        message = BytesParser(policy=default).parsebytes(raw_message)
        headers = {
            "To": delivery["to_email"], "Cc": delivery["cc_email"], "Message-ID": delivery["message_id"],
            "Subject": delivery["title"], "X-Nexus-Delivery": delivery["id"], "X-Nexus-Mode": delivery["mode"],
        }
        result["headers_ok"] = (
            not message.defects and not message.get_all("Bcc")
            and all([str(h) for h in message.get_all(k, [])] == [v] for k, v in headers.items())
        )
        attachments = list(message.iter_attachments())
        for file, part, check in zip(files, attachments, checks, strict=False):
            content = part.get_payload(decode=True)
            if not isinstance(content, bytes):
                continue
            actual = digest(content)
            check["sha256"] = actual
            check["ok"] = (
                not part.defects and actual == file["sha256"] and len(content) == file["size"]
                and part.get_filename() == file["name"] and part.get_content_disposition() == "attachment"
                and str(part.get("X-Nexus-Version", "")).strip() == f"{file['id']}; v={file['version']}"
                and str(part.get("X-Nexus-SHA256", "")).strip() == actual
            )
        result["ok"] = (result["eml_ok"] and result["headers_ok"] and len(attachments) == len(files)
                        and bool(files) and all(check["ok"] for check in checks))
    except Exception:
        # Malformed local evidence is a failed verification, never an implicit success.
        result["ok"] = False
    return result


@router.get("/deliveries/{key}/verify")
def verify_delivery(request: Request, key: str):
    with workspace(request) as (db, user):
        item = authorized(db, user, "deliveries", key)
        if item["status"] != "sent":
            fail("尚无已发送的邮件凭证", 409)
        sha = raw(db, "deliveries", key)["eml_sha256"]
        files = [authorized(db, user, "versions", vid) for vid in item["version_ids"]]
    return verify_message(request.app.state.cfg, item, sha, files)
