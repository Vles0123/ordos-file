"""Customer commitments, collection schedules and evidence-based project acceptance."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Request

from .business import check_current, money, same_parent, text, versions
from .controls import Submission, allocation_error, conflicts, require_access, require_unfinished, validate_allocation
from .objects import require_verified
from .store import (
    DB, Row, User, audit, authorized, columns, customer_for, denied, fail, get, insert, may_access,
    now, raw, require_manager, update, workspace,
)

router = APIRouter(prefix="/api")


def current(old: Row, data: Row) -> None:
    if not data.get("updated_at"):
        fail("请刷新后核实当前记录", 409)
    check_current(old, data)


def proof(db: DB, request: Request, user: User, cid: str, pid: str, keys: list[str]) -> list[str]:
    result = versions(db, user, cid, keys)
    for vid in result:
        version = get(db, "versions", vid)
        if pid and get(db, "documents", version["document_id"])["project_id"] != pid:
            fail("凭证须来自当前项目，请先上传到项目文件")
        require_verified(request.app.state.cfg, version)
    return result


def new_task(db: DB, user: User, cid: str, oid: str, pid: str, kind: str,
             title: str, due: str, owner: str) -> str:
    require_access(db, cid, owner)
    key = insert(db, "work_tasks", dict(customer_id=cid, opportunity_id=oid, project_id=pid,
                 kind=kind, title=title, owner_id=owner, due_date=due, created_by=user["id"]))
    audit(db, user, "安排任务", "work_tasks", key, f"{title} · {owner} · {due} · {pid or oid or cid}")
    return key


@router.post("/tasks")
def add_task(request: Request, data: dict):
    with workspace(request, write=True) as (db, user):
        cid = text(data, "customer_id", True)
        customer_for(db, user, cid, active=True)
        oid, pid = text(data, "opportunity_id"), text(data, "project_id")
        if oid and pid:
            fail("请选择一个任务归属")
        if pid:
            require_manager(user)
            if authorized(db, user, "projects", pid, active=True)["customer_id"] != cid:
                fail("项目与客户不匹配")
        deal = authorized(db, user, "opportunities", oid, active=True) if oid else {}
        if oid and deal["customer_id"] != cid:
            fail("商机与客户不匹配")
        submission = Submission(db, user, "task:" + cid, data)
        if submission.previous:
            return {"id": submission.previous, "duplicate": True}
        if pid:
            require_unfinished(db, pid)
        adopt = data.get("adopt_appointment") is True
        if adopt and (not deal or not deal["next_date"] or deal["stage"] in ("lost", "won")
                      or deal["updated_at"] != data.get("opportunity_updated_at")):
            fail("原跟进计划已变化，请刷新后核实再指派", 409)
        key = new_task(db, user, cid, oid, pid, "milestone" if pid else "follow",
                       text(data, "title", True), text(data, "due_date", True), text(data, "owner_id", True))
        if adopt:
            update(db, "opportunities", oid, {"next_date": ""})
            audit(db, user, "跟进计划转任务", "opportunities", oid, f"{deal['next_date']} → {key}")
        return submission.finish(key)


@router.post("/tasks/{key}")
def task_action(request: Request, key: str, data: dict):
    with workspace(request, write=True) as (db, user):
        task = authorized(db, user, "work_tasks", key, active=True)
        action = text(data, "action", True)
        if user["role"] == "sales" and user["id"] != task["owner_id"]:
            denied()
        submission = Submission(db, user, "task-action:" + key, data)
        if submission.previous:
            return {"id": submission.previous, "duplicate": True}
        current(task, data)
        same_parent(data, task, "customer_id", "opportunity_id", "project_id")
        if task["status"] != "open":
            fail("该任务已经处理，不能重复操作", 409)
        cid, pid, oid = task["customer_id"], task["project_id"], task["opportunity_id"]
        if pid:
            require_unfinished(db, pid)
            if action != "done":
                require_manager(user)
        if action == "change":
            owner = text(data, "owner_id", True)
            require_access(db, cid, owner)
            due = text(data, "due_date", True)
            reason = text(data, "reason", True)
            if (due, owner) == (task["due_date"], task["owner_id"]):
                fail("请调整执行人或截止日期")
            update(db, "work_tasks", key, dict(owner_id=owner, due_date=due))
            audit(db, user, "调整任务", "work_tasks", key,
                  f"{task['title']} · {task['owner_id']} {task['due_date']} → {owner} {due} · {reason}")
        elif action in ("done", "cancel"):
            if task["kind"] == "supplement" and action == "cancel":
                fail("验收退回的补件不能取消，请完成补件后重新验收", 409)
            note = text(data, "note", True)
            vids = proof(db, request, user, cid, pid, data.get("version_ids", []))
            if task["kind"] == "supplement" and not vids:
                fail("补件任务请附上本项目的文件版本")
            done = action == "done"
            record = ""
            if done and not pid:
                record = insert(db, "followups", dict(customer_id=cid, opportunity_id=oid,
                                body=f"{task['title']}\n{note}", user_id=user["id"], version_ids=vids))
                audit(db, user, "任务转跟进记录", "followups", record, f"{key} · {task['title']}")
            update(db, "work_tasks", key, dict(status="done" if done else "cancelled", closed_by=user["id"],
                   closed_at=now(), note=note, version_ids=vids, followup_id=record))
            audit(db, user, "完成任务" if done else "取消任务", "work_tasks", key,
                  f"{task['title']} · {note} · {'、'.join(vids)}")
        else:
            fail("不支持的任务操作")
        return submission.finish(key)


@router.post("/payment-plans")
@router.post("/payment-plans/{key}")
def plan(request: Request, data: dict, key: str = ""):
    with workspace(request, write=True, manager=True) as (db, user):
        old = authorized(db, user, "payment_plans", key, active=True) if key else {}
        pid = old.get("project_id") or text(data, "project_id", True)
        project = authorized(db, user, "projects", pid, active=True)
        cid = project["customer_id"]
        submission = Submission(db, user, "plan:" + pid + ":" + key, data)
        if submission.previous:
            return {"id": submission.previous, "duplicate": True}
        if old:
            current(old, data)
            same_parent(data, old, "project_id", "customer_id")
            if old["cancelled"]:
                fail("已取消的回款计划不可修改", 409)
        reason = text(data, "reason", bool(old))
        if data.get("action") == "cancel":
            if not old:
                fail("请先选择回款计划")
            if db.execute("SELECT 1 FROM entry_allocations a JOIN entries e ON e.id=a.id "
                          "WHERE a.plan_id=? AND e.archived=0", (key,)).fetchone():
                fail("该分期已指定流水，请先在票款台账核对并调整流水归属", 409)
            update(db, "payment_plans", key, {"cancelled": 1, "reason": reason})
            audit(db, user, "取消回款计划", "payment_plans", key, f"{pid} · {old['title']} · {reason}")
            return submission.finish(key)
        if data.get("action", "save") != "save":
            fail("不支持的回款计划操作")
        owner = text(data, "owner_id", True)
        require_access(db, cid, owner)
        title, due, amount = text(data, "title", True), text(data, "due_date", True), money(data.get("amount"))
        total = db.execute("SELECT coalesce(sum(amount),0) FROM payment_plans "
                           "WHERE project_id=? AND id<>? AND cancelled=0", (pid, key)).fetchone()[0]
        contract = raw(db, "contracts", project["contract_id"])
        if total + int(amount * 100) > contract["amount"]:
            fail("各期计划合计不能超过合同金额，请核实本期金额或其他分期", 409)
        values = dict(title=title, due_date=due, amount=amount, owner_id=owner, reason=reason)
        detail = f"{pid} · {title} · {owner} · {due} · {amount:.2f} 元"
        if old:
            update(db, "payment_plans", key, values)
            validate_allocation(db, pid)
            before = f"{old['title']} · {old['owner_id']} · {old['due_date']} · {old['amount']:.2f} 元"
            audit(db, user, "调整回款计划", "payment_plans", key, f"{before} → {detail} · {reason}")
        else:
            key = insert(db, "payment_plans", dict(**values, project_id=pid, customer_id=cid, created_by=user["id"]))
            audit(db, user, "登记回款计划", "payment_plans", key, detail)
        return submission.finish(key)


@router.post("/projects/{pid}/acceptance")
def acceptance(request: Request, pid: str, data: dict):
    with workspace(request, write=True, manager=True) as (db, user):
        project = authorized(db, user, "projects", pid, active=True)
        submission = Submission(db, user, "acceptance:" + pid, data)
        if submission.previous:
            return {"id": submission.previous, "duplicate": True}
        current(project, data)
        outcome = text(data, "outcome", True)
        if outcome not in ("accepted", "returned"):
            fail("请选择验收通过或退回补件")
        require_unfinished(db, pid)
        cid = project["customer_id"]
        party, note = text(data, "contact", True), text(data, "note", True)
        when = text(data, "date", True)
        signed = get(db, "contracts", project["contract_id"])["signed_date"]
        if when < signed or when > now()[:10]:
            fail("验收日期应在签约日至今天之间")
        previous = db.execute("SELECT date FROM acceptance_events WHERE project_id=? AND outcome<>'reopened' "
                              "ORDER BY rowid DESC LIMIT 1", (pid,)).fetchone()
        if previous and when < previous[0]:
            fail("验收日期不能早于上次验收记录")
        if db.execute("SELECT 1 FROM work_tasks WHERE project_id=? AND status='open' AND kind='supplement'",
                      (pid,)).fetchone():
            fail("请先办理退回的补件任务，再重新验收", 409)
        vid = text(data, "version_id", outcome == "accepted")
        if vid:
            proof(db, request, user, cid, pid, [vid])
        task_id = ""
        if outcome == "returned":
            due = text(data, "due_date", True)
            if due < when:
                fail("补件期限不能早于退回日期")
            task_id = new_task(db, user, cid, "", pid, "supplement", "验收补件 · " + note[:200], due,
                               text(data, "owner_id", True))
        else:
            if db.execute("SELECT 1 FROM work_tasks WHERE project_id=? AND status='open'", (pid,)).fetchone():
                fail("还有未办结的项目任务，请先核对里程碑", 409)
            if db.execute("SELECT 1 FROM deliveries WHERE project_id=? AND archived=0 AND status<>'sent'",
                          (pid,)).fetchone():
                fail("还有未发出的交付批次，请先核对交付或归档已取消的批次", 409)
        eid = insert(db, "acceptance_events", dict(customer_id=cid, project_id=pid, outcome=outcome,
                     date=when, contact=party, note=note, task_id=task_id, version_id=vid,
                     user_id=user["id"], created_at=now()))
        update(db, "projects", pid, {"status": "completed" if outcome == "accepted" else "active"})
        audit(db, user, "验收并完成项目" if outcome == "accepted" else "验收退回补件", "projects", pid,
              f"{when} · {party} · {note} · 凭证 {vid or '无'} · 记录 {eid} · 任务 {task_id or '无'}")
        return submission.finish(eid)


def read_state(db: DB, data: Row, visible: set[str]) -> Row:
    out = {}
    for table in ("work_tasks", "payment_plans", "acceptance_events", "lead_paths"):
        out[table] = [columns(r) for r in db.execute(f"SELECT * FROM {table} ORDER BY rowid DESC")
                      if r["customer_id"] in visible]
    out["entry_conflicts"] = conflicts(data["entries"]) if data["user"]["role"] != "sales" else []
    links = dict(db.execute("SELECT id,plan_id FROM entry_allocations"))
    for entry in data["entries"]:
        if entry["id"] in links:
            entry["plan_id"] = links[entry["id"]]
    return out


def valid_snapshot(db: DB) -> bool:
    """Run only on the isolated candidate, before replacing any live data."""
    linked = db.execute("SELECT DISTINCT e.project_id,p.project_id,e.kind FROM entry_allocations a "
                        "JOIN entries e ON a.id=e.id JOIN payment_plans p ON a.plan_id=p.id").fetchall()
    if any(r[0] != r[1] or r[2] == "invoice" for r in linked):
        return False
    if any(allocation_error(db, pid) for pid in {r[0] for r in linked}):
        return False
    if db.execute("""
        SELECT 1 FROM work_tasks t
          LEFT JOIN projects p ON t.project_id=p.id
          LEFT JOIN opportunities o ON t.opportunity_id=o.id
          LEFT JOIN followups f ON t.followup_id=f.id
          LEFT JOIN acceptance_events a ON t.id=a.task_id
        WHERE p.customer_id<>t.customer_id OR o.customer_id<>t.customer_id
           OR f.customer_id<>t.customer_id
           OR ((t.status='done' AND t.kind='follow')<>(t.followup_id IS NOT NULL))
           OR (f.id IS NOT NULL AND (f.opportunity_id IS NOT t.opportunity_id OR f.user_id<>t.closed_by
               OR f.archived<>0 OR f.version_ids<>t.version_ids))
           OR ((t.kind='supplement')<>(a.id IS NOT NULL))
           OR (p.status='completed' AND t.status='open')
        UNION ALL
        SELECT 1 FROM payment_plans l JOIN projects p ON p.id=l.project_id WHERE p.customer_id<>l.customer_id
        UNION ALL
        SELECT 1 FROM payment_plans l JOIN projects p ON p.id=l.project_id JOIN contracts c ON p.contract_id=c.id
            WHERE l.cancelled=0 GROUP BY l.project_id HAVING sum(l.amount)>max(c.amount)
        UNION ALL
        SELECT 1 FROM acceptance_events a JOIN projects p ON p.id=a.project_id
          LEFT JOIN versions v ON a.version_id=v.id LEFT JOIN documents d ON v.document_id=d.id
          LEFT JOIN work_tasks t ON t.id=a.task_id
          WHERE p.customer_id<>a.customer_id OR (v.id IS NOT NULL AND d.project_id IS NOT a.project_id)
             OR (t.id IS NOT NULL AND t.project_id IS NOT a.project_id)
             OR (a.outcome<>'reopened' AND (trim(a.note)='' OR trim(a.contact)=''))
        UNION ALL
        SELECT 1 FROM lead_paths l JOIN opportunities o ON o.id=l.id
          WHERE l.customer_id<>o.customer_id OR (l.qualified_at<>'' AND o.stage='lead')
             OR (l.qualified_at='' AND o.stage NOT IN ('lead','lost'))
        LIMIT 1
    """).fetchone():
        return False
    for table in ("payment_plans", "work_tasks", "acceptance_events"):
        for item in db.execute(f"SELECT * FROM {table}"):
            row = columns(item)
            day = row.get("date") or row.get("due_date")
            if not day or date.fromisoformat(day).isoformat() != day:
                return False
            if table == "acceptance_events":
                continue
            if row.get("status", "open") == "open" and not row.get("cancelled"):
                if not may_access(get(db, "users", row["owner_id"]), get(db, "customers", row["customer_id"])):
                    return False
            if table == "work_tasks":
                keys = row["version_ids"]
                if not isinstance(keys, list) or len(keys) > 100:
                    return False
                if row["kind"] == "supplement" and row["status"] == "done" and not keys:
                    return False
                for vid in keys:
                    linked = db.execute("SELECT d.customer_id,d.project_id FROM documents d JOIN versions v "
                                        "ON d.id=v.document_id WHERE v.id=?", (vid,)).fetchone()
                    if not linked or linked[0] != row["customer_id"] or (row["project_id"] and linked[1] != row["project_id"]):
                        return False
    return True
