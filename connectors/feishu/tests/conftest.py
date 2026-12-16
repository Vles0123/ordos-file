"""All identities are synthetic. Only a test-owned ephemeral loopback port can be dialled."""

from __future__ import annotations

import io
import json
import socket
from types import SimpleNamespace

import pytest

from ..config import Credentials, Policy
from ..listener import dispatcher

APP = "cli_mock"
BOT = "ou_mock_bot"
TENANT = "synthetic-tenant"
USER = "ou_employee"
GROUP = "oc_group"
FAKE_KEY = "仅用于本地离线单元测试的模拟共享密钥".encode()
CREDS = Credentials(APP, "test-only", FAKE_KEY)
PDF = b"%PDF-1.7\nsynthetic test\n%%EOF"
PNG = b"\x89PNG\r\n\x1a\nsynthetic"
BASIC = "已收到材料。请在收件助手核对归属后再归档。"
PROPOSAL = (
    "建议将发票存到合同尾号 018 的项目。请核对原件，10 分钟内回复"
    "“确认归档 abcdef1234”或“暂不归档 abcdef1234”。仅存文件，不改账。"
)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    allowed = set()
    original = socket.socket.connect
    resolve = socket.getaddrinfo

    def check(dest):
        if dest not in allowed:
            pytest.fail("A test attempted to open an unapproved connection")

    def connect(sock, dest):
        check(dest)
        return original(sock, dest)

    def lookup(host, port, *args, **kwargs):
        check((host, port))
        return resolve(host, port, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket, "getaddrinfo", lookup)
    for key in ("APP_ID", "APP_SECRET", "SECRET"):
        monkeypatch.delenv("NEXUS_FEISHU_" + key, raising=False)
    pytest.importorskip("lark_oapi", reason="Install the independent Feishu requirements-test.txt first.")
    return allowed


def policy(*, direct=True, groups=True, mode="mention", replies=False, replied=False):
    return Policy.parse(
        {
            "tenant": TENANT,
            "direct_users": [USER] if direct else [],
            "direct_replies": replies,
            "groups": {GROUP: {"mode": mode, "users": [USER], "read_replied_file": replied}}
            if groups
            else {},
        }
    )


def payload(kind="file", content=None, *, group=False, mention=False, sender=USER, **message):
    if content is None:
        content = {"file_key": "file_v3_key", "file_name": "模拟文件.pdf"}
    if isinstance(content, dict):
        content = json.dumps(content, ensure_ascii=False)
    return {
        "schema": "2.0",
        "header": {
            "app_id": APP,
            "event_id": "event-1",
            "tenant_key": TENANT,
            "event_type": "im.message.receive_v1",
        },
        "event": {
            "sender": {"sender_id": {"open_id": sender}, "sender_type": "user", "tenant_key": TENANT},
            "message": {
                "message_id": "om_current",
                "chat_id": GROUP if group else "oc_private",
                "chat_type": "group" if group else "p2p",
                "message_type": kind,
                "content": content,
                "create_time": "1790000000123",
                "mentions": [
                    {"key": "@_user_1", "id": {"open_id": BOT}, "tenant_key": TENANT, "mentioned_type": "bot"}
                ]
                if mention
                else [],
                **message,
            },
        },
    }


def event(raw):
    seen = []
    dispatcher(seen.append)._do_without_validation(json.dumps(raw, ensure_ascii=False).encode())
    assert len(seen) == 1
    return seen[0]


class Reply(io.BytesIO):
    def __init__(self, status=200, data=b"", **headers):
        super().__init__(data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode())
        self.status = status
        self.headers = headers

    def getheader(self, name, default=None):
        return self.headers.get(name, default)


class FakeHTTP:
    """A small stand-in for HTTPConnection. It has no socket or network methods."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []
        self.closed = 0

    def __call__(self, host, port=None, *, timeout):
        def request(method, path, body, headers):
            self.calls.append((host, port, method, path, body, headers))

        def getresponse():
            if not self.responses:
                pytest.fail("Unexpected network request")
            value = self.responses.pop(0)
            if isinstance(value, Exception):
                raise value
            return value

        def close():
            self.closed += 1

        return SimpleNamespace(request=request, getresponse=getresponse, close=close)
