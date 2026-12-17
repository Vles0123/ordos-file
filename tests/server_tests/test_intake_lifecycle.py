"""Receipt → review → evidence → encrypted recovery, entirely in disposable workspaces."""
from __future__ import annotations

import hashlib
import io
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from PIL import Image

from server import backup, intake
from server.intake_match import extract_facts
from server.main import create_app
from server.objects import object_path
from server.store import transaction

from .conftest import archive, get_row, login, post, state


INVOICE = (Path(__file__).resolve().parents[2] / "web/public/intake/invoice.pdf").read_bytes()
SECRET = {"passphrase": "本地收件临时备份-2026"}
RESTORE = {**SECRET, "confirm": "恢复"}


@pytest.fixture(autouse=True)
def local_only(monkeypatch, offline):
    monkeypatch.setenv("NEXUS_INTAKE_OCR", "0")
    for key in ("NEXUS_FEISHU_SECRET", "NEXUS_FEISHU_BINDINGS"):
        monkeypatch.delenv(key, raising=False)


def photo(fmt="PNG", color="navy"):
    output = io.BytesIO()
    Image.new("RGB", (160, 96), color).save(output, format=fmt)
    return output.getvalue()


def push(client, message, *, raw=INVOICE, name="invoice.pdf", source="demo_dm", status=200, **fields):
    result = client.post("/api/intake/upload", data=dict(source=source, message=message, **fields),
                         files={"file": (name, raw, "application/octet-stream")})
    assert result.status_code == status, result.text
    return result.json()


def detail(client, item):
    result = client.get(f"/api/intake/{item['id']}")
    assert result.status_code == 200, result.text
    return result.json()


def review(client, item, action="archive", *, status=200, **fields):
    body = {"action": action, "revision": item["revision"], **fields}
    return post(client, f"intake/{item['id']}/review", body, status)


def binding(item):
    proposal = item["proposal"]
    entry = proposal["entry"]
    return dict(kind="invoice", project_id=proposal["project_id"],
                entry_id=entry["id"], entry_updated_at=entry["updated_at"])


def test_money_and_invoice_come_from_original_only():
    hint = "发票号码 FP-9999 价税合计 ￥129,600.00"
    facts = extract_facts("", hint, hint + ".jpg")
    assert facts["kind"] == "invoice" and not facts["invoice"] and facts["cents"] is None
    body = "发票号：ＦＰ－０１２８\n价税合计（大写）：（小写）￥１２９，６００．０１\n第二批"
    facts = extract_facts(body, hint, "发票 FP-9999.pdf")
    assert (facts["invoice"], facts["cents"], facts["batch"]) == ("FP-0128", 12960001, "第二批")
    ambiguous = extract_facts(body + "\n" + hint + "\n第一批", "", "")
    assert ambiguous["multiple"] and not ambiguous["invoice"]
    assert ambiguous["cents"] is None and not ambiguous["batch"]


@pytest.mark.parametrize(("fmt", "name", "mime"), [
    ("PNG", "现场.png", "image/png"), ("JPEG", "现场.JPG", "image/jpeg"), ("WEBP", "现场.webp", "image/webp"),
])
def test_photo_keeps_original_and_requires_manual_review(client, fmt, name, mime):
    login(client)
    raw = photo(fmt)
    before = state(client)
    item = push(client, "local-photo", source="upload", name=name, raw=raw,
                caption="北牧牧业 第二批交付现场")["item"]
    assert item["status"] == "pending" and not item["version_id"]
    assert item["engine"] == "none" and not item["content"]
    assert item["sha256"] == hashlib.sha256(raw).hexdigest()
    assert item["proposal"]["project_id"] == "p-beimu" and item["proposal"]["kind"] == "delivery"
    inbox = client.get("/api/intake").json()
    assert inbox["counts"] == {"pending": 1, "archived": 0, "dismissed": 0}
    summary, = inbox["items"]
    assert summary["id"] == item["id"] and summary["message_ref"] == hashlib.sha256(b"local-photo").hexdigest()[:12]
    assert not {"message_id", "message_text", "identity_hash", "content", "proposal"} & summary.keys()
    preview = client.get(f"/api/intake/{item['id']}/preview")
    assert preview.content == raw and preview.headers["content-type"] == mime
    assert "no-store" in preview.headers["cache-control"]
    after = state(client)
    for table in ("entries", "versions", "documents", "deliveries"):
        assert after[table] == before[table]


def test_invalid_files_and_invalid_upload_context_never_create_receipts(client, monkeypatch):
    push(client, "unsigned", status=401)
    login(client)
    push(client, "not-real", source="feishu_dm", status=403)
    push(client, "no-group", source="demo_group", status=400)
    push(client, "not-group", group_project="p-beimu", status=400)
    push(client, "bad id", status=400)
    push(client, "control", caption="无效\u202e文本", status=400)
    push(client, "missing", raw=b"", status=400)
    push(client, "unfinished", raw=INVOICE.split(b"%%EOF")[0], status=415)
    push(client, "bad-image", name="照片.png", raw=photo()[:40], status=415)
    push(client, "wrong-file", name="照片.jpg", raw=photo(), status=415)
    push(client, "unsupported", name="说明.txt", raw=b"text", status=415)
    animated = io.BytesIO()
    Image.new("RGB", (64, 64), "red").save(animated, format="PNG", save_all=True,
                                          append_images=[Image.new("RGB", (64, 64), "blue")])
    push(client, "animation", name="动态图.png", raw=animated.getvalue(), status=415)
    monkeypatch.setattr(intake, "MAX_PIXELS", 100)
    push(client, "large-photo", name="照片.png", raw=photo(), status=415)
    monkeypatch.setattr(intake, "MAX_BYTES", 64)
    push(client, "large-file", status=413)
    assert not client.get("/api/intake").json()["items"]


def test_comments_recompute_suggestion_dismiss_reopen_and_freeze(client):
    login(client)
    item = push(client, "initial", name="记录.png", raw=photo())["item"]
    assert not item["proposal"]["project_id"]
    review(client, item, "comment", caption="", status=400)
    review(client, item, "comment", caption="测试", revision=True, status=409)
    comment = "北牧牧业 第二批交付现场"
    edited = review(client, item, "comment", caption=comment)["item"]
    assert edited["revision"] == item["revision"] + 1 and edited["notes"] == comment
    assert edited["comments"][0]["owner_id"] == "boss" and edited["comments"][0]["content"] == comment
    assert edited["proposal"]["project_id"] == "p-beimu"
    review(client, item, "dismiss", status=409)
    paused = review(client, edited, "dismiss")["item"]
    assert paused["status"] == "dismissed"
    review(client, paused, "comment", caption="旧说明", status=409)
    target = dict(project_id="p-beimu", kind="delivery")
    review(client, paused, **target, status=409)
    resumed = review(client, paused, "reopen")["item"]
    assert resumed["status"] == "pending" and resumed["comments"] == edited["comments"]
    before = state(client)["deliveries"]
    saved = review(client, resumed, **target)
    closed = detail(client, item)
    assert closed["status"] == "archived" and closed["version_id"] == saved["version_id"]
    assert closed["reviewed_by"] == "boss" and not closed["entry_id"]
    for action in ("comment", "dismiss", "reopen", "archive"):
        review(client, closed, action, caption="补记", **target, status=409)
    assert detail(client, item) == closed and state(client)["deliveries"] == before


def test_pdf_suggests_exact_invoice_and_version_delta_only_binds_on_approval(client):
    login(client)
    before = state(client)
    item = push(client, "invoice-001", name="图纸.pdf")["item"]
    p = item["proposal"]
    assert item["engine"] == "extract" and "FP-0128" in item["content"]
    assert (p["project_id"], p["customer_id"], p["contract"]) == ("p-beimu", "c-beimu", "YC-2025-018")
    assert p["invoice"] == p["entry"]["number"] == "FP-0128" and p["entry"]["match"]
    assert p["cents"] == p["entry"]["cents"] == 12960000
    diff = p["difference"]
    assert diff["linked"]["version"] == 2 and diff["latest"]["version"] == 3
    assert (diff["delta_cents"], diff["delta_tons"]) == (-162000, "-1.50")
    eid = p["entry"]["id"]
    original = next(row for row in before["entries"] if row["id"] == eid)
    assert original["version_ids"] == [diff["linked"]["id"]]
    assert state(client)["entries"] == before["entries"]
    login(client, "ops")
    approved = review(client, item, **binding(item))
    assert approved["entry_id"] == eid and not approved["reused"]
    assert detail(client, item)["reviewed_by"] == "ops"
    updated = get_row(client, "entries", eid)
    assert updated["version_ids"] == [diff["linked"]["id"], approved["version_id"]]
    for key in ("kind", "amount", "number", "date", "note", "project_id", "customer_id"):
        assert original[key] == updated[key]
    after = state(client)
    assert len(before["entries"]) == len(after["entries"])
    assert len(before["versions"]) + 1 == len(after["versions"])
    assert before["deliveries"] == after["deliveries"]
    assert get_row(client, "versions", approved["version_id"])["sha256"] == hashlib.sha256(INVOICE).hexdigest()


def test_exact_match_still_allows_file_only_then_explicitly_link_same_version(client):
    login(client)
    item = push(client, "archive-only")["item"]
    before = state(client)["entries"]
    assert item["proposal"]["entry"]["match"]
    first = review(client, item, project_id="p-beimu", kind="invoice")
    assert not first["entry_id"] and state(client)["entries"] == before
    repeated = push(client, "bind-separately")["item"]
    second = review(client, repeated, **binding(repeated))
    assert second["reused"] and first["version_id"] == second["version_id"]
    assert not detail(client, item)["entry_id"]
    assert detail(client, repeated)["entry_id"] == second["entry_id"]
    assert get_row(client, "entries", second["entry_id"])["version_ids"].count(first["version_id"]) == 1


def test_source_replay_is_idempotent_and_same_bytes_reuse_only_inside_project(client):
    login(client)
    first = push(client, "same-message")["item"]
    replay = push(client, "same-message", name="改名.pdf", caption="其他说明")
    assert replay["duplicate"] and replay["item"] == first
    push(client, "same-message", raw=INVOICE + b"\n", status=409)
    one = review(client, first, **binding(first))
    closed = push(client, "same-message")
    assert closed["duplicate"] and closed["item"]["status"] == "archived"
    assert closed["item"]["version_id"] == one["version_id"]
    review(client, first, **binding(first), status=409)
    after_first = state(client)
    second = push(client, "new-message", name="另一份.pdf")["item"]
    assert first["id"] != second["id"] and second["proposal"]["same"]["id"] == one["version_id"]
    two = review(client, second, **binding(second))
    assert two["reused"] and two["version_id"] == one["version_id"]
    after_second = state(client)
    for table in ("entries", "versions", "documents"):
        assert after_first[table] == after_second[table]
    separate = push(client, "same-message", source="demo_group", group_project="p-qinghe")["item"]
    third = review(client, separate, kind="invoice", project_id="p-qinghe", reason="纸质原件另行核对")
    assert not third["reused"] and third["version_id"] != one["version_id"]
    assert not third["entry_id"] and state(client)["entries"] == after_first["entries"]


def test_concurrent_confirmation_of_same_revision_writes_once(client):
    login(client)
    item = push(client, "two-reviewers")["item"]
    body = dict(action="archive", revision=item["revision"], **binding(item))
    before = state(client)

    def confirm():
        return client.post(f"/api/intake/{item['id']}/review", json=body)

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(confirm) for _ in range(2)]
        responses = sorted((future.result() for future in futures), key=lambda r: r.status_code)
    assert [r.status_code for r in responses] == [200, 409]
    saved = responses[0].json()
    assert detail(client, item)["version_id"] == saved["version_id"]
    assert len(state(client)["versions"]) == len(before["versions"]) + 1
    row = get_row(client, "entries", saved["entry_id"])
    assert row["version_ids"].count(saved["version_id"]) == 1


def test_sales_rights_rechecked_on_preview_replay_and_archive(client):
    login(client)
    boss_item = push(client, "boss-only", source="demo_group", group_project="p-qinghe",
                     name="记录.png", raw=photo())["item"]
    login(client, "sales")
    assert client.get(f"/api/intake/{boss_item['id']}").status_code == 404
    push(client, "no-customer", source="demo_group", group_project="p-beimu", status=404)
    own = push(client, "own-invoice")["item"]
    p = own["proposal"]
    assert not p["project_id"] and not p["customer_id"] and not p["contract"]
    assert not p["entry"] and not p["difference"] and not p["same"]
    assert "p-beimu" not in str(client.get("/api/intake").json()["projects"])
    review(client, own, kind="invoice", project_id="p-beimu", reason="测试手动选择", status=404)
    login(client)
    post(client, "customers/c-beimu/grants", {"user_ids": ["sales"]})
    login(client, "sales")
    granted = push(client, "granted-invoice")["item"]
    assert granted["proposal"]["project_id"] == "p-beimu"
    review(client, granted, **binding(granted), status=403)
    login(client)
    post(client, "customers/c-beimu/grants", {"user_ids": []})
    login(client, "sales")
    assert granted["id"] not in str(client.get("/api/intake").json())
    for suffix in ("", "/preview"):
        assert client.get(f"/api/intake/{granted['id']}{suffix}").status_code == 404
    review(client, granted, "dismiss", status=404)
    push(client, "granted-invoice", status=404)
    login(client, "ops")
    assert detail(client, granted)["owner_id"] == "sales"
    review(client, granted, **binding(granted))


def test_unknown_contract_prevents_unique_customer_fallback_and_forged_ledger_values(client):
    login(client)
    current = push(client, "right-code")["item"]
    hint = "北牧牧业 合同号 YC-2025-0187 发票号码 FP-0128 价税合计 ￥129,600.00"
    item = push(client, "wrong-code", name="记录.png", raw=photo(), caption=hint)["item"]
    p = item["proposal"]
    assert p["customer_id"] == "c-beimu" and not p["project_id"] and not p["entry"]
    assert not p["invoice"] and p["cents"] is None and p["warnings"]
    target = dict(kind="invoice", project_id="p-beimu")
    review(client, item, **target, status=409)
    review(client, item, **binding(current), reason="线下确认票号", status=409)
    before = state(client)["entries"]
    result = review(client, item, **target, reason="线下核实合同编号")
    assert not result["entry_id"] and state(client)["entries"] == before


def test_no_clues_or_negative_note_keep_assignment_manual(client):
    login(client)
    item = push(client, "no-clues", name="无题.png", raw=photo())["item"]
    p = item["proposal"]
    assert p["kind"] == "other" and not p["project_id"] and not p["customer_id"]
    review(client, item, project_id="", kind="other", status=400)
    review(client, item, project_id="p-beimu", kind="unknown", status=400)
    changed = review(client, item, "comment", caption="北牧牧业，暂缓归档")["item"]
    assert changed["proposal"]["warnings"] and not changed["proposal"]["project_id"]
    assert changed["status"] == "pending" and not changed["version_id"]
    assert review(client, changed, "dismiss")["item"]["status"] == "dismissed"


@pytest.mark.parametrize("source", ["demo_dm", "demo_group"])
def test_conflicting_customer_needs_reason_and_group_cannot_be_redirected(client, source):
    login(client)
    valid = push(client, "valid-proposal")["item"]
    fields = dict(group_project="p-qinghe") if source == "demo_group" else dict(caption="青禾牧场")
    item = push(client, "wrong-customer", source=source, **fields)["item"]
    p = item["proposal"]
    assert p["conflict"] and not p["project_id"] and not p["entry"] and not p["difference"]
    reason = "接收人已线下核实"
    review(client, item, **binding(valid), reason=reason, status=409)
    if source == "demo_group":
        review(client, item, kind="invoice", project_id="p-beimu", reason=reason, status=409)
    pid = item["locked_project_id"] or "p-beimu"
    review(client, item, project_id=pid, kind="invoice", reason="核对", status=409)
    result = review(client, item, project_id=pid, kind="invoice", reason=reason)
    assert not result["entry_id"] and detail(client, item)["reason"] == reason


def test_amount_mismatch_stale_entry_and_duplicate_number_forbid_binding(client):
    login(client)
    original = push(client, "ledger-changes")["item"]
    old = binding(original)
    eid = old["entry_id"]
    route = f"entries/{eid}"
    for bad in ({"entry_id": "another-invoice"}, {"entry_updated_at": ""}, {"kind": "delivery"}):
        review(client, original, **{**old, **bad}, reason="测试错误关联", status=409)
    post(client, route, {"amount": "129600.01"})
    mismatch = detail(client, original)
    assert not mismatch["proposal"]["entry"]["match"]
    review(client, mismatch, **binding(mismatch), status=409)
    post(client, route, {"amount": "129600.00"})
    review(client, original, **old, status=409)
    post(client, route, {"number": "FP-0129"})
    assert not detail(client, original)["proposal"]["entry"]
    review(client, original, **{**old, "entry_updated_at": get_row(client, "entries", eid)["updated_at"]}, status=409)
    post(client, route, {"number": "FP-0128"})
    current = detail(client, original)
    invoice = dict(project_id="p-beimu", kind="invoice", number="FP-0128", date="2025-12-29", amount="129600.00")
    post(client, "entries", invoice, 409)
    # Keep testing ambiguous historical invoices. New writes cannot create this
    # collision, so simulate an older store before reviewing the intake item.
    duplicate = post(client, "entries", dict(invoice, number="FP-OTHER"))["id"]
    with transaction(client.app.state.cfg.db) as db:
        db.execute("UPDATE entries SET number='FP-0128' WHERE id=?", (duplicate,))
    assert {duplicate, eid} <= set(state(client)["entry_conflicts"])
    ambiguous = detail(client, original)["proposal"]
    assert not ambiguous["entry"] and ambiguous["warnings"]
    review(client, current, **binding(current), status=409)
    archive(client, "entries", duplicate)
    fresh = detail(client, original)
    assert fresh["proposal"]["entry"]["match"] and fresh["status"] == "pending"
    assert review(client, fresh, **binding(fresh))["entry_id"] == eid


def test_entry_cannot_change_kind_or_drop_linked_receipt_but_keeps_editable_notes(client):
    login(client)
    item = push(client, "locked-ledger")["item"]
    bound = review(client, item, **binding(item))
    eid = bound["entry_id"]
    route = f"entries/{eid}"
    before = get_row(client, "entries", eid)
    post(client, route, {"kind": "payment"}, 409)
    post(client, route, {"version_ids": [v for v in before["version_ids"] if v != bound["version_id"]]}, 409)
    assert get_row(client, "entries", eid) == before
    post(client, route, {"note": "已核原件"})
    assert get_row(client, "entries", eid)["note"] == "已核原件"
    key = post(client, "backups", SECRET)["id"]
    assert post(client, f"backups/{key}/check", SECRET)["ok"]


def test_parent_freeze_blocks_already_open_review_until_restored(client):
    login(client)
    item = push(client, "parent-frozen")["item"]
    links = binding(item)
    before = state(client)["versions"]
    for table, key in (("customers", "c-beimu"), ("opportunities", "o-beimu"),
                       ("contracts", "k-beimu"), ("projects", "p-beimu"), ("entries", links["entry_id"])):
        archive(client, table, key)
        assert not detail(client, item)["proposal"]["entry"]
        review(client, item, **links, status=409)
        archive(client, table, key, False)
    assert state(client)["versions"] == before
    review(client, item, **links, status=409)
    refreshed = detail(client, item)
    assert review(client, refreshed, **binding(refreshed))["entry_id"] == links["entry_id"]


def test_review_rolls_back_version_binding_and_audit_together(client, monkeypatch):
    login(client)
    item = push(client, "fail-once")["item"]
    before = state(client)
    original = intake.confirm

    def fail_after_writes(*args, **kwargs):
        saved = original(*args, **kwargs)
        assert saved["version_id"] and saved["entry_id"]
        raise sqlite3.OperationalError("simulated write failure before commit")

    with monkeypatch.context() as patch:
        patch.setattr(intake, "confirm", fail_after_writes)
        review(client, item, **binding(item), status=503)
    assert detail(client, item) == item
    after = state(client)
    for key in ("versions", "documents", "entries", "audit"):
        assert before[key] == after[key]
    assert not review(client, item, **binding(item))["reused"]


def test_backup_verifier_rejects_inconsistent_receipt_links(client):
    login(client)
    item = push(client, "checked-links")["item"]
    item = review(client, item, "comment", caption="收到原件")["item"]
    saved = review(client, item, **binding(item))
    wrong_version = item["proposal"]["difference"]["linked"]["id"]
    with transaction(client.app.state.cfg.db) as db:
        backup.valid_rows(db)
        for sql, values in (
            ("UPDATE intake SET version_id=? WHERE id=?", (wrong_version, item["id"])),
            ("UPDATE entries SET version_ids='[]' WHERE id=?", (saved["entry_id"],)),
            ("UPDATE entries SET kind='payment' WHERE id=?", (saved["entry_id"],)),
            ("UPDATE intake_notes SET identity_hash=? WHERE intake_id=?", ("0" * 64, item["id"])),
        ):
            db.execute("SAVEPOINT broken_link")
            try:
                assert db.execute(sql, values).rowcount == 1
                with pytest.raises(HTTPException) as failure:
                    backup.valid_rows(db)
                assert failure.value.status_code == 422
            finally:
                db.execute("ROLLBACK TO broken_link")
                db.execute("RELEASE broken_link")
        backup.valid_rows(db)


def test_restore_in_another_sandbox_preserves_all_statuses_and_replay_identity(client, tmp_path):
    login(client)
    pending = push(client, "pending-example", name="样张.png", raw=photo())["item"]
    pending = review(client, pending, "comment", caption="北牧牧业 第二批到货")["item"]
    paused = push(client, "paused-example", name="样张.jpg", raw=photo("JPEG"))["item"]
    paused = review(client, paused, "dismiss")["item"]
    invoice = push(client, "approved-example")["item"]
    saved = review(client, invoice, **binding(invoice))
    archived = detail(client, invoice)
    anchor = client.get("/api/audit/verify").json()["head"]
    key = post(client, "backups", SECRET)["id"]
    report = post(client, f"backups/{key}/check", SECRET)
    assert report["ok"] and report["head"] == anchor
    raw = client.get(f"/api/backups/{key}/download").content
    assert raw.startswith(backup.MAGIC) and INVOICE not in raw and b"pending-example" not in raw

    with TestClient(create_app(tmp_path / "second"), headers={"X-Nexus": "1"}) as second:
        login(second)
        imported = second.post("/api/backups/import", data=SECRET, files={"file": ("intake.nxb", raw)})
        assert imported.status_code == 200, imported.text
        assert not second.get("/api/intake").json()["items"]
        restored = post(second, f"backups/{imported.json()['id']}/restore", RESTORE)
        assert restored["safety_complete"] and restored["safety_id"]
        assert second.get("/api/intake").status_code == 401
        login(second)
        assert second.get("/api/intake").json()["counts"] == {"archived": 1, "pending": 1, "dismissed": 1}
        for original, content in ((pending, photo()), (paused, photo("JPEG")), (archived, INVOICE)):
            assert detail(second, original) == original
            assert second.get(f"/api/intake/{original['id']}/preview").content == content
        replay = push(second, "approved-example")
        assert replay["duplicate"] and replay["item"] == archived
        push(second, "approved-example", raw=INVOICE + b"\n", status=409)
        assert push(second, "pending-example", name="样张.png", raw=photo())["item"] == pending
        assert get_row(second, "entries", saved["entry_id"])["version_ids"].count(saved["version_id"]) == 1
        review(second, archived, **binding(archived), status=409)
        review(second, pending, kind="delivery", project_id="p-beimu")
        assert review(second, paused, "reopen")["item"]["status"] == "pending"
        check = second.get("/api/audit/verify", params={"blobs": "1", "head": anchor}).json()
        assert check["ok"] and check["anchor_found"]
    assert detail(client, pending) == pending and detail(client, paused) == paused


def test_corrupt_pending_and_missing_bound_original_stop_preview_and_are_recoverable(client):
    login(client)
    pending = push(client, "photo-corrupt", name="现场.png", raw=photo(), caption="北牧牧业交付")["item"]
    invoice = push(client, "invoice-missing")["item"]
    saved = review(client, invoice, **binding(invoice))
    key = post(client, "backups", SECRET)["id"]
    cfg = client.app.state.cfg
    original = photo()
    object_path(cfg, pending["sha256"]).write_bytes(bytes([original[0] ^ 1]) + original[1:])
    object_path(cfg, invoice["sha256"]).unlink()
    check = client.get("/api/audit/verify?blobs=1").json()
    assert not check["ok"]
    assert set(check["corrupt_intake_ids"]) == {pending["id"], invoice["id"]}
    assert check["corrupt_version_ids"] == [saved["version_id"]]
    for item in (pending, invoice):
        assert client.get(f"/api/intake/{item['id']}/preview").status_code == 409
    review(client, pending, kind="delivery", project_id="p-beimu", status=409)
    post(client, "backups", SECRET, 409)
    restored = post(client, f"backups/{key}/restore", RESTORE)
    assert not restored["safety_complete"] and restored["safety_id"]
    login(client)
    assert client.get("/api/audit/verify?blobs=1").json()["ok"]
    assert client.get(f"/api/intake/{invoice['id']}/preview").content == INVOICE
    assert client.get(f"/api/intake/{pending['id']}/preview").content == original
    review(client, pending, kind="delivery", project_id="p-beimu")


def test_failed_restore_keeps_current_receipts_and_replay_state(client, monkeypatch):
    login(client)
    item = push(client, "restore-interrupted")["item"]
    key = post(client, "backups", SECRET)["id"]
    review(client, item, **binding(item))
    archived = detail(client, item)
    original = backup.replace_rows

    def fail_restore(*args):
        original(*args)
        raise sqlite3.OperationalError("simulated error after replacing tables")

    with monkeypatch.context() as patch:
        patch.setattr(backup, "replace_rows", fail_restore)
        post(client, f"backups/{key}/restore", RESTORE, 503)
    assert detail(client, item) == archived
    assert push(client, "restore-interrupted")["item"] == archived
    assert client.get("/api/audit/verify?blobs=1").json()["ok"]
    post(client, f"backups/{key}/restore", RESTORE)
    login(client)
    assert detail(client, item) == item
    assert push(client, "restore-interrupted")["item"] == item
    assert not review(client, item, **binding(item))["reused"]
