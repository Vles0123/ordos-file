from __future__ import annotations

import base64
import hashlib
import hmac
import http.client
import json
import ssl
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace
from unittest.mock import Mock
from urllib.parse import parse_qs

import pytest

from .. import transport
from ..messages import FILE_LIMIT, MIB, Resource, parse_event
from ..receiver import Inbox, Receiver
from ..replies import Receipt
from ..transport import (
    BRIDGE_PATH,
    OPEN_HOST,
    TOKEN_HOST,
    Bridge,
    Feishu,
    Refused,
    Unavailable,
)
from .conftest import (
    APP,
    BASIC,
    BOT,
    CREDS,
    FAKE_KEY,
    GROUP,
    PDF,
    PNG,
    TENANT,
    USER,
    FakeHTTP,
    Reply,
    event,
    payload,
    policy,
)


def item(raw=None, rules=None):
    return parse_event(event(raw or payload()), rules or policy(), APP, BOT)


def token():
    return Reply(data={"code": 0, "token_type": "Bearer", "access_token": "fake-access", "expires_in": 7200})


def receipt(**overrides):
    return Reply(data={"status": "pending", "duplicate": False, "id": "fake_id", "reply": BASIC, **overrides})


def fake_time(monkeypatch):
    sleep = Mock()
    monkeypatch.setattr(
        transport,
        "time",
        SimpleNamespace(
            sleep=sleep,
            time=Mock(side_effect=[1790000000, 1790000001, 1790000003]),
            monotonic=Mock(return_value=1000),
        ),
    )
    return sleep


def verify_wire(headers, body):
    assert headers["Content-Type"] == "application/json"
    assert headers["X-Nexus"] == "1"
    assert headers["X-Nexus-Channel"] == "feishu"
    stamp = headers["X-Nexus-Time"]
    assert headers["X-Nexus-Signature"] == hmac.digest(FAKE_KEY, stamp.encode() + b"." + body, "sha256").hex()
    assert len(body) < 18 * MIB
    return json.loads(body.decode("utf-8"))


def test_sdk_to_actual_loopback_bridge_with_fake_feishu_and_duplicate_delivery(
    no_network, monkeypatch, capsys
):
    received = []

    class Local(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            received.append((self.path, self.headers, self.rfile.read(int(self.headers["Content-Length"]))))
            body = receipt().getvalue()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    remote = FakeHTTP(token(), Reply(data=PDF))
    monkeypatch.setattr(http.client, "HTTPSConnection", remote)
    monkeypatch.setenv("HTTP_PROXY", "http://invalid.example.test:8137")
    monkeypatch.setenv("NO_PROXY", "")
    with HTTPServer(("127.0.0.1", 0), Local) as server:
        no_network.add(server.server_address)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        bridge = Bridge(server.server_port, FAKE_KEY)
        inbox = Inbox(Receiver(policy(groups=False), Feishu(CREDS), bridge), APP, "")
        inbox.start()
        try:
            raw = payload()
            inbox(event(raw))
            raw["header"]["event_id"] = "different-event-id"
            inbox(event(raw))
            assert inbox.stop(timeout=5)
            inbox(event(raw))
        finally:
            server.shutdown()
            thread.join(timeout=5)
    assert len(received) == 1
    route, headers, raw_body = received[0]
    assert route == BRIDGE_PATH
    body = verify_wire(headers, raw_body)
    assert body["id"] == "om_current" and body["part"] == hashlib.sha256(b"file_v3_key").hexdigest()
    assert (
        body["file"]["name"] == "模拟文件.pdf"
        and base64.b64decode(body["file"]["data"], validate=True) == PDF
    )
    assert body["mode"] == "direct" and body["sender"] == USER and body["tenant"] == TENANT
    assert len(remote.calls) == remote.closed == 2
    oauth, binary = remote.calls
    assert oauth[:4] == (TOKEN_HOST, None, "POST", "/oauth/v3/token")
    assert parse_qs(oauth[4].decode()) == {
        "client_id": [APP],
        "client_secret": [CREDS.app_secret],
        "grant_type": ["client_credentials"],
    }
    assert binary == (
        OPEN_HOST,
        None,
        "GET",
        "/open-apis/im/v1/messages/om_current/resources/file_v3_key?type=file",
        None,
        {"Authorization": "Bearer fake-access"},
    )
    output = capsys.readouterr()
    for sensitive in [
        USER,
        TENANT,
        "om_current",
        APP,
        CREDS.app_secret,
        "模拟文件",
        "fake-access",
        "file_v3_key",
    ]:
        assert sensitive not in output.out + output.err


def test_multiphoto_rich_post_per_key_identity_unchanged_caption_and_single_receipt(monkeypatch):
    pictures = [
        [{"tag": "text", "text": "模拟客户的交付照片"}],
        [{"tag": "img", "image_key": "img_1"}, {"tag": "img", "image_key": "img_2"}],
    ]
    raw = payload("post", {"content": pictures})
    remote = FakeHTTP(token(), Reply(data=PNG), Reply(data={"code": 0}), Reply(data=b"\xff\xd8\xffjpeg"))
    local = FakeHTTP(receipt(), receipt())
    monkeypatch.setattr(http.client, "HTTPSConnection", remote)
    monkeypatch.setattr(http.client, "HTTPConnection", local)
    rules = policy(replies=True)
    assert Receiver(rules, Feishu(CREDS), Bridge(18736, FAKE_KEY)).process(item(raw, rules))
    assert len(local.calls) == 2
    bodies = [verify_wire(req[5], req[4]) for req in local.calls]
    assert all(b["id"] == "om_current" and b["text"] == "模拟客户的交付照片" for b in bodies)
    assert [b["part"] for b in bodies] == [hashlib.sha256(k.encode()).hexdigest() for k in ("img_1", "img_2")]
    assert bodies[0]["file"]["name"].endswith(".png") and bodies[1]["file"]["name"].endswith(".jpg")
    assert [c[3] for c in remote.calls] == [
        "/oauth/v3/token",
        "/open-apis/im/v1/messages/om_current/resources/img_1?type=image",
        "/open-apis/im/v1/messages/om_current/reply",
        "/open-apis/im/v1/messages/om_current/resources/img_2?type=image",
    ]
    ack = json.loads(remote.calls[2][4])
    assert ack["msg_type"] == "text" and json.loads(ack["content"]) == {"text": BASIC}
    assert set(ack) == {"msg_type", "content", "uuid"}


def test_bridge_resigns_same_bytes_on_timeout_and_rate_limit(monkeypatch):
    sleep = fake_time(monkeypatch)
    local = FakeHTTP(TimeoutError(), Reply(429), receipt(duplicate=True))
    monkeypatch.setattr(http.client, "HTTPConnection", local)
    text = item(payload("text", {"text": "模拟项目发票"}, parent_id="om_original"))
    assert Bridge(18736, FAKE_KEY).post(text) == Receipt("duplicate")
    assert local.closed == 3 and sleep.call_count == 2
    assert [req[5]["X-Nexus-Time"] for req in local.calls] == ["1790000000", "1790000001", "1790000003"]
    assert len({req[4] for req in local.calls}) == 1
    for host, port, method, path, body, headers in local.calls:
        assert (host, port, method, path) == ("127.0.0.1", 18736, "POST", BRIDGE_PATH)
        parsed = verify_wire(headers, body)
        assert parsed["text"] == "模拟项目发票" and parsed["reply_to"] == "om_original"
        assert parsed["part"] == "text" and "file" not in parsed


@pytest.mark.parametrize("status", [302, 307, 400, 401, 403, 409, 413, 415, 422])
def test_bridge_does_not_retry_or_follow_redirects(monkeypatch, status):
    sleep = fake_time(monkeypatch)
    local = FakeHTTP(Reply(status, Location="http://example.test/"))
    monkeypatch.setattr(http.client, "HTTPConnection", local)
    with pytest.raises(Refused):
        Bridge(18736, FAKE_KEY).post(item(payload("text", {"text": "客户的合同"})))
    assert len(local.calls) == local.closed == 1 and not sleep.called


def test_bridge_finite_backoff_and_bad_response(monkeypatch):
    sleep = fake_time(monkeypatch)
    local = FakeHTTP(Reply(503), Reply(502), ConnectionRefusedError())
    monkeypatch.setattr(http.client, "HTTPConnection", local)
    with pytest.raises(Unavailable):
        Bridge(18736, FAKE_KEY).post(item(payload("text", {"text": "客户的合同"})))
    assert len(local.calls) == local.closed == 3 and sleep.call_count == 2
    fake_time(monkeypatch)
    local = FakeHTTP(Reply(data=b"garbage"))
    monkeypatch.setattr(http.client, "HTTPConnection", local)
    with pytest.raises(Refused):
        Bridge(18736, FAKE_KEY).post(item(payload("text", {"text": "客户的合同"})))
    assert len(local.calls) == 1


@pytest.mark.parametrize(
    "response",
    [
        Reply(307, Location="https://example.test/"),
        ssl.SSLCertVerificationError(),
        Reply(data={"code": 0, "access_token": "token", "expires_in": 7200, "token_type": "Unknown"}),
        Reply(data={"code": 0, "access_token": "abc\nx", "expires_in": 7200, "token_type": "Bearer"}),
        Reply(data={"code": 403, "msg": "sensitive"}),
        Reply(data=b"bad-response"),
    ],
)
def test_oauth_failure_stops_before_any_resource(monkeypatch, response):
    remote = FakeHTTP(response)
    monkeypatch.setattr(http.client, "HTTPSConnection", remote)
    with pytest.raises(Refused):
        Feishu(CREDS).download(item().resources[0])
    assert len(remote.calls) == remote.closed == 1


def test_token_refresh_and_no_redirect_on_download(monkeypatch):
    fake_time(monkeypatch)
    remote = FakeHTTP(token(), Reply(data=PDF), token(), Reply(302, Location="https://example.test/"))
    monkeypatch.setattr(http.client, "HTTPSConnection", remote)
    api = Feishu(CREDS)
    assert api.download(item().resources[0]) == PDF
    transport.time.monotonic.return_value = 8180
    with pytest.raises(Refused):
        api.download(item().resources[0])
    assert len(remote.calls) == remote.closed == 4
    assert [req[0] for req in remote.calls] == [TOKEN_HOST, OPEN_HOST, TOKEN_HOST, OPEN_HOST]


def test_file_limit_inclusive_without_trusting_content_length(monkeypatch):
    data = PDF.ljust(FILE_LIMIT, b" ")
    huge = Reply(data=data + b"x")
    advertised = Reply(data=b"tiny", **{"Content-Length": str(FILE_LIMIT + 1)})
    remote = FakeHTTP(token(), advertised, huge, Reply(data=data))
    monkeypatch.setattr(http.client, "HTTPSConnection", remote)
    api = Feishu(CREDS)
    submission = item()
    asset = submission.resources[0]
    with pytest.raises(Refused):
        api.download(asset)
    assert advertised.tell() == 0
    with pytest.raises(Refused):
        api.download(asset)
    assert huge.tell() == FILE_LIMIT + 1
    assert api.download(asset) == data
    local = FakeHTTP(receipt())
    monkeypatch.setattr(http.client, "HTTPConnection", local)
    bridge = Bridge(18736, FAKE_KEY)
    assert bridge.post(submission, asset, data).status == "pending"
    assert len(local.calls[0][4]) < 18 * MIB
    with pytest.raises(Refused):
        bridge.post(submission, asset, data + b"x")
    assert len(local.calls) == 1


def test_bad_resource_paths_never_reach_network():
    for resource in (
        Resource("om_x", "../key", "file"),
        Resource("om_x?q=foo", "key", "file"),
        Resource("om_x", "key", "other"),
    ):
        with pytest.raises(Refused):
            Feishu(CREDS).download(resource)


def test_actual_group_check_before_file_fetch_and_never_reply(monkeypatch):
    metadata = {
        "external": False,
        "tenant_key": TENANT,
        "chat_mode": "group",
        "restricted_mode_setting": {"status": False},
    }
    remote = FakeHTTP(
        token(),
        Reply(data={"code": 0, "bot": {"open_id": BOT}}),
        Reply(data={"code": 0, "data": metadata}),
        Reply(data=PDF),
    )
    local = FakeHTTP(receipt())
    monkeypatch.setattr(http.client, "HTTPSConnection", remote)
    monkeypatch.setattr(http.client, "HTTPConnection", local)
    api = Feishu(CREDS)
    rules = policy(replies=True)
    group = parse_event(event(payload(group=True, mention=True)), rules, APP, api.bot_id())
    assert Receiver(rules, api, Bridge(18736, FAKE_KEY)).process(group)
    assert [r[3] for r in remote.calls] == [
        "/oauth/v3/token",
        "/open-apis/bot/v3/info",
        f"/open-apis/im/v1/chats/{GROUP}",
        "/open-apis/im/v1/messages/om_current/resources/file_v3_key?type=file",
    ]
    body = verify_wire(local.calls[0][5], local.calls[0][4])
    assert body["mode"] == "group" and body["mentioned"] is True
    with pytest.raises(Refused):
        api.reply(rules, group, "text", Receipt("pending", BASIC))


@pytest.mark.parametrize(
    "override",
    [
        {"external": True},
        {"external": None},
        {"tenant_key": "unknown"},
        {"chat_mode": "p2p"},
        {"chat_status": "dissolved"},
        {"restricted_mode_setting": {"status": True}},
    ],
)
def test_non_internal_or_restricted_groups_rejected_before_download(monkeypatch, override):
    metadata = {"external": False, "tenant_key": TENANT, "chat_mode": "group", **override}
    remote = FakeHTTP(token(), Reply(data={"code": 0, "data": metadata}))
    monkeypatch.setattr(http.client, "HTTPSConnection", remote)
    bridge = Mock()
    receiver = Receiver(policy(mode="auto"), Feishu(CREDS), bridge)
    assert receiver.process(item(payload(group=True), policy(mode="auto")))
    assert len(remote.calls) == 2 and not bridge.mock_calls


def test_exact_command_posted_as_text_ack_uuid_stable_and_no_recipient_field(monkeypatch):
    fake_time(monkeypatch)
    local = FakeHTTP(receipt(status="archived", reply="原件已归档，未改动台账。"))
    remote = FakeHTTP(token(), Reply(503), Reply(data={"code": 0}))
    monkeypatch.setattr(http.client, "HTTPConnection", local)
    monkeypatch.setattr(http.client, "HTTPSConnection", remote)
    rules = policy(replies=True, groups=False)
    command = "确认归档 abcdef1234"
    submission = item(payload("text", {"text": command}), rules)
    assert Receiver(rules, Feishu(CREDS), Bridge(18736, FAKE_KEY)).process(submission)
    body = verify_wire(local.calls[0][5], local.calls[0][4])
    assert body["text"] == command and "action" not in body and body["part"] == "text"
    assert remote.calls[1] == remote.calls[2]
    assert remote.calls[1][3] == "/open-apis/im/v1/messages/om_current/reply"
    ack = json.loads(remote.calls[1][4])
    assert "receive_id" not in ack and ack["uuid"]
    assert json.loads(ack["content"]) == {"text": "原件已归档，未改动台账。"}


@pytest.mark.parametrize(
    "result",
    [
        {"duplicate": True},
        {"duplicate": None},
        {"reply": "客户的付款金额是 10000"},
        {"reply": "https://example.test/"},
        {"reply": BASIC + "@_all"},
    ],
)
def test_duplicate_and_unsafe_receipts_never_acknowledged(monkeypatch, result):
    local = FakeHTTP(receipt(**result))
    monkeypatch.setattr(http.client, "HTTPConnection", local)
    api = Mock()
    assert Receiver(policy(replies=True), api, Bridge(18736, FAKE_KEY)).process(
        item(payload("text", {"text": "模拟项目发票"}))
    )
    assert not api.mock_calls
