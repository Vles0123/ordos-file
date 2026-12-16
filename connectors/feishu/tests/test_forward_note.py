"""A split forwarding note can replace only this authorised sender's initial prompt."""
from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from .. import receiver
from ..messages import parse_event
from ..receiver import Inbox, Receiver
from ..replies import Receipt
from ..transport import Unavailable
from .conftest import APP, BASIC, BOT, PDF, event, payload, policy

A = "b" * 32
B = "c" * 32
ASK = "已收到材料。请补充公司名称和材料类型，或在收件助手核对。"
UPDATE = "该项目已有相同文件。请在收件助手核对，确认后可复用原件。"


def setup_receiver(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(receiver, "time", SimpleNamespace(monotonic=lambda: now[0]))
    rules = policy(replies=True)
    api, local = Mock(), Mock()
    api.download.return_value = PDF
    local.post.return_value = Receipt("pending", ASK, A)
    material = parse_event(event(payload()), rules, APP, BOT)
    comment = parse_event(event(payload("text", {"text": "模拟客户的交付照片"},
                            parent_id="om_current", message_id="om_note")), rules, APP, BOT)
    return now, Receiver(rules, api, local, coalesce=True), material, comment


def test_forwarding_note_only_one_receipt_for_this_record(monkeypatch):
    now, worker, material, comment = setup_receiver(monkeypatch)
    assert worker.process(material)
    assert not worker.api.reply.called
    now[0] += 1.99
    worker.flush()
    assert not worker.api.reply.called
    fresh = Receipt("pending", UPDATE, A)
    worker.bridge.post.return_value = fresh
    assert worker.process(comment)
    worker.flush(closing=True)
    worker.api.reply.assert_called_once_with(worker.policy, comment, "text", fresh)
    assert not worker._held
    assert worker.bridge.post.call_count == 2


def test_no_note_preserves_receipt_without_retaining_resources(monkeypatch):
    now, worker, material, _ = setup_receiver(monkeypatch)
    assert worker.process(material)
    now[0] += 2.1
    worker.flush()
    worker.flush(closing=True)
    worker.api.reply.assert_called_once()
    _, target, part, result = worker.api.reply.call_args.args
    assert target.who == material.who and target.message_id == material.message_id
    assert not target.resources and not target.text and not target.reply_to
    assert part == material.resources[0].part and result.reply == ASK


@pytest.mark.parametrize("change", ["chat", "sender", "record"])
def test_never_cancel_another_receipt(monkeypatch, change):
    _, worker, material, note = setup_receiver(monkeypatch)
    worker.process(material)
    if change == "sender":
        worker.policy = replace(worker.policy, direct_users=worker.policy.direct_users | {"ou_other"})
        note = replace(note, who=replace(note.who, sender="ou_other"))
    if change == "chat":
        note = replace(note, who=replace(note.who, chat="oc_other"))
    worker.bridge.post.return_value = Receipt("pending", UPDATE, B if change == "record" else A)
    worker.process(note)
    worker.flush(closing=True)
    assert [c.args[3].reply for c in worker.api.reply.call_args_list] == [UPDATE, ASK]


@pytest.mark.parametrize("other", [Receipt("duplicate"), Receipt("ignored"), Receipt("pending", "bad", A)])
def test_duplicate_empty_or_untrusted_receipt_cannot_cancel(monkeypatch, other):
    _, worker, material, note = setup_receiver(monkeypatch)
    assert worker.process(material)
    worker.bridge.post.return_value = other
    assert worker.process(note)
    worker.flush(closing=True)
    worker.api.reply.assert_called_once()
    assert worker.api.reply.call_args.args[-1].reply == ASK


def test_no_groups_and_revocation_at_send_time(monkeypatch):
    _, worker, material, _ = setup_receiver(monkeypatch)
    group = parse_event(event(payload(group=True, mention=True)), worker.policy, APP, BOT)
    worker.api.internal.return_value = True
    assert worker.process(group) and not worker._held
    assert worker.process(material)
    worker.policy = replace(worker.policy, direct_users=frozenset({"ou_replacement"}))
    worker.flush(closing=True)
    assert not worker.api.reply.called and not worker._held


def test_split_replies_are_bounded_and_flush_in_order(monkeypatch):
    _, worker, material, _ = setup_receiver(monkeypatch)
    for i in range(132):
        worker.bridge.post.return_value = Receipt("pending", BASIC, f"{i:032x}")
        worker.process(replace(material, message_id=f"om_{i}"))
    assert len(worker._held) == 128 and worker.api.reply.call_count == 4
    worker.flush(closing=True)
    assert [c.args[1].message_id for c in worker.api.reply.call_args_list] == [f"om_{i}" for i in range(132)]


def test_file_with_note_replies_without_waiting_and_unavailable_does_not_break_flush(monkeypatch):
    _, worker, material, _ = setup_receiver(monkeypatch)
    worker.process(replace(material, text="模拟客户的发票"))
    worker.api.reply.assert_called_once()
    worker.api.reply.side_effect = Unavailable
    assert worker.process(material)
    worker.flush(closing=True)
    assert worker.api.reply.call_count == 2 and not worker._held


def test_inbox_drains_waiting_file_on_stop(monkeypatch):
    _, worker, material, _ = setup_receiver(monkeypatch)
    inbox = Inbox(worker, APP, BOT)
    inbox.start()
    inbox(event(payload()))
    assert inbox.stop(timeout=4)
    worker.api.reply.assert_called_once()
    assert worker.api.reply.call_args.args[1].message_id == material.message_id


def test_inbox_live_path_deduplicates_split_events(monkeypatch):
    _, worker, _, _ = setup_receiver(monkeypatch)
    worker.bridge.post.side_effect = [Receipt("pending", ASK, A), Receipt("pending", UPDATE, A)]
    inbox = Inbox(worker, APP, BOT)
    inbox.start()
    inbox(event(payload()))
    inbox(event(payload("text", {"text": "测试交付照片"}, parent_id="om_current", message_id="om_note")))
    assert inbox.stop(timeout=4)
    worker.api.reply.assert_called_once()
    assert worker.api.reply.call_args.args[1].message_id == "om_note"
    assert worker.api.reply.call_args.args[-1].reply == UPDATE
