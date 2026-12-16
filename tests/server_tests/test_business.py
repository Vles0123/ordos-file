from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest

from server.store import transaction

from .conftest import archive, get_row, login, post, state, upload


def test_funnel_revise_approve_sign_multi_contract_concurrent(client):
    login(client, "sales")
    cid = post(client, "customers", dict(name="北峰牧场", kind="customer", preference="先质检后交货",
               recent_deal="询价中", notes="新客户"))["id"]
    opp_data = dict(customer_id=cid, title="年度储草", stage="lead", amount="12100.50")
    oid = post(client, "opportunities", opp_data)["id"]
    post(client, "opportunities", {**opp_data, "stage": "won"}, 409)
    post(client, f"opportunities/{oid}", dict(stage="contact"))
    post(client, f"opportunities/{oid}", dict(stage="proposal"))
    v1 = upload(client, raw=b"customer's first contract", opportunity_id=oid)
    v2 = upload(client, raw=b"contract revision", document_id=v1["id"])
    other = upload(client, raw=b"other customer's files", customer_id="c-qinghe")
    f_payload = dict(customer_id=cid, opportunity_id=oid, body="讨论交货时间和付款比例",
                     next_date="2026-12-20", version_ids=[v1["version_id"], v2["version_id"]])
    fid = post(client, "followups", f_payload)["id"]
    assert get_row(client, "opportunities", oid)["next_date"] == "2026-12-20"
    post(client, "followups", {**f_payload, "version_ids": [other["version_id"]]}, 400)
    post(client, "followups", {**f_payload, "customer_id": "c-qinghe"}, 400)
    post(client, f"followups/{fid}", {"body": "约定分批交货", "next_date": "2026-12-19"})
    assert get_row(client, "opportunities", oid)["next_date"] == "2026-12-20"
    order = dict(opportunity_id=oid, title="首批试单", number="BF-2026-001", amount=860.36,
                 version_id=v1["version_id"], notes="签约后再交货")
    post(client, f"opportunities/{oid}", {"stage": "lost"})
    post(client, "contracts", order, 409)
    post(client, f"opportunities/{oid}", {"stage": "negotiation"})
    post(client, "contracts", {**order, "version_id": other["version_id"]}, 400)
    kid = post(client, "contracts", order)["id"]
    post(client, "contracts", {**order, "number": "bf-2026-001"}, 409)
    path = f"contracts/{kid}"
    sign = dict(version_id=v1["version_id"], signed_date="2026-12-15")
    post(client, path + "/sign", sign, 409)
    post(client, path + "/submit", {"updated_at": "stale"}, 409)
    post(client, path + "/submit")
    post(client, path, dict(amount=2), 409)
    post(client, path + "/submit", {}, 409)
    review = dict(approved=True, comment="同意", version_id=v1["version_id"])
    post(client, path + "/review", review, 403)
    login(client, "ops")
    post(client, path + "/review", review, 403)
    login(client)
    post(client, path + "/review", {**review, "version_id": v2["version_id"]}, 409)
    post(client, path + "/review", {**review, "approved": "yes"}, 400)
    post(client, path + "/review", {**review, "approved": False, "comment": "补充质量条款"})
    assert get_row(client, "contracts", kid)["status"] == "rejected"
    post(client, path + "/sign", sign, 409)
    login(client, "sales")
    post(client, path, dict(version_id=v2["version_id"], amount="890.19"))
    draft = get_row(client, "contracts", kid)
    assert draft["status"] == "draft" and not draft["reviewer_id"] and draft["amount"] == 890.19
    post(client, path + "/submit", {"updated_at": draft["updated_at"]})
    login(client)
    version = v2["version_id"]
    review["version_id"] = version
    post(client, path + "/review", {**review, "updated_at": draft["updated_at"]}, 409)
    post(client, path + "/review", review)
    approved = get_row(client, "contracts", kid)
    assert approved["status"] == "approved" and not approved["project_id"]
    assert get_row(client, "opportunities", oid)["stage"] == "negotiation"
    post(client, path + "/sign", sign, 409)
    login(client, "sales")
    sign.update(version_id=version, updated_at=approved["updated_at"])
    with ThreadPoolExecutor(max_workers=5) as executor:
        signed = list(executor.map(lambda _: post(client, path + "/sign", sign), range(8)))
    pid = signed[0]["id"]
    assert all(r["id"] == pid for r in signed)
    assert get_row(client, "contracts", kid)["project_id"] == pid
    assert len([p for p in state(client)["projects"] if p["contract_id"] == kid]) == 1
    assert get_row(client, "projects", pid)["title"] == order["title"]
    post(client, path, dict(amount=1), 409)
    post(client, f"opportunities/{oid}", {"stage": "lost"}, 409)
    assert get_row(client, "opportunities", oid)["stage"] == "won"
    v3 = upload(client, document_id=v1["id"], raw=b"later file")
    assert v3["version"] == 3 and get_row(client, "contracts", kid)["version_id"] == version
    assert get_row(client, "followups", fid)["version_ids"] == f_payload["version_ids"]
    kid2 = post(client, "contracts", {**order, "number": "BF-2026-002", "version_id": version})["id"]
    post(client, f"contracts/{kid2}/submit")
    login(client)
    post(client, f"contracts/{kid2}/review", review)
    pid2 = post(client, f"contracts/{kid2}/sign", dict(version_id=version, signed_date="2026-12-16"))["id"]
    assert pid2 != pid
    events = [a for a in state(client)["audit"] if a["entity_id"] == oid and a["action"] == "商机转为赢单"]
    assert len(events) == 1
    assert len([p for p in state(client)["projects"] if p["opportunity_id"] == oid]) == 2
    assert client.get("/api/audit/verify?blobs=1").json()["ok"]


@pytest.mark.parametrize("amount", [True, None, -1, 0, 1.234, "1,000", "NaN", "Infinity", "1e40"])
def test_invalid_ledger_values(client, amount):
    login(client, "ops")
    post(client, "entries", dict(project_id="p-beimu", kind="payment", date="2026-12-15", amount=amount), 400)


def test_fen_arithmetic_partial_invoices_refunds_and_archive(client):
    login(client, "sales")
    payload = dict(project_id="p-qinghe", kind="invoice", amount=352.25, date="2026-12-10")
    post(client, "entries", payload, 403)
    post(client, "projects/p-qinghe", {"title": "改名"}, 403)
    archive(client, "projects", "p-qinghe", status=403)
    login(client, "ops")
    post(client, "projects/p-qinghe", dict(notes="分两次回款", status="paused", due_date="2027-02-10"))
    assert get_row(client, "projects", "p-qinghe")["status"] == "paused"
    second = upload(client, name="回款说明.txt", project_id="p-qinghe")
    post(client, "entries", {**payload, "date": "2025-02-29"}, 400)
    for value in ("352.25", "1400.00"):
        post(client, "entries", {**payload, "amount": value})
    key = post(client, "entries", {**payload, "kind": "payment", "amount": "30.01",
               "version_ids": [second["version_id"]]})["id"]
    post(client, f"entries/{key}", {"note": "修订备注", "amount": "30.31"})
    record = get_row(client, "entries", key)
    assert record["amount"] == 30.31 and record["note"] == "修订备注"
    with transaction(client.app.state.cfg.db, write=False) as db:
        assert db.execute("SELECT amount FROM entries WHERE id=?", (key,)).fetchone()[0] == 3031
    eligible = sum(Decimal(str(e["amount"])) * (1 if e["kind"] == "payment" else -1)
                   for e in state(client)["entries"] if e["project_id"] == "p-qinghe" and e["kind"] != "invoice")
    refund = {**payload, "kind": "refund", "amount": str(eligible)}
    post(client, "entries", {**refund, "amount": str(eligible + Decimal(".01"))}, 409)
    rid = post(client, "entries", refund)["id"]
    post(client, f"entries/{key}", {"amount": 30.30}, 409)
    assert get_row(client, "entries", key)["amount"] == 30.31
    archive(client, "entries", key, status=409)
    archive(client, "entries", rid)
    archive(client, "entries", key)
    archive(client, "entries", rid, archived=False, status=409)
    archive(client, "entries", key, False)
    archive(client, "entries", rid, False)
    login(client)
    assert any(a["action"] == "更正票款" and a["entity_id"] == key and "30.31" in a["detail"]
               for a in state(client)["audit"])


def test_archived_parent_read_only_and_held_file_access(client):
    login(client, "ops")
    doc = upload(client, raw=b"archivable", project_id="p-beimu")
    entry = next(e for e in state(client)["entries"] if e["project_id"] == "p-beimu")
    archive(client, "opportunities", "o-beimu")
    post(client, "projects/p-beimu", {"title": "测试"}, 409)
    post(client, f"entries/{entry['id']}", {"note": "测试"}, 409)
    upload(client, project_id="p-beimu", status=409)
    archive(client, "documents", doc["id"], status=409)
    archive(client, "opportunities", "o-beimu", False)
    archive(client, "projects", "p-beimu")
    upload(client, document_id=doc["id"], status=409)
    assert client.get(f"/api/versions/{doc['version_id']}/download").content == b"archivable"
    archive(client, "projects", "p-beimu", False)
    archive(client, "documents", doc["id"])
    upload(client, document_id=doc["id"], status=409)
    archive(client, "documents", doc["id"], False)
    newer = upload(client, document_id=doc["id"], raw=b"valid")
    assert newer["version"] == 2


def test_tampered_contract_cannot_be_submitted_approved_signed_or_shared(client):
    from server.objects import object_path

    login(client)
    doc = upload(client, opportunity_id="o-qishan", raw=b"unsigned")
    draft = post(client, "contracts", dict(opportunity_id="o-qishan", number="TEST-601",
                 title="签约前复核", amount="2.00", version_id=doc["version_id"]))
    path = object_path(client.app.state.cfg, doc["sha256"])
    base = f"contracts/{draft['id']}/"
    path.write_bytes(b"modified")
    post(client, base + "submit", {}, 409)
    post(client, "shares", dict(version_id=doc["version_id"], user_id="ops"), 409)
    path.write_bytes(b"unsigned")
    post(client, base + "submit")
    review = dict(version_id=doc["version_id"], approved=True)
    path.write_bytes(b"modified")
    post(client, base + "review", review, 409)
    path.write_bytes(b"unsigned")
    post(client, base + "review", review)
    path.unlink()
    post(client, base + "sign", dict(version_id=doc["version_id"], signed_date="2026-12-15"), 409)
    assert get_row(client, "contracts", draft["id"])["status"] == "approved"


def test_archived_contract_pauses_all_project_writes(client):
    login(client, "ops")
    archive(client, "contracts", "k-beimu")
    post(client, "projects/p-beimu", dict(title="暂时不能修改"), 409)
    post(client, "entries", dict(project_id="p-beimu", kind="payment", date="2026-12-15", amount=100), 409)
    upload(client, project_id="p-beimu", status=409)
    status = client.get("/api/sync/status?project_id=p-beimu&sync_key=desktop")
    assert status.status_code == 409 and "合同已归档" in status.json()["detail"]
    archive(client, "projects", "p-beimu", status=409)
    archive(client, "contracts", "k-beimu", False)
    post(client, "projects/p-beimu", dict(notes="已恢复项目执行"))
