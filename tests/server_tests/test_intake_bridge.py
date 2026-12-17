"""Signed Feishu submissions run against an isolated real ASGI app, with all network access denied."""
from __future__ import annotations

import base64
import hashlib
import hmac
import http.client
import io
import json
import re
import socket
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest
from PIL import Image

from server import intake_bridge
from server.store import transaction

from .conftest import archive, get_row, login, post, state

TENANT = "mock-tenant"
OPS = "ou_mock_ops"
PEER = "ou_mock_colleague"
SALES = "ou_mock_sales"
DM = "oc_mock_private"
MENTION = "oc_mock_mention"
AUTO = "oc_mock_auto"
SECRET = "仅供本地隔离测试使用的虚构桥接密钥"
PATH = "/api/intake/bridge"
CAPTION = "北牧牧业 第二批交付现场照片"
PROJECT = "p-beimu"
PAIR = "请直接回复对应的附件，或在收件助手核对。"
EXPIRED = "确认已过期或信息已变化，请在收件助手重新核对。"


def configure(monkeypatch, **changes):
    rules = {
        "tenant": TENANT, "users": {OPS: "ops", PEER: "ops", SALES: "sales"},
        "direct_users": [OPS, PEER, SALES], "allow_demo": True, "confirm_private": True,
        "groups": {
            MENTION: {"mode": "mention", "project": PROJECT, "label": "冬储项目群", "users": [OPS, SALES]},
            AUTO: {"mode": "auto", "project": "p-qinghe", "users": [OPS]},
        }, **changes,
    }
    monkeypatch.setenv("NEXUS_FEISHU_BINDINGS", json.dumps(rules, ensure_ascii=False))
    return rules


@pytest.fixture(autouse=True)
def isolated(monkeypatch, offline):
    def no_connection(*args, **kwargs):
        pytest.fail("The bridge test must never open a network connection")

    monkeypatch.setattr(socket, "create_connection", no_connection)
    monkeypatch.setattr(socket.socket, "connect", no_connection)
    monkeypatch.setattr(socket, "getaddrinfo", no_connection)
    monkeypatch.setenv("NEXUS_FEISHU_SECRET", SECRET)
    monkeypatch.setenv("NEXUS_INTAKE_OCR", "0")
    configure(monkeypatch)


def image(color="navy"):
    stream = io.BytesIO()
    Image.new("RGB", (20, 12), color).save(stream, "PNG")
    return stream.getvalue()


def note(text, mid="om_note", **changes):
    return {
        "channel": "feishu", "tenant": TENANT, "sender": OPS, "chat": DM, "mode": "direct",
        "id": mid, "part": "text", "mentioned": False, "sent_at": int(time.time()), "reply_to": "",
        "text": text, **changes,
    }


def attachment(mid="om_original", *, raw=None, name="现场.png", text=CAPTION, part="file1", **changes):
    data = image() if raw is None else raw
    return note(text, mid, part=part, file={"name": name, "data": base64.b64encode(data).decode()}, **changes)


def signed(body, *, timestamp=None, key=SECRET, **headers):
    stamp = str(int(time.time()) if timestamp is None else timestamp)
    signature = hmac.digest(key.encode(), stamp.encode() + b"." + body, "sha256").hex()
    return {
        "X-Nexus": "1", "X-Nexus-Channel": "feishu", "X-Nexus-Time": stamp,
        "X-Nexus-Signature": signature, "Content-Type": "application/json", **headers,
    }


def request(client, body, headers, path=PATH):
    # Construct the actual request with no browser cookie jar even when the reviewer is logged in.
    req = client.build_request("POST", path, headers=headers, content=body)
    if "Cookie" not in headers:
        req.headers.pop("cookie", None)
    return client.send(req)


def send(client, event, status=200, **options):
    body = event if isinstance(event, bytes) else json.dumps(event, ensure_ascii=False).encode("utf-8")
    reply = request(client, body, signed(body, **options))
    assert reply.status_code == status, reply.text
    assert "no-store" in reply.headers["cache-control"]
    result = reply.json()
    if status == 200:
        assert set(result) == {"id", "status", "duplicate", "reply"}
        assert type(result["duplicate"]) is bool
    else:
        assert result["detail"]
    return result


def read(client, key):
    response = client.get(f"/api/intake/{key}")
    assert response.status_code == 200, response.text
    return response.json()


def snapshot(client, tables=("customers", "opportunities", "contracts", "projects", "entries", "deliveries")):
    with transaction(client.app.state.cfg.db, write=False) as db:
        return {table: [tuple(row) for row in db.execute(f"SELECT * FROM {table} ORDER BY rowid")]
                for table in tables}


def challenge(result):
    assert result["status"] == "pending" and result["duplicate"] is False
    assert "北牧牧业" not in result["reply"] and "129600" not in result["reply"]
    match = re.fullmatch(
        r"建议将(?:交付照片|发票)存到合同尾号 [A-Za-z0-9]{3} 的项目。请核对原件，10 分钟内回复"
        r"“确认归档 ([a-f0-9]{10})”或“暂不归档 \1”。仅存文件，不改账。", result["reply"],
    )
    assert match, result
    return match[1]


def assert_ignored(result, reply=""):
    assert result == {"status": "ignored", "id": "", "duplicate": False, "reply": reply}


def test_private_confirmation_creates_one_verified_file_and_no_accounting_or_delivery(client):
    login(client)
    before = snapshot(client)
    original = attachment()
    accepted = send(client, original)
    code = challenge(accepted)
    key = accepted["id"]
    details = read(client, key)
    assert (details["source"], details["owner_id"], details["revision"]) == ("feishu_dm", "ops", 1)
    assert details["version_id"] == "" and details["project_id"] == ""
    assert details["proposal"]["project_id"] == PROJECT and details["proposal"]["contract"] == "YC-2025-018"
    assert details["sha256"] == hashlib.sha256(image()).hexdigest()
    assert client.get(f"/api/intake/{key}/preview").content == image()
    assert all(value not in str(details) for value in (TENANT, OPS, DM, "om_original", SECRET, code))
    assert all(name not in details for name in ("message_id", "identity_hash", "part"))
    assert snapshot(client) == before
    received = send(client, note("确认归档 " + code, "om_confirm"))
    assert received == {"id": key, "status": "archived", "duplicate": False, "reply": "原件已归档，未改动台账。"}
    archived = read(client, key)
    assert archived["project_id"] == PROJECT and archived["kind"] == "delivery"
    assert archived["entry_id"] == "" and archived["reviewed_by"] == "ops"
    assert client.get(f"/api/versions/{archived['version_id']}/download").content == image()
    duplicate = send(client, original)
    assert duplicate == {"id": key, "duplicate": True, "status": "archived", "reply": ""}
    assert snapshot(client) == before
    assert client.get("/api/audit/verify?blobs=1").json()["ok"]
    assert code not in str(state(client)["audit"])


@pytest.mark.parametrize(("action", "outcome"), [("确认归档", "archived"), ("暂不归档", "dismissed")])
def test_confirmation_redelivery_is_idempotent_without_second_reply(client, action, outcome):
    first = send(client, attachment())
    command = note(action + " " + challenge(first), "om_decision")
    assert send(client, command)["status"] == outcome
    before = snapshot(client, ("versions", "intake", "entries", "deliveries", "audit"))
    assert send(client, command) == {"status": outcome, "id": first["id"], "duplicate": True, "reply": ""}
    assert snapshot(client, tuple(before)) == before


@pytest.mark.parametrize("extra", [" ", "\n", "\t"])
def test_private_decision_must_be_exact_even_for_signed_requests(client, extra):
    accepted = send(client, attachment())
    result = send(client, note("确认归档 " + challenge(accepted) + extra))
    assert_ignored(result)
    login(client)
    assert read(client, accepted["id"])["status"] == "pending"


def test_configured_group_cannot_be_relabelled_as_private_to_evade_mention_or_project_lock(client):
    send(client, attachment(chat=MENTION, mode="direct", mentioned=False), 403)


def test_signature_covers_raw_bytes_and_disallows_browser_context(client):
    raw = json.dumps(attachment(), ensure_ascii=False).encode()
    auth = signed(raw)
    for override in [
        {"X-Nexus": "0"}, {"X-Nexus-Channel": "weixin"}, {"X-Nexus-Signature": ""},
        {"X-Nexus-Signature": auth["X-Nexus-Signature"].upper()}, {"X-Nexus-Time": "0"},
        {"Origin": "http://testserver"}, {"Cookie": "session=present"}, {"Sec-Fetch-Site": "same-origin"},
    ]:
        assert request(client, raw, {**auth, **override}).status_code == 403
    assert request(client, b" " + raw, auth).status_code == 403
    send(client, raw, 403, key="different-secret")
    send(client, raw, 403, timestamp=int(time.time()) - 310)
    send(client, raw, 403, timestamp=int(time.time()) + 310)
    send(client, raw, 415, **{"Content-Type": "text/plain"})
    send(client, raw, 413, **{"Content-Length": str(18 * 1024**2 + 1)})
    send(client, raw, 200)


def test_disabled_endpoint_and_independent_demo_consent(client, monkeypatch):
    for bindings in ["", "{bad", "null", "[]", "{}"]:
        monkeypatch.setenv("NEXUS_FEISHU_BINDINGS", bindings)
        send(client, attachment(), 403)
    configure(monkeypatch, allow_demo=False)
    send(client, attachment(), 403)
    configure(monkeypatch, allow_demo=1)
    send(client, attachment(), 403)
    configure(monkeypatch)
    for key in ["", "short", "x" * 31]:
        monkeypatch.setenv("NEXUS_FEISHU_SECRET", key)
        send(client, attachment(), 403, key=key)
    assert not snapshot(client, ("intake",))["intake"]


def test_private_confirmation_disabled_and_notes_still_work(client, monkeypatch):
    configure(monkeypatch, confirm_private=False)
    pending = send(client, attachment())
    assert pending["reply"] == "已收到材料。请在收件助手核对归属后再归档。"
    assert_ignored(send(client, note("确认归档 abcdef1234")))
    login(client)
    assert read(client, pending["id"])["status"] == "pending"


def test_source_and_project_acl_are_checked_separately(client, monkeypatch):
    for fields in [
        {"channel": "weixin"}, {"tenant": "another"}, {"sender": "ou_unknown"},
        {"mode": "group", "chat": "oc_unbound", "mentioned": True},
        {"mode": "group", "chat": MENTION, "mentioned": False},
        {"mode": "group", "chat": AUTO, "sender": PEER},
        {"mode": "unknown"},
    ]:
        send(client, attachment(**fields), 403)
    # This sender is in the connector group list but lacks the corresponding customer grant.
    restricted = attachment(mode="group", sender=SALES, chat=MENTION, mentioned=True)
    send(client, restricted, 404)
    configure(monkeypatch, direct_users=[PEER])
    send(client, attachment(), 403)
    configure(monkeypatch, users={OPS: "admin"})
    send(client, attachment(), 403)
    assert snapshot(client, ("intake",))["intake"] == []


@pytest.mark.parametrize(("fields", "status"), [
    ({"id": ""}, 400), ({"sender": None}, 400), ({"reply_to": "om bad"}, 400),
    ({"id": "om_x\x00y"}, 400), ({"chat": "c" * 241}, 400), ({"part": "text"}, 400),
    ({"role": "boss"}, 400), ({"project_id": PROJECT}, 400), ({"owner_id": "sales"}, 400),
    ({"text": "甲" * 1501}, 400), ({"text": "\u202e假"}, 400), ({"mentioned": 1}, 400),
    ({"sent_at": True}, 400), ({"sent_at": 1}, 400), ({"sent_at": 9999999999}, 400),
    ({"file": {"name": "../fake.png", "data": "YQ=="}}, 400),
    ({"file": {"name": "fake.png", "data": "data:image/png;base64,AAAA"}}, 400),
    ({"file": {"name": "fake.png", "data": ""}}, 400),
    ({"file": {"name": "fake.png", "data": "YQ==", "project_id": PROJECT}}, 400),
    ({"file": {"name": "fake.png", "data": "YQ=="}}, 415),
    ({"file": {"name": "fake.exe", "data": "YQ=="}}, 415),
])
def test_rejects_untrusted_fields_and_malformed_files(client, fields, status):
    send(client, {**attachment(), **fields}, status)
    assert not snapshot(client, ("intake",))["intake"]


def test_duplicate_json_fields_malformed_attachment_and_reserved_text_part(client):
    body = json.dumps(attachment()).encode()
    for raw in [b"{broken", b"\xff", b'{"sender":"ou_other",' + body[1:],
                body.replace(b'"name":', b'"name":"earlier.png","name":')]:
        send(client, raw, 400)
    send(client, note("说明", part="unexpected"), 400)
    send(client, attachment(name="不是图片.jpg", raw=image()), 415)
    send(client, attachment(name="文件.pdf", raw=b"%PDF-1.7\ntruncated"), 415)
    send(client, attachment(name="不完整.png", raw=b"\x89PNG\r\n\x1a\n"), 415)
    malformed = attachment()
    malformed["file"]["data"] = "A" * (16 * 1024**2 + 4)
    send(client, malformed, 413)
    assert not snapshot(client, ("intake",))["intake"]


def test_real_pdf_is_parsed_but_existing_original_never_offers_quick_confirmation(client):
    from pathlib import Path

    path = Path(intake_bridge.__file__).with_name("samples") / "bm-delivery-v2.pdf"
    result = send(client, attachment(name="第二批交付清单.pdf", raw=path.read_bytes()))
    assert "确认归档" not in result["reply"]
    login(client)
    row = read(client, result["id"])
    assert row["engine"] == "extract" and "YC-2025-018" in row["content"]
    assert row["proposal"]["same"]["version"] == 2
    assert row["proposal"]["project_id"] == PROJECT


def test_same_message_parts_and_changed_original_are_not_interchangeable(client):
    first = attachment(part="resource_a", text="")
    second = attachment(part="resource_b", raw=image("red"), text="")
    a = send(client, first)
    b = send(client, second)
    assert a["id"] != b["id"]
    assert send(client, first) == dict(a, duplicate=True, reply="")
    send(client, dict(first, file=second["file"]), 409)
    # A single Feishu parent message points at two files. Guessing a part is unsafe.
    assert_ignored(send(client, note(CAPTION, reply_to=first["id"])), PAIR)
    assert_ignored(send(client, note(CAPTION, "om_unspecified")), PAIR)
    login(client)
    assert all(read(client, key)["notes"] == "" for key in [a["id"], b["id"]])
    assert client.get("/api/intake").json()["counts"]["pending"] == 2


def test_concurrent_duplicate_attachment_records_exactly_one_item_and_one_receipt(client):
    same = attachment()
    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(lambda _: send(client, same), range(7)))
    assert len({r["id"] for r in results}) == 1
    assert sum(r["duplicate"] for r in results) == 6
    assert sum(bool(r["reply"]) for r in results) == 1
    assert len(snapshot(client, ("intake",))["intake"]) == 1


def test_supplements_require_same_sender_and_chat_and_one_specific_candidate(client):
    start = int(time.time()) - 500
    original = send(client, attachment(text="", sent_at=start))
    assert "请补充公司名称" in original["reply"]
    for index, fields in enumerate([
        {"reply_to": "om_other"}, {"reply_to": "om_original", "sender": PEER},
        {"reply_to": "om_original", "chat": "oc_other"}, {"reply_to": "om_original", "sent_at": start - 1},
        {},  # No direct reply and the attachment is older than the implicit five-minute window.
    ]):
        assert_ignored(send(client, note(CAPTION, f"om_unmatched_{index}", **fields)), PAIR)
    assert_ignored(send(client, note("早上好", "om_greeting")))
    newer = send(client, attachment("om_new", text="", raw=image("orange")))
    extra = note(CAPTION, "om_explicit", reply_to="om_original")
    linked = send(client, extra)
    assert linked["id"] == original["id"] and challenge(linked)
    assert send(client, extra) == dict(linked, duplicate=True, reply="")
    login(client)
    record = read(client, linked["id"])
    assert record["revision"] == 2 and record["notes"] == CAPTION
    assert len(record["comments"]) == 1 and record["comments"][0]["owner_id"] == "ops"
    assert read(client, newer["id"])["notes"] == ""


def test_implicit_single_candidate_revision_rotation_and_reopen_do_not_revalidate_old_code(client):
    item = send(client, attachment(text=""))
    added = send(client, note(CAPTION))
    first = challenge(added)
    assert item["id"] == added["id"]
    second = challenge(send(client, note("合同号 YC-2025-018", "om_next", reply_to="om_original")))
    assert second != first
    assert_ignored(send(client, note("确认归档 " + first, "om_stale")), EXPIRED)
    dismissed = send(client, note("暂不归档 " + second, "om_dismiss"))
    assert dismissed["status"] == "dismissed" and dismissed["reply"] == "已暂存，不会归入项目。"
    login(client)
    details = read(client, item["id"])
    assert not details["version_id"] and all(first not in c["content"] for c in details["comments"])
    post(client, f"intake/{item['id']}/review", {"revision": details["revision"], "action": "reopen"})
    assert_ignored(send(client, note("确认归档 " + second, "om_replay")), EXPIRED)
    assert read(client, item["id"])["status"] == "pending"


def test_challenge_bound_to_exact_private_identity_sent_time_and_ten_minute_lifetime(client, monkeypatch):
    original = attachment()
    pending = send(client, original)
    command = "确认归档 " + challenge(pending)
    for index, fields in enumerate([{"sender": PEER}, {"chat": "oc_another"}, {"sender": SALES},
                                    {"sent_at": original["sent_at"] - 1}]):
        assert_ignored(send(client, note(command, f"om_changed_{index}", **fields)), EXPIRED)
    configure(monkeypatch, confirm_private=False)
    assert_ignored(send(client, note(command, "om_disallowed")))
    configure(monkeypatch)
    later = int(time.time()) + 605
    # Keep the bridge transport signature fresh while aging only the receipt's confirmation window.
    monkeypatch.setattr(intake_bridge, "time", SimpleNamespace(time=lambda: later))
    assert_ignored(send(client, note(command, "om_expired", sent_at=later), timestamp=later), EXPIRED)
    login(client)
    assert read(client, pending["id"])["status"] == "pending"


def test_group_policy_locks_project_supplements_and_disallows_private_confirmation(client, monkeypatch):
    private = send(client, attachment())
    code = challenge(private)
    group = {"mode": "group", "chat": MENTION, "mentioned": True}
    received = send(client, attachment(text="", **group))
    assert received["id"] != private["id"] and received["reply"] == ""
    assert_ignored(send(client, note("确认归档 " + code, "om_group_command", **group)))
    assert_ignored(send(client, note(CAPTION, "om_unthreaded", **group)))
    linked = send(client, note(CAPTION, "om_thread", reply_to="om_original", **group))
    assert linked["id"] == received["id"] and linked["reply"] == ""
    auto = send(client, attachment(mode="group", chat=AUTO, text="青禾牧场的交付照片"))
    assert auto["reply"] == "" and auto["id"] not in {private["id"], received["id"]}
    login(client)
    assert read(client, private["id"])["status"] == "pending"
    row = read(client, linked["id"])
    assert row["source"] == "feishu_group" and row["source_name"] == "冬储项目群"
    assert row["locked_project_id"] == PROJECT and row["notes"] == CAPTION
    assert read(client, auto["id"])["locked_project_id"] == "p-qinghe"
    post(client, f"intake/{linked['id']}/review", {
        "action": "archive", "kind": "delivery", "revision": row["revision"], "project_id": "p-qinghe",
        "reason": "不得通过更正原因绕过绑定",
    }, 409)
    rules = configure(monkeypatch)
    rules["groups"][MENTION]["project"] = "p-qinghe"
    configure(monkeypatch, **rules)
    send(client, attachment(text="", **group), 409)
    send(client, note(CAPTION, "om_changed_group", reply_to="om_original", **group), 403)


def test_grant_revocation_hides_preview_and_invalidates_confirmation(client):
    permitted = {"sender": SALES, "chat": "oc_sales"}
    hidden = send(client, attachment(**permitted))
    assert "确认归档" not in hidden["reply"]
    login(client, "sales")
    assert not read(client, hidden["id"])["proposal"]["project_id"]
    login(client)
    post(client, "customers/c-beimu/grants", {"user_ids": ["sales"]})
    scoped = send(client, attachment("om_granted", raw=image("green"), **permitted))
    code = challenge(scoped)
    peer = send(client, attachment("om_peer", raw=image("red")))
    login(client, "sales")
    assert client.get(f"/api/intake/{scoped['id']}/preview").content == image("green")
    assert client.get(f"/api/intake/{peer['id']}").status_code == 404
    login(client)
    post(client, "customers/c-beimu/grants", {"user_ids": []})
    assert_ignored(send(client, note("确认归档 " + code, "om_after_revoke", **permitted)), EXPIRED)
    login(client, "sales")
    for suffix in ("", "/preview"):
        assert client.get(f"/api/intake/{scoped['id']}{suffix}").status_code == 404
    assert scoped["id"] not in str(client.get("/api/intake").json())
    post(client, f"intake/{scoped['id']}/review", {"action": "dismiss", "revision": 1}, 404)
    login(client)
    assert read(client, scoped["id"])["status"] == "pending"


def test_same_customer_and_project_title_require_contract_and_never_reuse_across_projects(client):
    login(client)
    original = get_row(client, "contracts", "k-beimu")
    vid = original["version_id"]
    second = post(client, "contracts", {
        "opportunity_id": original["opportunity_id"], "title": original["title"],
        "number": "BM-2026-901", "amount": 12000, "version_id": vid,
    })["id"]
    post(client, f"contracts/{second}/submit")
    post(client, f"contracts/{second}/review", {"approved": True, "comment": "核对完成", "version_id": vid})
    another = post(client, f"contracts/{second}/sign", {"version_id": vid, "signed_date": "2026-01-01"})["id"]
    before = snapshot(client)

    pending = send(client, attachment())
    assert "确认归档" not in pending["reply"]
    p = read(client, pending["id"])["proposal"]
    assert not p["project_id"] and any("多个项目" in warning for warning in p["warnings"])
    selected = send(client, note("合同号 YC-2025-018", reply_to="om_original"))
    assert selected["id"] == pending["id"]
    send(client, note("确认归档 " + challenge(selected), "om_accept_a"))
    second_file = send(client, attachment("om_other_project", text=CAPTION + " 合同号 BM-2026-901"))
    send(client, note("确认归档 " + challenge(second_file), "om_accept_b"))
    a, b = [read(client, r["id"]) for r in (selected, second_file)]
    assert a["name"] == b["name"] and a["sha256"] == b["sha256"]
    assert a["project_id"] == PROJECT and b["project_id"] == another
    assert a["version_id"] != b["version_id"]
    a_doc, b_doc = [get_row(client, "versions", rec["version_id"])["document_id"] for rec in (a, b)]
    assert a_doc != b_doc
    assert get_row(client, "documents", a_doc)["project_id"] == PROJECT
    assert get_row(client, "documents", b_doc)["project_id"] == another
    same = send(client, attachment("om_same_project", text=CAPTION + " 合同号 YC-2025-018"))
    assert same["reply"] == "该项目已有相同文件。请在收件助手核对，确认后可复用原件。"
    assert read(client, same["id"])["proposal"]["same"]["id"] == a["version_id"]
    saved = post(client, f"intake/{same['id']}/review", {
        "revision": 1, "action": "archive", "kind": "delivery", "project_id": PROJECT,
    })
    assert saved["reused"] is True and saved["version_id"] == a["version_id"]
    assert snapshot(client) == before


@pytest.mark.parametrize("caption", [
    "北牧牧业和青禾牧场第二批交付照片",
    "北牧牧业 第二批交付现场 合同号 YC-2099-9999",
    "北牧牧业 交付现场照片已发错，请勿归档",
    "北牧牧业 发票与现场交付照片",
    "北牧牧业 发票号码 FP-0108 价税合计 129600.00",
])
def test_conflicting_or_caption_only_evidence_prevents_quick_confirmation(client, caption):
    result = send(client, attachment(text=caption))
    assert result["status"] == "pending" and "确认归档" not in result["reply"]
    login(client)
    p = read(client, result["id"])["proposal"]
    assert p["warnings"] and not p["entry"]
    assert p["invoice"] == "" and p["cents"] is None


def mock_ocr(monkeypatch, number, amount):
    from server import intake_ocr

    monkeypatch.setenv("NEXUS_INTAKE_OCR", "1")
    monkeypatch.setattr(intake_ocr, "read_text", lambda _path, _name:
                        f"北牧牧业\n合同编号 YC-2025-018\n发票号码 {number}\n价税合计 {amount}")


def test_recognized_invoice_private_confirmation_preserves_entire_ledger_including_entry_files(client, monkeypatch):
    mock_ocr(monkeypatch, "FP-0108", "129,600.00")
    login(client)
    ledger = snapshot(client)
    proposal = send(client, attachment(text="北牧牧业的发票", name="复印件.png"))
    code = challenge(proposal)
    row = read(client, proposal["id"])
    assert row["engine"] == "ocr"
    assert row["proposal"]["entry"]["match"] is True
    assert row["proposal"]["entry"]["cents"] == 12_960_000
    assert "尾号 018" in proposal["reply"] and "FP-0108" not in proposal["reply"]
    assert send(client, note("确认归档 " + code))["status"] == "archived"
    saved = read(client, row["id"])
    assert saved["project_id"] == PROJECT and saved["kind"] == "invoice"
    assert saved["entry_id"] == "" and saved["version_id"]
    assert snapshot(client) == ledger


def test_private_mismatch_receipt_does_not_expose_amount_or_change_ledger(client, monkeypatch):
    mock_ocr(monkeypatch, "FP-0128", "128,933.00")
    login(client)
    before = snapshot(client)
    pending = send(client, attachment(text="北牧牧业的发票", name="原件.png"))
    assert pending["reply"] == "票号已登记，金额未能核对一致。请在收件助手查看原件，台账未改动。"
    assert pending["status"] == "pending"
    assert snapshot(client) == before


def test_invoice_changed_since_proposal_disables_confirmation(client, monkeypatch):
    mock_ocr(monkeypatch, "FP-0108", "129,600.00")
    login(client)
    pending = send(client, attachment(text="北牧牧业的发票", name="原件.png"))
    code = challenge(pending)
    identifier = read(client, pending["id"])["proposal"]["entry"]["id"]
    post(client, f"entries/{identifier}", {"amount": "129599.32"})
    changed = snapshot(client)
    assert_ignored(send(client, note("确认归档 " + code)), EXPIRED)
    refreshed = read(client, pending["id"])
    assert refreshed["status"] == "pending" and refreshed["proposal"]["entry"]["match"] is False
    assert snapshot(client) == changed


def test_invoice_linked_to_superseded_delivery_with_different_amount_requires_web_review(client, monkeypatch):
    mock_ocr(monkeypatch, "FP-0128", "129,600.00")
    login(client)
    before = snapshot(client)
    pending = send(client, attachment(text="北牧牧业的发票", name="原件.png"))
    assert "确认归档" not in pending["reply"]
    p = read(client, pending["id"])["proposal"]
    assert p["entry"]["match"] is True
    assert pending["reply"] == "票号和金额与台账相符，关联的交付清单已有变化。请在收件助手核对两版差异，台账未改动。"
    diff = p["difference"]
    assert (diff["linked"]["version"], diff["linked"]["cents"]) == (2, 12_960_000)
    assert (diff["latest"]["version"], diff["latest"]["cents"]) == (3, 12_798_000)
    assert diff["delta_cents"] == -162_000
    assert snapshot(client) == before


def test_conflicting_identity_after_inspection_does_not_commit_file(client, monkeypatch):
    real_inspect = intake_bridge.inspect_input

    def inspect_and_revoke(*args):
        checked = real_inspect(*args)
        configure(monkeypatch, direct_users=[])
        return checked

    monkeypatch.setattr(intake_bridge, "inspect_input", inspect_and_revoke)
    send(client, attachment(), 403)
    assert not snapshot(client, ("intake",))["intake"]


def test_corrupted_original_cannot_be_archived_using_valid_challenge(client):
    from server.objects import object_path

    original = send(client, attachment())
    code = challenge(original)
    before = snapshot(client, ("entries", "versions", "documents", "deliveries"))
    # Only the copy in the disposable fixture is modified.
    path = object_path(client.app.state.cfg, hashlib.sha256(image()).hexdigest())
    path.write_bytes(image("green"))
    send(client, note("确认归档 " + code), 409)
    assert snapshot(client, tuple(before)) == before
    login(client)
    assert read(client, original["id"])["status"] == "pending"


def test_project_archived_after_receipt_blocks_confirmation_and_additional_group_material(client):
    pending = send(client, attachment())
    code = challenge(pending)
    login(client)
    archive(client, "projects", PROJECT)
    assert_ignored(send(client, note("确认归档 " + code)), EXPIRED)
    send(client, attachment("om_archived", mode="group", chat=MENTION, mentioned=True), 409)
    assert read(client, pending["id"])["status"] == "pending"


def test_direct_chat_pinning_is_enforced_independently_of_user_mapping(client, monkeypatch):
    configure(monkeypatch, direct_chats={OPS: DM})
    send(client, attachment(chat="oc_unverified"), 403)
    send(client, attachment(sender=PEER), 403)
    assert challenge(send(client, attachment()))


def test_attachment_caption_is_never_executed_as_confirmation_and_codes_are_not_persisted(client):
    target = send(client, attachment())
    code = challenge(target)
    command = "确认归档 " + code
    unrelated = send(client, attachment("om_also_file", raw=image("red"), text=command))
    assert unrelated["status"] == "pending"
    login(client)
    assert read(client, target["id"])["status"] == "pending"
    assert read(client, unrelated["id"])["message_text"] == ""
    signed_command = note(command, "om_concurrent")
    before = snapshot(client, ("versions",))
    with ThreadPoolExecutor(max_workers=4) as pool:
        replies = list(pool.map(lambda _: send(client, signed_command), range(5)))
    assert [r["status"] for r in replies] == ["archived"] * 5
    assert {r["id"] for r in replies} == {target["id"]}
    assert sum(r["duplicate"] for r in replies) == 4 and sum(bool(r["reply"]) for r in replies) == 1
    assert len(snapshot(client, ("versions",))["versions"]) == len(before["versions"]) + 1
    records = snapshot(client, ("intake", "intake_commands", "intake_notes", "audit"))
    assert len(records["intake_commands"]) == 1 and code not in str(records)
    assert read(client, unrelated["id"])["status"] == "pending"


class InMemoryResponse(io.BytesIO):
    def __init__(self, data, status=200):
        super().__init__(data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode())
        self.status = status

    def getheader(self, key, default=None):
        return str(len(self.getbuffer())) if key == "Content-Length" else default


@pytest.mark.parametrize("use_sdk", [False, True], ids=["event-model", "official-sdk"])
@pytest.mark.parametrize("coalesce", [False, True], ids=["immediate", "forwarded-with-note"])
def test_real_connector_bridge_and_receipts_using_simulated_feishu_only(client, monkeypatch, use_sdk, coalesce):
    """Run the connector's real filters, HMAC, HTTP parser and response policy with no network."""
    if use_sdk:
        pytest.importorskip("lark_oapi", reason="Optional Feishu SDK needs its independent requirements")
    from connectors.feishu import transport
    from connectors.feishu.config import Credentials, Policy
    from connectors.feishu.listener import dispatcher
    from connectors.feishu.messages import parse_event
    from connectors.feishu.receiver import Receiver

    configure(monkeypatch, direct_chats={OPS: DM})
    login(client)
    before = snapshot(client)
    traces, replies, downloads = [], [], []
    app_id = "cli_synthetic"
    bot_id = "ou_mock_bot"

    class OfflineConnection:
        def __init__(self, host, port=None, *, timeout):
            self.host = host
            assert host in {"127.0.0.1", "open.feishu.cn", "accounts.feishu.cn"}
            assert port == (18738 if host == "127.0.0.1" else None) and timeout > 0

        def request(self, method, path, body, headers):
            if self.host == "127.0.0.1":
                assert method == "POST" and path == PATH
                response = request(client, body, headers)
                assert response.status_code == 200, response.text
                traces.append((json.loads(body), response.json()))
                self.response = InMemoryResponse(response.content, response.status_code)
                return
            if self.host == "accounts.feishu.cn":
                assert (method, path) == ("POST", "/oauth/v3/token")
                self.response = InMemoryResponse({
                    "code": 0, "token_type": "Bearer", "access_token": "fake-memory-token", "expires_in": 7200,
                })
                return
            assert headers["Authorization"] == "Bearer fake-memory-token"
            if method == "GET" and path == "/open-apis/bot/v3/info":
                self.response = InMemoryResponse({"code": 0, "bot": {"open_id": bot_id}})
            elif method == "GET" and path == f"/open-apis/im/v1/chats/{MENTION}":
                self.response = InMemoryResponse({"code": 0, "data": {
                    "external": False, "tenant_key": TENANT, "chat_mode": "group", "chat_status": "normal",
                }})
            elif method == "GET" and path in {
                "/open-apis/im/v1/messages/om_img/resources/img_main?type=image",
                "/open-apis/im/v1/messages/om_group/resources/img_group?type=image",
            }:
                downloads.append(path)
                self.response = InMemoryResponse(image("red" if "img_group" in path else "navy"))
            elif method == "POST" and path.endswith("/reply"):
                payload = json.loads(body)
                assert payload["msg_type"] == "text" and payload["uuid"] and "receive_id" not in payload
                replies.append((path, json.loads(payload["content"])["text"]))
                self.response = InMemoryResponse({"code": 0})
            else:
                pytest.fail("Unexpected Feishu API request")

        def getresponse(self):
            return self.response

        def close(self):
            pass

    monkeypatch.setattr(http.client, "HTTPConnection", OfflineConnection)
    monkeypatch.setattr(http.client, "HTTPSConnection", OfflineConnection)
    monkeypatch.setattr(transport, "time", SimpleNamespace(
        time=time.time, monotonic=time.monotonic, sleep=lambda _delay: None,
    ))
    policy = Policy.parse({
        "tenant": TENANT, "direct_users": [OPS], "direct_replies": True,
        "groups": {MENTION: {"mode": "mention", "users": [OPS]}},
    })
    creds = Credentials(app_id, "synthetic-only", SECRET.encode())
    api = transport.Feishu(creds)
    bot = api.bot_id()
    receiver = Receiver(policy, api, transport.Bridge(policy.loopback_port, creds.bridge_secret), coalesce=coalesce)

    def deliver(mid, kind, content, *, reply_to="", sender=OPS, group=False, mention=False):
        raw = {
            "schema": "2.0",
            "header": {"app_id": app_id, "tenant_key": TENANT, "event_type": "im.message.receive_v1"},
            "event": {
                "sender": {"sender_type": "user", "tenant_key": TENANT, "sender_id": {"open_id": sender}},
                "message": {
                    "chat_id": MENTION if group else DM, "chat_type": "group" if group else "p2p",
                    "message_id": mid, "message_type": kind, "parent_id": reply_to,
                    "content": json.dumps(content, ensure_ascii=False), "create_time": str(int(time.time() * 1000)),
                    "mentions": [{"id": {"open_id": bot_id}, "mentioned_type": "bot",
                                  "tenant_key": TENANT, "key": "@_user_1"}] if mention else [],
                },
            },
        }
        blob = json.dumps(raw).encode()
        if use_sdk:
            decoded = []
            dispatcher(decoded.append)._do_without_validation(blob)
            assert len(decoded) == 1
            event = decoded[0]
        else:
            event = json.loads(blob, object_hook=lambda obj: SimpleNamespace(**obj))
        item = parse_event(event, policy, app_id, bot)
        if item is not None:
            assert receiver.process(item)

    deliver("om_bad", "image", {"image_key": "img_bad"}, sender=PEER)
    deliver("om_bad", "image", {"image_key": "img_bad"}, group=True)
    deliver("om_chat", "text", {"text": "晚饭吃什么"})
    assert not downloads and not traces and not replies
    deliver("om_img", "image", {"image_key": "img_main"})
    uploaded, initial = traces[-1]
    assert uploaded["part"] == hashlib.sha256(b"img_main").hexdigest()
    assert initial["status"] == "pending" and "请补充公司名称" in initial["reply"]
    deliver("om_clarify", "text", {"text": CAPTION}, reply_to="om_img")
    supplemental, proposal = traces[-1]
    assert supplemental["part"] == "text" and supplemental["reply_to"] == "om_img"
    assert proposal["id"] == initial["id"]
    code = challenge(proposal)
    deliver("om_confirm", "text", {"text": "确认归档 " + code})
    assert traces[-1][1]["status"] == "archived"
    deliver("om_confirm", "text", {"text": "确认归档 " + code})
    assert traces[-1][1]["duplicate"] is True and traces[-1][1]["reply"] == ""
    deliver("om_group", "post", {"content": [[{"tag": "at", "user_id": "@_user_1"},
                                              {"tag": "text", "text": CAPTION},
                                              {"tag": "img", "image_key": "img_group"}]]},
            group=True, mention=True)
    envelope, group_result = traces[-1]
    assert envelope["mode"] == "group" and envelope["mentioned"] is True
    assert group_result["status"] == "pending" and group_result["reply"] == ""
    assert read(client, group_result["id"])["locked_project_id"] == PROJECT
    assert len(downloads) == 2
    receiver.flush(closing=True)
    first = [] if coalesce else [("/open-apis/im/v1/messages/om_img/reply", initial["reply"])]
    assert replies == first + [
        ("/open-apis/im/v1/messages/om_clarify/reply", proposal["reply"]),
        ("/open-apis/im/v1/messages/om_confirm/reply", "原件已归档，未改动台账。"),
    ]
    archived = read(client, initial["id"])
    assert archived["status"] == "archived" and archived["project_id"] == PROJECT
    assert client.get(f"/api/versions/{archived['version_id']}/download").content == image()
    assert snapshot(client) == before


def enable_test_cloud(client, monkeypatch, during=None):
    from dataclasses import replace
    from server import intake_cloud
    monkeypatch.setattr(client.app.state, 'cfg', replace(client.app.state.cfg, ai_enabled=True))
    monkeypatch.setenv("NEXUS_DEMO_ANALYZE","1")
    monkeypatch.setattr(intake_cloud, 'active', lambda:'qwen-plus')
    calls = []
    def decide(model, payload):
        calls.append(json.loads(payload))
        assert model == "qwen-plus"
        # A fresh writer can run, even while a simulated model is answering.
        with transaction(client.app.state.cfg.db) as db:
            if during:
                during(db)
        line = next(i for i,r in enumerate(calls[-1]['rows'],1) if 'contract' in r['kinds'])
        return dict(line=line,kind="contract",focus="version")
    monkeypatch.setattr(intake_cloud,"_classify",decide)
    return calls


def test_dm_masked_features_first_then_read_verifies_no_financial_writes(client,monkeypatch):
    from server import intake_cloud
    from connectors.feishu.replies import safe_reply
    mock_ocr(monkeypatch, "FP-0128", "129,600.00")
    calls=enable_test_cloud(client,monkeypatch)
    login(client)
    before = snapshot(client)
    event=attachment(text="北牧牧业的发票",name="原件.png")
    receipt=send(client,event)
    assert receipt['reply']==intake_cloud.DM_VERSION==safe_reply(receipt['reply'])
    assert safe_reply(intake_cloud.DM_DELIVERY)==intake_cloud.DM_DELIVERY
    assert receipt['status']=='pending' and len(calls)==1 and calls[0]['diff']
    for word in ['129,600','0128','2025','018','北牧牧业','om_original','原件.png']:
        assert word not in json.dumps(calls,ensure_ascii=False)
    assert send(client,event)['duplicate'] and len(calls)==1
    assert client.get('/api/intake').json()['cloud_model']=='qwen-plus'
    rid=receipt['id']
    evidence=post(client,'intake/'+rid+'/read',dict(revision=1))
    assert evidence['quote']=='合同编号 YC-2025-018' and evidence['channel']=='masked'
    assert len(calls)==2 and snapshot(client)==before
    assert read(client,rid)['status']=='pending'


def test_dm_omits_stale_reply_after_edit_while_remote_is_busy(client,monkeypatch):
    mock_ocr(monkeypatch, "FP-0128", "129,600.00")
    calls=enable_test_cloud(client,monkeypatch,lambda db:db.execute('UPDATE intake SET revision=revision+1'))
    before=snapshot(client)
    receipt=send(client,attachment(text="北牧牧业的发票",name="原件.png"))
    assert receipt['reply']=='' and len(calls)==1
    assert snapshot(client)==before


def test_auto_masked_does_not_touch_challenges_or_group_posts(client,monkeypatch):
    calls=enable_test_cloud(client,monkeypatch)
    challenge(send(client, attachment()))
    result=send(client, attachment(mid="om_other",mode="group",chat=MENTION,mentioned=True))
    assert not result['reply'] and not calls
