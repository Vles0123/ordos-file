from __future__ import annotations

import json
import logging
import sys
import threading
from unittest.mock import AsyncMock, Mock

import pytest

from .. import listener, receiver
from ..__main__ import main
from ..config import Invalid
from ..listener import Pair, dispatcher
from ..messages import parse_event
from ..receiver import Inbox, Receiver
from ..replies import Receipt
from ..transport import Refused, Unavailable
from .conftest import (
    APP,
    BASIC,
    BOT,
    CREDS,
    GROUP,
    PDF,
    TENANT,
    USER,
    event,
    payload,
    policy,
)


def test_real_sdk_protobuf_frame_acknowledgement_and_backpressure():
    import lark_oapi as lark
    from lark_oapi.ws.client import loop
    from lark_oapi.ws.pb.pbbp2_pb2 import Frame

    worker = Receiver(policy(), Mock(), Mock())
    inbox = Inbox(worker, APP, BOT, capacity=1)
    ws = lark.ws.Client(
        APP, CREDS.app_secret, event_handler=dispatcher(inbox), log_level=lark.LogLevel.CRITICAL
    )
    ws._write_message = AsyncMock()

    async def send(msg):
        frame = Frame(SeqID=1, LogID=1, service=1, method=1)
        for key, value in {
            "message_id": "synthetic",
            "trace_id": "synthetic",
            "sum": "1",
            "seq": "0",
            "type": "event",
        }.items():
            h = frame.headers.add()
            h.key, h.value = key, value
        frame.payload = json.dumps(msg).encode()
        await ws._handle_message(frame.SerializeToString())
        response = Frame()
        response.ParseFromString(ws._write_message.await_args.args[0])
        return json.loads(response.payload)["code"]

    async def exercise():
        try:
            assert await send(payload()) == 200
            assert await send(payload()) == 200  # Same ID is already queued.
            assert await send(payload(sender="ou_unknown")) == 200
            assert await send(payload(message_id="om_second")) == 500
            assert inbox.queue.qsize() == 1
            assert not worker.api.mock_calls and not worker.bridge.mock_calls
        finally:
            ws._cache._cron.cancel()

    loop.run_until_complete(exercise())


def test_one_time_identity_discovery_private_and_challenge_only():
    stop = Mock()
    pair = Pair(APP, stop)
    for raw in [
        payload("text", {"text": "wrong"}),
        payload("text", {"text": pair.challenge}, group=True),
        payload("text", {"text": pair.challenge + "-extra"}),
        payload(),
        payload("text", "oops"),
    ]:
        pair(event(raw))
    assert not stop.called and pair.identity is None
    pair(event(payload("text", {"text": pair.challenge})))
    pair(event(payload("text", {"text": pair.challenge}, sender="ou_second")))
    stop.assert_called_once_with()
    assert (
        pair.identity.tenant == TENANT and pair.identity.sender == USER and pair.identity.chat == "oc_private"
    )


def test_pair_rejects_redirected_output(monkeypatch):
    monkeypatch.setattr(listener.logging, "disable", Mock())
    monkeypatch.setattr(sys.stdout, "isatty", lambda: False)
    with pytest.raises(Invalid):
        listener.listen(CREDS, pair=True)


@pytest.mark.parametrize("pair", [True, False])
def test_cli_modes_do_not_download_and_never_print_contents(monkeypatch, capsys, pair):
    import lark_oapi as lark
    from lark_oapi.ws.client import loop

    previous_disable = logging.root.manager.disable
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    monkeypatch.setattr(listener.secrets, "token_hex", lambda n: "fake-test-phrase")
    monkeypatch.setenv("NEXUS_FEISHU_APP_ID", APP)
    monkeypatch.setenv("NEXUS_FEISHU_APP_SECRET", CREDS.app_secret)
    monkeypatch.setattr(lark.ws.Client, "_connect", AsyncMock())

    def start(client):
        async def inject():
            await client._connect()
            handler = client._event_handler
            for data in [
                payload(),
                payload("text", {"text": "不得输出的私聊内容"}),
                payload("text", {"text": "NEXUS-fake-test-phrase"}),
            ]:
                handler._do_without_validation(json.dumps(data).encode())
            client._cache._cron.cancel()

        loop.run_until_complete(inject())

    monkeypatch.setattr(lark.ws.Client, "start", start)
    try:
        assert main(["--pair" if pair else "--connect-only"]) == 0
    finally:
        logging.disable(previous_disable)
    out = capsys.readouterr().out
    assert "飞书长连接已建立" in out
    assert ("NEXUS-fake-test-phrase" in out) == pair
    assert (TENANT in out) == (USER in out) == ("oc_private" in out) == pair
    assert "不得输出的私聊内容" not in out and CREDS.app_secret not in out and "模拟文件" not in out


def test_offline_policy_check_and_private_startup_without_group_access(tmp_path, monkeypatch, capsys):
    path = tmp_path / "policy.json"
    path.write_text(json.dumps({"tenant": TENANT, "direct_users": [USER]}), encoding="utf-8")
    assert main(["--check", "--policy", str(path)]) == 0
    assert main(["--run", "--policy", str(path)]) == 2
    monkeypatch.setenv("NEXUS_FEISHU_APP_ID", APP)
    monkeypatch.setenv("NEXUS_FEISHU_APP_SECRET", CREDS.app_secret)
    monkeypatch.setenv("NEXUS_FEISHU_SECRET", CREDS.bridge_secret.decode())
    listen = Mock(return_value=0)
    monkeypatch.setattr(receiver, "listen", listen)
    assert main(["--run", "--policy", str(path)]) == 0
    assert listen.call_args.args[1].bot_id == ""
    output = capsys.readouterr()
    for s in [TENANT, USER, CREDS.app_secret, CREDS.bridge_secret.decode()]:
        assert s not in output.out + output.err


def test_queue_fifo_duplicate_and_private_exception_redaction(capsys):
    entered, proceed = threading.Event(), threading.Event()
    processed = []

    def process(it):
        processed.append(it.message_id)
        if len(processed) == 1:
            entered.set()
            assert proceed.wait(timeout=3)
            raise RuntimeError("绝不能进日志的内容")
        return True

    worker = Mock(policy=policy())
    worker.process.side_effect = process
    inbox = Inbox(worker, APP, BOT)
    inbox.start()
    try:
        inbox(event(payload()))
        assert entered.wait(timeout=3)
        inbox(event(payload()))
        inbox(event(payload(message_id="om_second")))
        assert inbox.queue.qsize() == 1
    finally:
        proceed.set()
        assert inbox.stop(timeout=3)
    assert processed == ["om_current", "om_second"]
    assert len(inbox._done) == 1
    out = capsys.readouterr()
    assert "绝不能" not in out.out + out.err and "本次处理异常" in out.out


def parent_record():
    return {
        "message_id": "om_previous",
        "chat_id": GROUP,
        "deleted": False,
        "msg_type": "file",
        "sender": {"id": USER, "id_type": "open_id", "sender_type": "user", "tenant_key": TENANT},
        "body": {"content": json.dumps({"file_key": "file_a", "file_name": "模拟.pdf"})},
    }


def process_group_reply(records):
    rules = policy(replied=True, replies=True)
    api = Mock()
    api.internal.return_value = True
    api.replied.return_value = records
    api.download.return_value = PDF
    local = Mock()
    local.post.return_value = Receipt("pending", BASIC)
    trigger = payload(
        "text", {"text": "@_user_1 模拟客户的发票"}, group=True, mention=True, parent_id="om_previous"
    )
    entry = parse_event(event(trigger), rules, APP, BOT)
    assert Receiver(rules, api, local).process(entry)
    api.internal.assert_called_once_with(GROUP, TENANT)
    api.replied.assert_called_once_with("om_previous")
    api.reply.assert_not_called()
    return api, local


def test_mention_reply_uses_only_exact_authorized_parent_and_keeps_actual_trigger():
    api, local = process_group_reply([parent_record()])
    resource = api.download.call_args.args[0]
    assert resource.key == "file_a" and resource.message_id == "om_previous"
    trigger, attached, raw = local.post.call_args.args
    assert trigger.message_id == "om_current" and trigger.reply_to == "om_previous"
    assert trigger.text == "模拟客户的发票" and trigger.mentioned is True
    assert attached == resource and raw == PDF


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("message_id", "om_other"),
        ("chat_id", "oc_unapproved"),
        ("deleted", True),
        ("upper_message_id", "om_other"),
        ("msg_type", "merge_forward"),
        ("id", "ou_different"),
        ("tenant_key", "other"),
        ("id_type", "user_id"),
        ("sender_type", "app"),
        ("body", {"content": "invalid"}),
    ],
)
def test_group_reply_check_rejects_mismatches_before_resource_fetch(field, value):
    row = parent_record()
    (row["sender"] if field in row["sender"] else row)[field] = value
    api, local = process_group_reply([row])
    api.download.assert_not_called()
    local.post.assert_not_called()


def test_reply_does_not_expand_merged_or_unexpected_message_lists():
    api, local = process_group_reply([parent_record(), parent_record()])
    api.download.assert_not_called()
    local.post.assert_not_called()


@pytest.mark.parametrize("problem", [Unavailable, Refused])
def test_partial_batch_failure_still_attempts_remaining_parts(problem):
    rules = policy()
    raw = payload(
        "post", {"content": [[{"tag": "img", "image_key": "img_1"}, {"tag": "img", "image_key": "img_2"}]]}
    )
    entry = parse_event(event(raw), rules, APP, BOT)
    remote = Mock()
    remote.download.side_effect = [problem, b"\xff\xd8\xffjpeg"]
    bridge = Mock()
    bridge.post.return_value = Receipt("pending")
    assert Receiver(rules, remote, bridge).process(entry) == (problem is Refused)
    assert bridge.post.call_count == 1 and bridge.post.call_args.args[1].key == "img_2"
