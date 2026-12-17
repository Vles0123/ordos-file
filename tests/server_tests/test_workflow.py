"""Behavioural checks against a disposable workspace; no live accounts or e-mail."""
from concurrent.futures import ThreadPoolExecutor

from server.store import now, transaction
from .conftest import archive, get_row, login, post, state, upload

SECRET = {"passphrase": "temporary-workflow-snapshot"}
TODAY = now()[:10]


def create_deal(client):
    login(client)
    cid = post(client, "customers", dict(name="测试企业", kind="customer", owner_id="sales"))["id"]
    oid = post(client, "opportunities", dict(customer_id=cid, title="技术咨询", stage="lead"))["id"]
    return cid, oid


def create_project(client):
    cid, oid = create_deal(client)
    vid = upload(client, name="咨询合同.txt", opportunity_id=oid)["version_id"]
    kid = post(client, "contracts", dict(opportunity_id=oid, title="研究报告", number="EX-01",
                                       amount="100000", version_id=vid))["id"]
    post(client, "contracts/" + kid + "/submit")
    post(client, "contracts/" + kid + "/review", dict(approved=True, version_id=vid))
    pid = post(client, "contracts/" + kid + "/sign", dict(signed_date=TODAY, version_id=vid))["id"]
    return cid, oid, pid


def test_concurrent_payments_and_conflict_resolution(client):
    login(client, "ops")
    payload = dict(kind="payment", date=TODAY, amount="20000", number="TXN-887", project_id="p-beimu")
    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(lambda _: client.post("/api/entries", json=payload), range(5)))
    assert sorted(r.status_code for r in results) == [200, 409, 409, 409, 409]
    entries = [e for e in state(client)["entries"] if e["number"] == "TXN-887"]
    assert len(entries) == 1 and entries[0]["amount"] == 20000
    post(client, "entries", dict(payload, number="　Ｔxn - 887 ", project_id="p-qinghe"), 409)
    key = entries[0]["id"]
    second = post(client, "entries", dict(payload, number="TXN-888"))["id"]
    post(client, "entries/"+second, dict(number="txn-887"), 409)
    archive(client, "entries", key)
    post(client, "entries/"+second, dict(number="txn-887"))
    archive(client, "entries", key, False, 409)
    assert get_row(client, "entries", key)["archived"]
    # Legacy collisions remain visible for manual review; raw entries are never deleted.
    with transaction(client.app.state.cfg.db) as db:
        db.execute("UPDATE entries SET archived=0 WHERE id=?", (key,))
    assert set(state(client)["entry_conflicts"]) == {key, second}
    post(client, "entries/"+second, dict(number="TXN-889"))
    assert state(client)["entry_conflicts"] == []


def test_submission_receipt_handles_missing_number_and_process_retry(client):
    login(client, "ops")
    data = dict(project_id="p-beimu", kind="payment", date=TODAY, amount=35.01, request_id="blank1")
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(lambda _: post(client, "entries", data), range(3)))
    assert len({r["id"] for r in results}) == 1
    assert sum(bool(r.get("duplicate")) for r in results) == 2
    post(client, "entries", dict(data, amount=36), 409)
    another = dict(data, request_id="blank2")
    post(client, "entries", another, 409)
    post(client, "entries", dict(another, confirm_separate="true"), 409)
    second = post(client, "entries", dict(another, confirm_separate=True))["id"]
    assert second != results[0]["id"]
    login(client)
    assert any(e["entity_id"] == second and e["action"] == "确认独立交易" for e in state(client)["audit"])
    assert "workflow_requests" not in state(client)


def test_task_deadline_access_transfer_and_completed_evidence(client):
    cid, oid = create_deal(client)
    base = dict(customer_id=cid, opportunity_id=oid, due_date=TODAY, owner_id="sales", title="确认样品")
    task = post(client, "tasks", base)["id"]
    original = get_row(client, "work_tasks", task)
    post(client, "tasks", dict(base, opportunity_id="o-beimu"), 400)
    post(client, "tasks/"+task, dict(updated_at=original["updated_at"], action="change",
         owner_id="sales", due_date="2029-02-01", reason="客户改期"))
    post(client, "tasks/"+task, dict(updated_at=original["updated_at"], action="done", note="旧页面"), 409)
    post(client, "customers/"+cid, dict(owner_id="ops"))
    row = get_row(client, "work_tasks", task)
    assert row["owner_id"] == "ops" and row["due_date"] == "2029-02-01"
    post(client, "tasks", base, 409)
    login(client, "sales")
    assert task not in str(state(client))
    post(client, "tasks/"+task, {"action": "done"}, 404)
    login(client, "ops")
    data = dict(updated_at=row["updated_at"], action="done", note="样品已收到", request_id="complete")
    post(client, "tasks/"+task, data)
    assert post(client, "tasks/"+task, data)["duplicate"]
    post(client, "tasks/"+task, dict(data, request_id="another"), 409)
    final = get_row(client, "work_tasks", task)
    assert final["closed_by"] == "ops" and final["status"] == "done"
    logs = [f for f in state(client)["followups"] if f["opportunity_id"] == oid]
    assert len(logs) == 1 and logs[0]["id"] == final["followup_id"]
    post(client, "followups/"+logs[0]["id"], {"body": "改写记录"}, 409)
    archive(client, "followups", logs[0]["id"], status=409)
    login(client)
    post(client, "customers/"+cid, dict(owner_id="sales"))
    assert get_row(client, "work_tasks", task)["owner_id"] == "ops"


def test_stage_history_and_explicit_date_correction(client):
    cid, oid = create_deal(client)
    assert not get_row(client, "lead_paths", oid)["qualified_at"]
    fid = post(client, "followups", dict(customer_id=cid, opportunity_id=oid, body="回访", next_date="2027-01-02"))["id"]
    start = get_row(client, "opportunities", oid)
    values = dict(next_date="2027-01-08", reschedule=True, opportunity_updated_at=start["updated_at"])
    post(client, "followups/"+fid, values)
    assert get_row(client, "opportunities", oid)["next_date"] == "2027-01-08"
    post(client, "followups/"+fid, dict(values, next_date="2027-02-15"), 409)
    assert get_row(client, "followups", fid)["next_date"] == "2027-01-08"
    change = dict(stage="contact", request_id="convert", updated_at=get_row(client, "opportunities", oid)["updated_at"])
    post(client, "opportunities/"+oid, change)
    assert post(client, "opportunities/"+oid, change)["duplicate"]
    post(client, "opportunities/"+oid, dict(change, request_id="different"), 409)
    qualified = get_row(client, "lead_paths", oid)
    assert qualified["qualified_at"] and qualified["qualified_by"] == "boss"
    post(client, "opportunities/"+oid, dict(stage="lost"))
    post(client, "opportunities/"+oid, dict(stage="lead"), 409)
    post(client, "opportunities/"+oid, dict(stage="negotiation"))
    assert get_row(client, "lead_paths", oid) == qualified
    assert len([a for a in state(client)["audit"] if a["entity_id"] == oid and a["action"] == "线索转为商机"]) == 1


def test_concurrent_plan_caps_and_handover(client):
    cid, oid, pid = create_project(client)
    assert get_row(client, "lead_paths", oid)["qualified_at"]
    payload = dict(project_id=pid, owner_id="sales", title="进度款", amount="60000.01", due_date=TODAY)
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: client.post("/api/payment-plans", json=payload), range(2)))
    assert sorted(r.status_code for r in responses) == [200, 409]
    post(client, "payment-plans", dict(payload, amount="40000.00"), 409)
    kid = post(client, "payment-plans", dict(payload, amount="39999.99", title="尾款"))["id"]
    plan = get_row(client, "payment_plans", kid)
    post(client, "customers/"+cid, dict(owner_id="boss"))
    row = get_row(client, "payment_plans", kid)
    assert row["owner_id"] == "boss"
    post(client, "payment-plans/"+kid, dict(action="cancel", reason="旧页面", updated_at=plan["updated_at"]), 409)
    post(client, "payment-plans/"+kid, dict(action="cancel", reason="条款修改", updated_at=row["updated_at"]))
    assert get_row(client, "payment_plans", kid)["cancelled"]
    login(client, "sales")
    assert kid not in str(state(client))
    post(client, "payment-plans", payload, 403)


def test_return_fix_accept_and_restore_evidence(client):
    cid, _, pid = create_project(client)
    route = "projects/" + pid
    post(client, route, {"status": "completed"}, 409)
    stamp = lambda: get_row(client, "projects", pid)["updated_at"]
    reject = dict(updated_at=stamp(), outcome="returned", note="缺少附件一", contact="甲方", date=TODAY,
                  owner_id="sales", due_date=TODAY, request_id="rejected")
    reply = post(client, route+"/acceptance", reject)
    assert post(client, route+"/acceptance", reject)["id"] == reply["id"]
    task = get_row(client, "acceptance_events", reply["id"])["task_id"]
    assert get_row(client, "work_tasks", task)["kind"] == "supplement"
    other = upload(client, project_id="p-beimu", raw=b"other")["version_id"]
    accept = dict(outcome="accepted", contact="甲方", note="收讫", date=TODAY, updated_at=stamp())
    post(client, route+"/acceptance", accept, 409)
    login(client, "sales")
    finish = dict(action="done", updated_at=get_row(client, "work_tasks", task)["updated_at"], note="已补")
    post(client, "tasks/"+task, finish, 400)
    attachment = upload(client, project_id=pid, raw=b"supplement")["version_id"]
    post(client, "tasks/"+task, dict(finish, version_ids=[attachment]))
    post(client, route+"/acceptance", accept, 403)
    login(client, "ops")
    post(client, route+"/acceptance", accept, 400)
    post(client, route+"/acceptance", dict(accept, version_id=other), 400)
    receipt = upload(client, project_id=pid, raw=b"receipt")["version_id"]
    batch = dict(title="成果", to_email="demo@example.test", project_id=pid, version_ids=[attachment])
    delivery = post(client, "deliveries", batch)["id"]
    data = dict(accept, version_id=receipt, request_id="accepted")
    post(client, route+"/acceptance", data, 409)
    post(client, "deliveries/"+delivery+"/send", dict(version_ids=[attachment]))
    assert get_row(client, "projects", pid)["status"] != "completed"
    result = post(client, route+"/acceptance", data)
    assert get_row(client, "projects", pid)["status"] == "completed"
    assert get_row(client, "acceptance_events", result["id"])["version_id"] == receipt
    post(client, "deliveries", batch, 409)
    post(client, "entries", dict(project_id=pid, kind="payment", amount="20", date=TODAY, number="P-40"))
    post(client, "payment-plans", dict(project_id=pid, owner_id="ops", amount=1000, title="验收款", due_date=TODAY))
    login(client)
    before = state(client)
    backup = post(client, "backups", SECRET)["id"]
    assert post(client, "backups/"+backup+"/check", SECRET)["ok"]
    post(client, route, {"status": "active"})
    assert get_row(client, "acceptance_events", result["id"])["version_id"] == receipt
    assert post(client, "backups/"+backup+"/restore", dict(SECRET, confirm="恢复"))["safety_complete"]
    login(client)
    after = state(client)
    for table in ("work_tasks", "payment_plans", "acceptance_events", "lead_paths", "entries"):
        assert before[table] == after[table]
    assert client.get("/api/audit/verify?blobs=1").json()["ok"]


def test_explicit_allocation_refund_restore_and_rollback(client):
    _, _, pid = create_project(client)
    plan = dict(project_id=pid, owner_id="ops", title="尾款", due_date=TODAY, amount=70000)
    last = post(client, "payment-plans", plan)["id"]
    first = post(client, "payment-plans", dict(plan, title="首款", amount=30000))["id"]
    row = dict(kind="payment", number="BANK-90", date=TODAY, amount="10000.50", project_id=pid, plan_id=last)
    post(client, "entries", dict(row, project_id="p-beimu"), 409)
    post(client, "entries", dict(row, kind="invoice"), 400)
    pay = post(client, "entries", row)["id"]
    assert get_row(client, "entries", pay)["plan_id"] == last
    post(client, "entries", dict(row, amount=60000, number="BANK-91"), 409)
    refund = dict(row, number="RF-90", kind="refund", amount=1000)
    post(client, "entries", dict(refund, plan_id=""), 409)
    post(client, "entries", dict(refund, plan_id=first), 409)
    post(client, "entries", dict(refund, date="2020-01-01"), 409)
    rid = post(client, "entries", refund)["id"]
    post(client, "entries/"+pay, {"plan_id": first}, 409)
    archive(client, "entries", pay, status=409)
    stamp = get_row(client, "payment_plans", last)["updated_at"]
    post(client, "payment-plans/"+last, dict(action="cancel", reason="误操作", updated_at=stamp), 409)
    post(client, "payment-plans/"+last, dict(plan, amount=100, reason="低于已付", updated_at=stamp), 409)
    key = post(client, "backups", SECRET)["id"]
    assert post(client, "backups/"+key+"/check", SECRET)["ok"]
    archive(client, "entries", rid)
    update = dict(plan_id=first, request_id="fix", updated_at=get_row(client, "entries", pay)["updated_at"])
    post(client, "entries/"+pay, update)
    assert post(client, "entries/"+pay, update)["duplicate"]
    assert get_row(client, "entries", pay)["plan_id"] == first
    archive(client, "entries", rid, False, 409)
    assert post(client, "backups/"+key+"/restore", dict(SECRET, confirm="恢复"))["safety_complete"]
    login(client)
    assert get_row(client, "entries", pay)["plan_id"] == last
    assert get_row(client, "entries", rid)["plan_id"] == last
    assert not get_row(client, "entries", rid)["archived"]


def test_old_client_unnumbered_retry(client):
    login(client)
    d = dict(kind="payment", date=TODAY, amount=38, note="银行未出流水", project_id="p-beimu")
    post(client, "entries", d)
    post(client, "entries", d, 409)
    post(client, "entries", dict(d, note="银行未出流水，第二笔"))


def test_appointment_converts_once_without_erasing_another_plan(client):
    cid, oid = create_deal(client)
    item = "opportunities/" + oid
    post(client, item, dict(next_date="2027-03-01"))
    expected = get_row(client, "opportunities", oid)["updated_at"]
    data = dict(customer_id=cid, opportunity_id=oid, owner_id="sales", due_date="2027-03-02",
                title="核对首件", adopt_appointment=True, opportunity_updated_at=expected, request_id="adopt")
    post(client, item, dict(next_date="2027-03-03"))
    post(client, "tasks", data, 409)
    assert not state(client)["work_tasks"]
    data["opportunity_updated_at"] = get_row(client, "opportunities", oid)["updated_at"]
    tid = post(client, "tasks", data)["id"]
    assert not get_row(client, "opportunities", oid)["next_date"]
    post(client, item, dict(next_date="2027-04-01"))
    assert post(client, "tasks", data)["id"] == tid
    post(client, "tasks/" + tid, dict(action="change", due_date="2027-03-05", owner_id="sales",
                                     reason="客户要求", updated_at=get_row(client, "work_tasks", tid)["updated_at"]))
    assert get_row(client, "opportunities", oid)["next_date"] == "2027-04-01"
    assert len(state(client)["work_tasks"]) == 1


def test_matching_unreferenced_receipts_from_two_windows_require_confirmation(client):
    login(client, "ops")
    data = dict(project_id="p-beimu", kind="payment", amount="150.01", date=TODAY)
    def submit(token):
        return client.post("/api/entries", json=dict(data, request_id=token, note=token))
    with ThreadPoolExecutor(max_workers=2) as pool:
        response = list(pool.map(submit, ["window1", "window2"]))
    assert sorted(r.status_code for r in response) == [200, 409]
    assert len([e for e in state(client)["entries"] if e["amount"] == 150.01]) == 1


def test_optional_workflow_example_is_new_demo_only(tmp_path, monkeypatch, sandbox):
    from fastapi.testclient import TestClient
    from server.main import create_app
    monkeypatch.setenv("NEXUS_DEMO_WORKFLOW", "1")
    with TestClient(create_app(sandbox), headers={"X-Nexus": "1"}) as c:
        login(c)
        assert not any(p["id"] == "p-energy" for p in state(c)["projects"])
    for _ in range(2):
        with TestClient(create_app(tmp_path / "new-demo"), headers={"X-Nexus": "1"}) as c:
            login(c)
            s = state(c)
            assert sum(p["amount"] for p in s["payment_plans"] if p["project_id"] == "p-energy") == 100000
            assert sum(e["amount"] for e in s["entries"] if e.get("plan_id") == "term-energy-first") == 20000
            task = next(t for t in s["work_tasks"] if t["project_id"] == "p-energy")
            assert task["owner_id"] == "sales" and task["id"] == s["acceptance_events"][0]["task_id"]
            assert c.get("/api/audit/verify?blobs=1").json()["ok"]
            backup = post(c, "backups", SECRET)["id"]
            assert post(c, "backups/" + backup + "/check", SECRET)["ok"]
