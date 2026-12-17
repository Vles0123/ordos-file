"""Transaction-level guards shared by the legacy endpoints and workflow actions."""
from __future__ import annotations

import re
import unicodedata
from collections import defaultdict

from .store import DB, Row, User, audit, canonical, digest, fail, get, insert, may_access, now, update


class Submission:
    """Bind a client-generated retry token to one operation and its exact content.

    The caller authorizes the parent first. Both the receipt and the mutation are
    committed by the same BEGIN IMMEDIATE transaction, including on first use.
    """
    def __init__(self, db: DB, user: User, operation: str, data: Row):
        self.db = db
        self.previous = ""
        self.token = data.get("request_id", "")
        if not isinstance(self.token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{0,128}", self.token):
            fail("提交编号无效，请刷新后重试")
        if not self.token:
            return
        try:
            fingerprint = digest(canonical(data).encode())
        except (ValueError, UnicodeError):
            fail("提交内容无效")
        self.key = (user["id"], self.token, operation, fingerprint)
        old = db.execute("SELECT * FROM workflow_requests WHERE user_id=? AND token=?", self.key[:2]).fetchone()
        if old:
            if old["operation"] != operation or old["fingerprint"] != fingerprint:
                fail("这次提交已保存过，内容有变化。请刷新后检查原记录。", 409)
            self.previous = old["result_id"]

    def finish(self, result: str) -> Row:
        if self.token:
            self.db.execute("INSERT INTO workflow_requests VALUES (?,?,?,?,?)", (*self.key, result))
        return {"id": result}


def reference(value: str) -> str:
    return "".join(unicodedata.normalize("NFKC", value).casefold().split())


def check_reference(db: DB, kind: str, number: str, exclude: str = "") -> None:
    # Legacy databases may already contain duplicates. Reject new collisions
    # in the serialized writer, without rewriting or dropping older entries.
    normal = reference(number)
    if not normal:
        return
    for row in db.execute("SELECT number FROM entries WHERE kind=? AND archived=0 AND id<>? AND number<>''",
                          (kind, exclude)):
        if reference(row[0]) == normal:
            what = {"invoice": "发票号码", "payment": "回款流水号", "refund": "退款流水号"}[kind]
            fail(f"{what}已经登记。请在票款台账核对原记录，如需修改请使用更正。", 409)


def conflicts(entries: list[Row]) -> list[str]:
    seen = defaultdict(list)
    for e in entries:
        if not e["archived"] and reference(e["number"]):
            seen[(e["kind"], reference(e["number"]))].append(e["id"])
    return [key for group in seen.values() if len(group) > 1 for key in group]


def require_access(db: DB, cid: str, owner: str) -> None:
    if not may_access(get(db, "users", owner), get(db, "customers", cid)):
        fail("负责人无权访问该客户，请先授权或选择有权限的同事", 409)


def handover(db: DB, user: User, cid: str, previous: list[str], owner: str) -> None:
    """Move open responsibilities only. Never change who performed a past action."""
    moved = []
    for old in set(previous) - {owner}:
        for table, condition, label in (("work_tasks", "status='open'", "任务"),
                                        ("payment_plans", "cancelled=0", "回款计划")):
            rows = db.execute(f"SELECT id,title FROM {table} WHERE customer_id=? AND owner_id=? AND {condition}",
                              (cid, old)).fetchall()
            for row in rows:
                update(db, table, row["id"], {"owner_id": owner})
                audit(db, user, "移交" + label, table, row["id"], f"{old} → {owner} · {row['title']}")
                moved.append(row["id"])
    if moved:
        audit(db, user, "客户事项交接", "customers", cid, f"移交 {len(moved)} 项给 {owner} · " + "、".join(moved))


def track_lead(db: DB, user: User, oid: str, stage: str, *, origin: str = "", previous: str = "") -> None:
    """One opportunity ID from first lead to signing. No inferred past conversions."""
    path = db.execute("SELECT * FROM lead_paths WHERE id=?", (oid,)).fetchone()
    if not path and (previous == "lead" or stage == "lead"):
        item = get(db, "opportunities", oid)
        insert(db, "lead_paths", dict(id=oid, customer_id=item["customer_id"],
                                     origin=origin or "legacy", created_at=item["created_at"]))
        path = get(db, "lead_paths", oid)
    if path and path["qualified_at"] and stage == "lead":
        fail("该线索已经转为商机，不能重复转回线索", 409)
    if path and not path["qualified_at"] and stage not in ("lead", "lost"):
        update(db, "lead_paths", oid, dict(qualified_at=now(), qualified_by=user["id"]))
        audit(db, user, "线索转为商机", "opportunities", oid, "保留原编号、跟进记录及文件")


def require_unfinished(db: DB, pid: str) -> None:
    if get(db, "projects", pid)["status"] == "completed":
        fail("项目已完成，请先在编辑项目中重新开启，再安排交付或补件", 409)


def allocation_error(db: DB, pid: str) -> str:
    """Validate explicit allocations in integer fen, including each historical day.

    Unassigned money stays a separate pool. A refund must not silently consume a
    receipt allocated to another instalment. Old schedules with no links keep
    their existing project-level refund rule.
    """
    if not db.execute("SELECT 1 FROM entries e JOIN entry_allocations a ON e.id=a.id "
                      "WHERE e.project_id=? AND e.archived=0", (pid,)).fetchone():
        return ""
    running = defaultdict(int)
    for row in db.execute("""
        SELECT a.plan_id, p.amount AS target, p.cancelled, p.project_id, e.date,
               sum(CASE e.kind WHEN 'refund' THEN -e.amount ELSE e.amount END) AS delta
        FROM entries e LEFT JOIN entry_allocations a ON e.id=a.id LEFT JOIN payment_plans p ON p.id=a.plan_id
        WHERE e.project_id=? AND e.archived=0 AND e.kind<>'invoice'
        GROUP BY a.plan_id,e.date ORDER BY e.date""", (pid,)):
        key = row["plan_id"]
        running[key] += row["delta"]
        if key and (row["cancelled"] or row["project_id"] != pid):
            return "这笔流水指定的分期已取消或不属于当前项目，请先核对原计划"
        if running[key] < 0:
            return "退款与原回款的日期或分期不匹配。请核对原流水，使用相同分期或选择自动分配。"
        if key and running[key] > row["target"]:
            return "指定回款超过本期约定金额，跨期回款请选择自动分配"
    return ""


def validate_allocation(db: DB, pid: str) -> None:
    message = allocation_error(db, pid)
    if message:
        fail(message, 409)


def link_payment(db: DB, user: User, eid: str, pid: str, kind: str, target: str | None) -> None:
    previous = db.execute("SELECT plan_id FROM entry_allocations WHERE id=?", (eid,)).fetchone()
    old = previous[0] if previous else ""
    new = old if target is None else target
    if new:
        if kind == "invoice":
            fail("开票不能指定回款分期")
        plan = get(db, "payment_plans", new)
        if plan["project_id"] != pid or plan["cancelled"]:
            fail("请选择当前项目有效的回款分期", 409)
    if old != new:
        db.execute("DELETE FROM entry_allocations WHERE id=?", (eid,))
        if new:
            insert(db, "entry_allocations", {"id": eid, "plan_id": new})
        update(db, "entries", eid, {})
        audit(db, user, "变更流水分期", "entries", eid, (old or "自动分配") + " → " + (new or "自动分配"))
    validate_allocation(db, pid)


def guard_project(db: DB, user: User, old: Row, values: Row) -> None:
    stage = values.get("status", old["status"])
    if stage == old["status"]:
        return
    if stage == "completed":
        fail("请在项目概览中登记验收，附上项目验收凭证后再完成项目", 409)
    if old["status"] == "completed":
        stamp = now()
        insert(db, "acceptance_events", dict(customer_id=old["customer_id"], project_id=old["id"],
               outcome="reopened", date=stamp[:10], user_id=user["id"], contact="", note="重新开启项目",
               created_at=stamp))
        audit(db, user, "重新开启项目", "projects", old["id"], "保留历史验收，后续完成需重新验收")
