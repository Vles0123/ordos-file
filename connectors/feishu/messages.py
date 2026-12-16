"""Select only explicitly authorized material. Parsing here never performs I/O."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass

from .config import Policy, is_id
from .listener import Identity, identify

MIB = 1024 * 1024
FILE_LIMIT = 12 * MIB
MAX_PARTS = 12
MAX_TEXT = 1500
COMMAND = re.compile(r"(?:确认归档|暂不归档) [a-f0-9]{10}")
BUSINESS = re.compile(
    r"客户|供应商|采购|收货方|付款方|开票|发票|票据|合同|协议|交付|出库|入库|项目|商机|订单|回单|凭证|"
    r"收据|回款|收款|付款|退款|对账|结算|验收|运单|磅单|报价|账单|交货|签收|收件|归档|公司|送货|装车|卸车|到货|牧业|农牧|牧场|草业|饲草|[a-zA-Z]+-\d+|"
    r"\b(?:contract|invoice|receipt|payment|project|delivery)\b",
    re.IGNORECASE,
)
EXTENSIONS = {".jpg": "jpg", ".jpeg": "jpg", ".png": "png", ".webp": "webp", ".pdf": "pdf"}


@dataclass(frozen=True, repr=False)
class Resource:
    message_id: str
    key: str
    kind: str
    name: str = ""

    @property
    def part(self) -> str:
        return hashlib.sha256(self.key.encode("ascii")).hexdigest()


@dataclass(frozen=True, repr=False)
class Submission:
    who: Identity
    mode: str
    message_id: str
    sent_at: int
    mentioned: bool
    reply_to: str
    text: str
    resources: tuple[Resource, ...]
    fetch_reply: bool = False

    def allowed(self, policy: Policy) -> bool:
        if self.who.tenant != policy.tenant:
            return False
        if self.mode == "direct":
            return self.who.sender in policy.direct_users and self.who.chat not in policy.groups and not self.fetch_reply
        group = policy.groups.get(self.who.chat)
        return bool(
            self.mode == "group"
            and group
            and self.who.sender in group.users
            and (group.mode == "auto" or self.mentioned)
            and (not self.fetch_reply or (group.read_replied_file and self.reply_to))
        )

    def envelope(self, part: str) -> dict:
        return {
            "channel": "feishu",
            "tenant": self.who.tenant,
            "sender": self.who.sender,
            "chat": self.who.chat,
            "mode": self.mode,
            "id": self.message_id,
            "part": part,
            "mentioned": self.mentioned,
            "sent_at": self.sent_at,
            "reply_to": self.reply_to,
            "text": self.text,
        }


def valid_name(name) -> bool:
    if not isinstance(name, str) or not 1 <= len(name) <= 180 or name != name.strip():
        return False
    if any(c in '/\\:*?"<>|' or unicodedata.category(c) in ("Cc", "Cf", "Cs") for c in name):
        return False
    ext = "." + name.rsplit(".", 1)[-1].lower()
    return ext in EXTENSIONS and not name.startswith(".") and len(name) > len(ext)


def filename(resource: Resource, data: bytes) -> str | None:
    """Require consistent name and signature. Full parsing is the server's job."""
    if not 0 < len(data) <= FILE_LIMIT:
        return None
    if data.startswith(b"%PDF-"):
        kind = "pdf"
    elif data.startswith(b"\xff\xd8\xff"):
        kind = "jpg"
    elif data.startswith(b"\x89PNG\r\n\x1a\n"):
        kind = "png"
    elif data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        kind = "webp"
    else:
        return None
    if resource.kind == "image":
        return None if kind == "pdf" else f"飞书图片-{resource.part[:12]}.{kind}"
    if valid_name(resource.name) and EXTENSIONS["." + resource.name.rsplit(".", 1)[1].lower()] == kind:
        return resource.name
    return None


def _description(value: str) -> str:
    # Drop mention placeholders, never infer an identity from the message body.
    text = re.sub(r"@_user_\d+|@_all\b", " ", value)
    text = " ".join(text.split())
    if len(text) > MAX_TEXT or any(unicodedata.category(c) in ("Cc", "Cf", "Cs") for c in text):
        return ""
    # Commands are allowed only by the exact raw-text branch in parse_event.
    if re.search(r"确认归档|暂不归档", "".join(text.split())):
        return ""
    return text if BUSINESS.search(text) else ""


def _document(message_id: str, body: dict) -> Resource | None:
    key, name = body.get("file_key"), body.get("file_name")
    if not is_id(key) or not valid_name(name) or body.get("is_folder", False) is not False:
        return None
    if "file_size" in body:
        size = str(body["file_size"])
        if not re.fullmatch(r"[0-9]{1,12}", size) or not 0 < int(size) <= FILE_LIMIT:
            return None
    return Resource(message_id, key, "file", name)


def _parts(message_id: str, kind: str, raw: str) -> tuple[str, tuple[Resource, ...]]:
    if not isinstance(raw, str) or len(raw) > 100_000:
        return "", ()
    body = json.loads(raw)
    if not isinstance(body, dict):
        return "", ()
    if kind == "file":
        file = _document(message_id, body)
        return "", (file,) if file else ()
    if kind == "image":
        key = body.get("image_key")
        return ("", (Resource(message_id, key, "image"),)) if is_id(key) else ("", ())
    if kind == "text" and isinstance(body.get("text"), str):
        return _description(body["text"]), ()
    if kind != "post":
        return "", ()
    # The receive API returns a flat title/content body. Also accept one
    # locale in an explicitly localized post; never concatenate translations.
    if "content" not in body:
        body = body.get("zh_cn") or body.get("en_us") or {}
    if not isinstance(body, dict) or not isinstance(body.get("content"), list):
        return "", ()
    lines = [body["title"]] if isinstance(body.get("title"), str) else []
    # Desktop "add file + write text" arrives as a post. Files live beside content.
    attachments: dict[str, Resource] = {}
    files = body.get("files", [])
    if not isinstance(files, list) or len(files) > MAX_PARTS:
        return "", ()
    for node in files:
        file = _document(message_id, node) if isinstance(node, dict) else None
        if not file or (file.key in attachments and attachments[file.key] != file):
            return "", ()
        attachments[file.key] = file
    for row in body["content"]:
        if not isinstance(row, list):
            return "", ()
        line = []
        for node in row:
            if not isinstance(node, dict):
                return "", ()
            tag = node.get("tag")
            if tag in ("text", "a", "md") and isinstance(node.get("text"), str):
                line.append(node["text"])
            elif tag == "img" and is_id(node.get("image_key")):
                key = node["image_key"]
                if key in attachments and attachments[key].kind != "image":
                    return "", ()
                attachments[key] = Resource(message_id, key, "image")
            elif tag == "file":
                file = _document(message_id, node)
                if not file or (file.key in attachments and attachments[file.key] != file):
                    return "", ()
                attachments[file.key] = file
            if len(attachments) > MAX_PARTS:
                return "", ()
        lines.append("".join(line))
    return _description("\n".join(lines)), tuple(attachments.values())


def parse_event(event, policy: Policy, app_id: str, bot_id: str = "") -> Submission | None:
    who = identify(event, app_id)
    if not who or who.tenant != policy.tenant:
        return None
    msg = event.event.message
    mentioned = False
    group = None
    if msg.chat_type == "p2p":
        if who.sender not in policy.direct_users or who.chat in policy.groups:
            return None
    else:
        group = policy.groups.get(who.chat)
        if not group or who.sender not in group.users:
            return None
        mentioned = is_id(bot_id, "ou_") and any(
            getattr(getattr(m, "id", None), "open_id", None) == bot_id
            and getattr(m, "mentioned_type", None) in (None, "", "bot")
            and getattr(m, "tenant_key", None) in (None, "", who.tenant)
            for m in (msg.mentions or [])
        )
        if group.mode == "mention" and not mentioned:
            return None
    if msg.message_type not in ("file", "image", "text", "post"):
        return None
    parent = msg.parent_id if msg.parent_id is not None else ""
    if parent != "" and (not is_id(parent, "om_") or parent == msg.message_id):
        return None
    if not re.fullmatch(r"[1-9][0-9]{12}", str(msg.create_time)):
        return None
    try:
        text, resources = _parts(msg.message_id, msg.message_type, msg.content)
        if (
            not group
            and policy.direct_replies
            and msg.message_type == "text"
            and isinstance(msg.content, str)
            and len(msg.content) <= 1024
        ):
            raw = json.loads(msg.content)
            value = raw.get("text") if isinstance(raw, dict) else None
            if (
                isinstance(value, str)
                and set(raw) == {"text"}
                and not msg.mentions
                and COMMAND.fullmatch(value)
            ):
                text = value
    except (TypeError, ValueError, RecursionError):
        return None
    fetch_reply = bool(
        group
        and group.read_replied_file
        and mentioned
        and parent
        and not resources
        and msg.message_type == "text"
        and text
    )
    if not resources and (not text or (group and not parent)):
        return None
    return Submission(
        who,
        "group" if group else "direct",
        msg.message_id,
        int(msg.create_time) // 1000,
        mentioned,
        parent,
        text,
        resources,
        fetch_reply,
    )


def from_reply(submission: Submission, items) -> tuple[Resource, ...]:
    """Only the same authorized person's exact referenced attachment, never history."""
    if (
        not submission.fetch_reply
        or not isinstance(items, list)
        or len(items) != 1
        or not isinstance(items[0], dict)
    ):
        return ()
    item = items[0]
    sender = item.get("sender")
    if (
        item.get("message_id") != submission.reply_to
        or item.get("chat_id") != submission.who.chat
        or item.get("deleted") is not False
        or item.get("upper_message_id")
        or item.get("msg_type") not in ("file", "image", "post")
        or not isinstance(sender, dict)
        or sender.get("sender_type") != "user"
        or sender.get("id_type") != "open_id"
        or sender.get("id") != submission.who.sender
        or sender.get("tenant_key") != submission.who.tenant
        or not isinstance(item.get("body"), dict)
    ):
        return ()
    try:
        return _parts(submission.reply_to, item["msg_type"], item["body"].get("content"))[1]
    except (ValueError, TypeError, RecursionError):
        return ()
