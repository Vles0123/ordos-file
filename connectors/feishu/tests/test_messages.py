from __future__ import annotations

from dataclasses import replace
from unittest.mock import Mock

import pytest

from ..config import Credentials, Invalid, Policy
from ..messages import FILE_LIMIT, Resource, filename, parse_event
from ..receiver import Inbox, Receiver
from ..replies import safe_reply
from .conftest import (
    APP,
    BASIC,
    BOT,
    GROUP,
    PDF,
    PNG,
    PROPOSAL,
    TENANT,
    USER,
    event,
    payload,
    policy,
)


def parse(raw, rules=None):
    from lark_oapi.api.im.v1 import P2ImMessageReceiveV1

    obj = event(raw)
    assert isinstance(obj, P2ImMessageReceiveV1)
    return parse_event(obj, rules or policy(), APP, BOT)


def test_sdk_private_forwarded_pdf_identity_not_from_body():
    raw = payload(
        content={"file_name": "对账.PDF", "file_key": "file_a", "sender": "ou_fake", "project": "other"},
        root_id="om_thread",
    )
    item = parse(raw)
    assert item.who.sender == USER
    assert item.reply_to == "" and item.sent_at == 1790000000
    assert item.resources == (Resource("om_current", "file_a", "file", "对账.PDF"),)
    assert item.envelope("part") == {
        "channel": "feishu",
        "tenant": TENANT,
        "sender": USER,
        "chat": "oc_private",
        "id": "om_current",
        "mode": "direct",
        "mentioned": False,
        "sent_at": 1790000000,
        "reply_to": "",
        "text": "",
        "part": "part",
    }


@pytest.mark.parametrize(
    ("scope", "field", "value"),
    [
        ("header", "tenant_key", "other"),
        ("header", "app_id", "cli_wrong"),
        ("sender", "tenant_key", "other"),
        ("sender", "sender_type", "bot"),
        ("sender", "sender_type", "app"),
        ("sender", "sender_id", {"user_id": USER}),
        ("sender", "sender_id", {"open_id": "ou_other"}),
        ("message", "chat_id", "oc_other"),
        ("message", "chat_type", "other"),
        ("message", "chat_type", "p2p"),
        ("message", "message_id", "om_invalid\n"),
        ("message", "message_id", "om_" + "x" * 238),
        ("message", "parent_id", "om_current"),
        ("message", "parent_id", "om_/other"),
        ("message", "create_time", 1790000000),
        ("message", "mentions", []),
        ("message", "mentions", [{"id": {"open_id": "ou_other_bot"}, "name": "@收件机器人"}]),
        ("message", "mentions", [{"id": {"open_id": BOT}, "tenant_key": "other"}]),
        ("message", "mentions", [{"id": {"open_id": BOT}, "mentioned_type": "user"}]),
    ],
)
def test_unauthorized_event_blocked_before_any_io(scope, field, value):
    raw = payload(group=True, mention=True)
    (raw["header"] if scope == "header" else raw["event"][scope])[field] = value
    receiver = Receiver(policy(direct=False), Mock(), Mock())
    inbox = Inbox(receiver, APP, BOT)
    inbox(event(raw))
    assert inbox.queue.empty()
    assert receiver.api.mock_calls == receiver.bridge.mock_calls == []


def test_private_and_group_switches_are_independent():
    assert parse(payload(), policy(direct=False)) is None
    assert parse(payload(sender="ou_stranger")) is None
    assert parse(payload(group=True, mention=True), policy(groups=False)) is None
    assert parse(payload(group=True, mention=True)).mentioned
    auto = parse(payload(group=True), policy(mode="auto"))
    assert auto.mode == "group" and not auto.mentioned
    assert parse(payload(group=True, mention=True), policy(mode="auto")).mentioned
    assert parse(payload(group=True, chat_id="oc_unlisted"), policy(mode="auto")) is None
    assert parse(payload(group=True, sender="ou_stranger"), policy(mode="auto")) is None
    assert parse(payload("text", {"text": "@收件机器人 发票"}, group=True, parent_id="om_old")) is None


@pytest.mark.parametrize(
    ("kind", "content"),
    [
        ("file", {"file_key": "file_a", "file_name": "../对账.pdf"}),
        ("file", {"file_key": "file_a", "file_name": "资料\\对账.pdf"}),
        ("file", {"file_key": "file_a", "file_name": "x" * 177 + ".pdf"}),
        ("file", {"file_key": "file_a", "file_name": "\u202e对账.pdf"}),
        ("file", {"file_key": "file_a", "file_name": "对账\n.pdf"}),
        ("file", {"file_key": "file_a", "file_name": "对账.xls"}),
        ("file", {"file_key": "file_a", "file_name": "对账.pdf", "file_size": FILE_LIMIT + 1}),
        ("file", {"file_key": "file_a", "file_name": "对账.pdf", "file_size": "0"}),
        ("file", {"file_key": "file_a", "file_name": "对账.pdf", "file_size": False}),
        ("image", {"image_key": "https://example.test/photo.png"}),
        ("image", {"image_key": "img_../another"}),
        ("text", {"text": "你好，下午见。"}),
        ("text", {"text": "发票" + "甲" * 1499}),
        ("text", {"text": "发票\x00假"}),
        ("text", {"text": 42}),
        ("text", "not-json"),
        ("image", "[]"),
        ("post", {"content": ["malformed"]}),
        ("media", {"image_key": "img_1"}),
        ("merge_forward", {"file_key": "file_1"}),
        ("interactive", {}),
        ("audio", {}),
        ("folder", {}),
    ],
)
def test_unsupported_or_malformed_messages_do_not_trigger_fetch(kind, content):
    assert parse(payload(kind, content)) is None


@pytest.mark.parametrize(
    ("name", "data"),
    [
        ("文书.pdf", PDF),
        ("照片.jpeg", b"\xff\xd8\xff\xef"),
        ("照片.jpg", b"\xff\xd8\xff\xd9"),
        ("图片.PNG", PNG),
        ("照片.WebP", b"RIFF\x00\x00\x00\x00WEBPtext"),
    ],
)
def test_file_content_and_name_must_agree(name, data):
    assert filename(Resource("om_file", "key", "file", name), data) == name
    assert filename(Resource("om_file", "key", "file", name), b"unrecognized") is None
    assert filename(Resource("om_file", "key", "file", name), b"") is None
    assert (
        filename(Resource("om_file", "key", "file", "wrong.png" if data == PDF else "wrong.pdf"), data)
        is None
    )
    image = filename(Resource("om_file", "key", "image"), data)
    assert bool(image) == (data != PDF)


def test_rich_post_reuses_only_business_description_and_image_nodes():
    content = {
        "title": "模拟客户",
        "content": [
            [
                {"tag": "at", "user_id": "@_user_1"},
                {"tag": "text", "text": "第二批交付"},
                {"tag": "a", "text": "照片", "href": "https://example.test/hidden"},
            ],
            [
                {"tag": "img", "image_key": "img_a"},
                {"tag": "img", "image_key": "img_a"},
                {"tag": "img", "image_key": "img_b"},
                {"tag": "media", "image_key": "img_video"},
            ],
        ],
    }
    item = parse(payload("post", content, group=True, mention=True))
    assert item.text == "模拟客户 第二批交付照片"
    assert [r.key for r in item.resources] == ["img_a", "img_b"]
    assert parse(payload("post", {"zh_cn": content})).resources == item.resources
    assert (
        parse(payload("post", {"content": [[{"tag": "img", "image_key": f"img_{i}"} for i in range(13)]]}))
        is None
    )
    no_caption = parse(
        payload(
            "post",
            {
                "content": [
                    [{"tag": "text", "text": "闲聊"}, {"tag": "img", "image_key": "img_one"}],
                ]
            },
        )
    )
    assert no_caption.text == "" and len(no_caption.resources) == 1


def test_business_supplement_and_actual_reply_only():
    assert parse(payload("text", {"text": "模拟项目的凭证"})).text == "模拟项目的凭证"
    body = {"text": "@_user_1  这是模拟客户的发票"}
    assert parse(payload("text", body, group=True, mention=True, root_id="om_root")) is None
    item = parse(payload("text", body, group=True, mention=True, parent_id="om_parent", root_id="om_root"))
    assert item.text == "这是模拟客户的发票" and item.reply_to == "om_parent" and not item.fetch_reply
    assert parse(payload("text", {"text": "早上好"}, group=True, mention=True, parent_id="om_parent")) is None


@pytest.mark.parametrize("command", ["确认归档 abcdef1234", "暂不归档 0123456789"])
def test_commands_must_be_exact_private_text_and_opted_in(command):
    rules = policy(replies=True)
    entry = parse(payload("text", {"text": command}), rules)
    assert entry.text == command and entry.envelope("text")["part"] == "text" and not entry.resources
    assert parse(payload("text", {"text": command})) is None
    assert (
        parse(payload("text", {"text": command}, group=True, mention=True, parent_id="om_old"), rules) is None
    )
    assert parse(payload("post", {"title": command, "content": []}), rules) is None
    assert parse(payload("text", {"text": command}, mention=True), rules) is None
    assert parse(payload("text", {"text": command, "extra": "metadata"}), rules) is None
    assert parse(payload("text", {"text": command.replace("归档", "\u200b归档")}), rules) is None
    for invalid in [
        command.upper() if "a" in command else command + "1",
        " " + command,
        command + "\n",
        command[:-1],
        command + "a",
        command.replace(" ", "  "),
        "请" + command,
        command + " 其他客户",
    ]:
        assert parse(payload("text", {"text": invalid}), rules) is None


@pytest.mark.parametrize(
    "value",
    [
        "已收到材料。请补充公司名称和材料类型，或在收件助手核对。",
        BASIC,
        PROPOSAL,
        PROPOSAL.replace("发票", "交付照片").replace("018", "A2d"),
        "票号和金额与台账相符，关联的交付清单已有变化。请在收件助手核对两版差异，台账未改动。",
        "票号已登记，金额未能核对一致。请在收件助手查看原件，台账未改动。",
        "该项目已有相同文件。请在收件助手核对，确认后可复用原件。",
        "原件已归档，未改动台账。",
        "已暂存，不会归入项目。",
        "请直接回复对应的附件，或在收件助手核对。",
        "确认已过期或信息已变化，请在收件助手重新核对。",
    ],
)
def test_reply_allowlist_exact(value):
    assert safe_reply(value) == value
    assert safe_reply(value.replace("。", "。\n")) == value


@pytest.mark.parametrize(
    "value",
    [
        None,
        4,
        BASIC + "@_all",
        BASIC + "金额 1000 元",
        "客户公司" + BASIC,
        BASIC + " https://example.test",
        "<at user_id='all'>" + BASIC + "</at>",
        BASIC + "\n" * 250,
        PROPOSAL.replace("018", "0101"),
        PROPOSAL.replace("abcdef1234", "abcdef1235", 1),
        PROPOSAL.replace("abcdef1234", "ABCDEF1234"),
        PROPOSAL.replace("发票", "合同"),
        PROPOSAL.replace("018", "甲乙丙"),
        "已入账",
    ],
)
def test_reply_rejects_untrusted_or_changed_templates(value):
    assert safe_reply(value) == ""


@pytest.mark.parametrize(
    "override",
    [
        {"tenant": ""},
        {"tenant": "*"},
        {"direct_users": []},
        {"direct_users": ["*"]},
        {"direct_users": [USER, USER]},
        {"direct_users": ["ou_bad\n"]},
        {"direct_replies": "true"},
        {"loopback_port": 65536},
        {"loopback_port": True},
        {"loopback_port": "18736"},
        {"bridge_url": "http://example.test"},
        {"groups": {"*": {"users": [USER], "mode": "auto"}}},
        {"groups": {GROUP: {"users": [USER], "mode": "all"}}},
        {"groups": {GROUP: {"users": [], "mode": "mention"}}},
        {"groups": {GROUP: {"users": [USER], "mode": "auto", "read_replied_file": True}}},
    ],
)
def test_policy_rejects_unknown_fields_and_ambiguous_or_broad_rules(override):
    with pytest.raises(Invalid):
        Policy.parse({"tenant": TENANT, "direct_users": [USER], **override})


def test_duplicate_policy_fields_and_invalid_key(tmp_path):
    path = tmp_path / "policy.json"
    path.write_text('{"tenant":"first","tenant":"second","direct_users":["ou_one"]}', encoding="utf-8")
    with pytest.raises(Invalid):
        Policy.load(path)
    supplied = {"NEXUS_FEISHU_APP_ID": APP, "NEXUS_FEISHU_APP_SECRET": "synthetic_" * 5}
    for invalid in ["", "short", " " * 32, supplied["NEXUS_FEISHU_APP_SECRET"]]:
        with pytest.raises(Invalid):
            Credentials.read({**supplied, "NEXUS_FEISHU_SECRET": invalid}, bridge=True)
    assert not Credentials.read(supplied, bridge=False).bridge_secret


def test_recheck_rules_before_any_download():
    item = parse(payload())
    receiver = Receiver(policy(direct=False), Mock(), Mock())
    assert receiver.process(item)
    assert receiver.process(replace(item, mode="group"))
    assert receiver.api.mock_calls == receiver.bridge.mock_calls == []


def test_desktop_caption_with_pdf_and_picture_is_one_post_with_sibling_files():
    doc = {"file_key": "file_key1", "file_name": "invoice.pdf", "is_folder": False}
    post = {"title": "", "content": [[{"tag": "text", "text": "这是北牧牧业的发票", "style": []}]],
            "files": [doc, doc]}
    msg = parse(payload("post", post))
    assert msg.text == "这是北牧牧业的发票"
    assert [(f.kind, f.name) for f in msg.resources] == [("file", "invoice.pdf")]
    post["content"].append([{"tag": "img", "image_key": "img_b"}])
    assert [f.kind for f in parse(payload("post", post)).resources] == ["file", "image"]
    for bad in ([dict(doc, is_folder=True)], [dict(doc, file_size=FILE_LIMIT+1)], [dict(doc, file_name="../x.pdf")],
                [doc, dict(doc, file_name="ambiguous.pdf")], None, "file", {}, [doc]*13, [123]):
        assert parse(payload("post", dict(post, files=bad))) is None
