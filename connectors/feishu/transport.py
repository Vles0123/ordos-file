"""Fixed, non-redirecting HTTPS origins and a loopback-only signed bridge."""

from __future__ import annotations

import base64
import hashlib
import hmac
import http.client
import json
import re
import ssl
import time
import uuid
from collections.abc import Callable
from typing import TypeVar
from urllib.parse import urlencode

from .config import Credentials, Policy, is_id
from .messages import FILE_LIMIT, MIB, Resource, Submission, filename
from .replies import Receipt, safe_reply

T = TypeVar("T")
OPEN_HOST = "open.feishu.cn"
TOKEN_HOST = "accounts.feishu.cn"
BRIDGE_PATH = "/api/intake/bridge"


class Refused(Exception):
    """Permanent failure. Never include server text, request paths or credentials."""


class Unavailable(Exception):
    """Retryable failure, with a finite retry budget."""


def retry(action: Callable[[], T]) -> T:
    for delay in (1, 2, None):
        try:
            return action()
        except ssl.SSLCertVerificationError:
            raise Refused from None
        except (Unavailable, OSError, http.client.HTTPException):
            if delay is None:
                raise Unavailable from None
            time.sleep(delay)
    raise AssertionError


def exchange(connection, method: str, path: str, headers: dict, body: bytes | None, limit: int) -> bytes:
    # http.client does not consult environment proxies and never follows redirects.
    try:
        connection.request(method, path, body, headers)
        response = connection.getresponse()
        if response.status == 429 or 500 <= response.status < 600:
            raise Unavailable
        if response.status not in (200, 201, 202):
            raise Refused
        length = response.getheader("Content-Length")
        if length is not None and (not length.isdecimal() or len(length) > 12 or int(length) > limit):
            raise Refused
        if response.getheader("Content-Encoding", "identity").lower() != "identity":
            raise Refused
        deadline = time.monotonic() + 60
        result = bytearray()
        while True:
            if time.monotonic() > deadline:
                raise Unavailable
            block = response.read(min(65536, limit + 1 - len(result)))
            if not block:
                break
            result.extend(block)
            if len(result) > limit:
                raise Refused
        if length is not None and int(length) != len(result):
            raise Unavailable
        return bytes(result)
    finally:
        connection.close()


def _success(content: dict) -> bool:
    return type(content.get("code")) is int and content["code"] == 0


def _decode(raw: bytes) -> dict:
    try:
        value = json.loads(raw.decode("utf-8"))
    except (ValueError, RecursionError):
        raise Refused from None
    if not isinstance(value, dict):
        raise Refused
    return value


class Feishu:
    """One serial worker. No disk cache, redirects, history search or arbitrary URLs."""

    def __init__(self, creds: Credentials):
        self.creds = creds
        self._access = ""
        self._expiry = 0.0
        self._last_reply = 0.0

    def _token(self) -> str:
        if self._access and time.monotonic() < self._expiry:
            return self._access
        form = urlencode(
            {
                "grant_type": "client_credentials",
                "client_id": self.creds.app_id,
                "client_secret": self.creds.app_secret,
            }
        ).encode("ascii")
        raw = retry(
            lambda: exchange(
                http.client.HTTPSConnection(TOKEN_HOST, timeout=10),
                "POST",
                "/oauth/v3/token",
                {"Content-Type": "application/x-www-form-urlencoded"},
                form,
                65536,
            )
        )
        parsed = _decode(raw)
        token, lifetime = parsed.get("access_token"), parsed.get("expires_in")
        if (
            not _success(parsed)
            or parsed.get("token_type") != "Bearer"
            or not isinstance(token, str)
            or not token
            or not token.isascii()
            or not token.isprintable()
            or type(lifetime) is not int
            or lifetime < 1
        ):
            raise Refused
        self._access = token
        self._expiry = time.monotonic() + lifetime - min(120, lifetime // 2)
        return token

    def _get(self, path: str, limit: int = 512 * 1024) -> bytes:
        headers = {"Authorization": "Bearer " + self._token()}
        return retry(
            lambda: exchange(
                http.client.HTTPSConnection(OPEN_HOST, timeout=15), "GET", path, headers, None, limit
            )
        )

    def _info(self, path: str) -> dict:
        result = _decode(self._get(path))
        if not _success(result):
            raise Refused
        data = result.get("data", result)
        if not isinstance(data, dict):
            raise Refused
        return data

    def bot_id(self) -> str:
        data = self._info("/open-apis/bot/v3/info")
        bot = data.get("bot", data)
        if not isinstance(bot, dict) or bot.get("app_id", self.creds.app_id) != self.creds.app_id:
            raise Refused
        open_id = bot.get("open_id") or bot.get("openid")
        if not is_id(open_id, "ou_"):
            raise Refused
        return open_id

    def internal(self, chat: str, tenant: str) -> bool:
        if not is_id(chat, "oc_"):
            return False
        data = self._info("/open-apis/im/v1/chats/" + chat)
        restriction = data.get("restricted_mode_setting", {})
        return (
            data.get("external") is False
            and data.get("tenant_key") == tenant
            and data.get("chat_mode") in ("group", "topic")
            and data.get("chat_status", "normal") == "normal"
            and isinstance(restriction, dict)
            and restriction.get("status", False) is False
        )

    def replied(self, message_id: str):
        if not is_id(message_id, "om_"):
            raise Refused
        return self._info(f"/open-apis/im/v1/messages/{message_id}?user_id_type=open_id").get("items")

    def download(self, resource: Resource) -> bytes:
        if (
            not is_id(resource.message_id, "om_")
            or not is_id(resource.key)
            or resource.kind not in ("file", "image")
        ):
            raise Refused
        path = (
            f"/open-apis/im/v1/messages/{resource.message_id}/resources/{resource.key}?type={resource.kind}"
        )
        return self._get(path, FILE_LIMIT)

    def reply(self, policy: Policy, item: Submission, part: str, receipt: Receipt) -> None:
        # The endpoint always targets the original message, never a recipient supplied in its body.
        if (
            not policy.direct_replies
            or item.mode != "direct"
            or not item.allowed(policy)
            or not is_id(item.message_id, "om_")
            or receipt.status == "duplicate"
            or not safe_reply(receipt.reply)
        ):
            raise Refused
        key = f"{item.who.tenant}:{item.message_id}:{part}"
        body = json.dumps(
            {
                "msg_type": "text",
                "content": json.dumps({"text": safe_reply(receipt.reply)}, ensure_ascii=False),
                "uuid": str(uuid.uuid5(uuid.NAMESPACE_URL, "nexus-feishu:" + key)),
            },
            ensure_ascii=False,
        ).encode("utf-8")
        route = f"/open-apis/im/v1/messages/{item.message_id}/reply"
        headers = {
            "Authorization": "Bearer " + self._token(),
            "Content-Type": "application/json; charset=utf-8",
        }
        wait = self._last_reply + 0.25 - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        self._last_reply = time.monotonic()
        raw = retry(
            lambda: exchange(
                http.client.HTTPSConnection(OPEN_HOST, timeout=10), "POST", route, headers, body, 65536
            )
        )
        if not _success(_decode(raw)):
            raise Refused


class Bridge:
    def __init__(self, port: int, key: bytes):
        if type(port) is not int or not 1 <= port <= 65535 or len(key) < 32:
            raise Refused
        self._port, self._key = port, key

    def post(self, item: Submission, resource: Resource | None = None, data: bytes = b"") -> Receipt:
        envelope = item.envelope(resource.part if resource else "text")
        if resource:
            name = filename(resource, data)
            if not name:
                raise Refused
            envelope["file"] = {"name": name, "data": base64.b64encode(data).decode("ascii")}
        elif not item.text or (item.mode == "group" and not item.reply_to):
            raise Refused
        body = json.dumps(envelope, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(body) >= 18 * MIB:
            raise Refused

        def signed_request():
            stamp = str(int(time.time()))
            mac = hmac.new(self._key, stamp.encode("ascii") + b".", hashlib.sha256)
            mac.update(body)
            headers = {
                "Content-Type": "application/json",
                "X-Nexus": "1",
                "X-Nexus-Channel": "feishu",
                "X-Nexus-Time": stamp,
                "X-Nexus-Signature": mac.hexdigest(),
            }
            return exchange(
                http.client.HTTPConnection("127.0.0.1", self._port, timeout=20),
                "POST",
                BRIDGE_PATH,
                headers,
                body,
                65536,
            )

        result = _decode(retry(signed_request))
        status = result.get("status")
        if status not in ("pending", "archived", "dismissed", "ignored"):
            raise Refused
        if result.get("duplicate") is True:
            return Receipt("duplicate")
        if item.mode == "direct" and result.get("duplicate") is False:
            record = result.get("id")
            if not isinstance(record, str) or not re.fullmatch(r"[0-9a-f]{32}", record):
                record = ""
            return Receipt(status, safe_reply(result.get("reply")), record)
        return Receipt(status)
