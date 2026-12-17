"""Customer, opportunity, signing and financial workflows.

Each change checks the current actor and every related customer's visibility
inside the same transaction. Mutations only accept explicitly editable fields.
"""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation

from fastapi import APIRouter, Request

from . import controls
from .objects import require_verified
from .store import (
    BUSINESS,
    DB,
    NAMES,
    Row,
    User,
    audit,
    authorized,
    customer_for,
    encode,
    fail,
    get,
    insert,
    now,
    raw,
    require_boss,
    require_manager,
    update,
    workspace,
)

router = APIRouter(prefix="/api")
LABELS = {
    "name": "名称", "title": "标题", "number": "编号", "amount": "金额", "date": "发生日期",
    "notes": "备注", "note": "备注", "body": "内容", "email": "邮箱", "to_email": "收件邮箱",
    "due_date": "截止日期", "next_date": "跟进日期", "signed_date": "签约日期",
    "owner_id": "负责人", "phone": "电话", "address": "地址", "preference": "偏好",
    "recent_deal": "近期成交", "industry": "行业", "position": "职务", "version_id": "文件版本",
    "version_ids": "关联版本", "stage": "阶段", "kind": "类别", "status": "状态",
    "reason": "原因", "comment": "审批意见", "message": "留言",
    "customer_id": "客户", "project_id": "项目", "opportunity_id": "商机", "user_id": "职员",
}
LIMITS = {
    "notes": 12000, "note": 4000, "body": 20000, "preference": 4000, "recent_deal": 4000,
    "message": 2000, "comment": 4000, "reason": 1000, "address": 1000, "number": 120,
    "phone": 100, "email": 254, "to_email": 254, "title": 300,
}
DATE_FIELDS = {"due_date", "next_date", "date", "signed_date"}


def text(data: Row, key: str, required: bool = False, maximum: int | None = None) -> str:
    value = data.get(key, "")
    label = LABELS.get(key, key)
    limit = maximum or LIMITS.get(key, 240)
    if (not isinstance(value, str) or "\x00" in value or len(value) > limit
            or re.search(r"[\ud800-\udfff]", value)):
        fail(f"{label}须为不超过 {limit} 字的文本")
    value = value.strip()
    if required and not value:
        fail(f"请填写{label}")
    if key in DATE_FIELDS and value:
        try:
            if value != date.fromisoformat(value).isoformat():
                raise ValueError
        except ValueError:
            fail(f"{label}应为有效日期，例如 2026-12-15")
    if key in ("email", "to_email") and value:
        validate_email(value)
    if key in ("title", "number", "name") and any(ord(c) < 32 for c in value):
        fail(f"{label}不能包含换行或控制字符")
    return value


def validate_email(value: str) -> None:
    # Single bare address. No header parameters, group aliases or extra recipients.
    local, _, domain = value.partition("@")
    if (len(value) > 254 or len(local) > 64 or ".." in local or local.startswith(".")
            or local.endswith(".") or not re.fullmatch(r"[\w.!#$%&'*+/=?^_{}|~-]+", local, re.ASCII)
            or "." not in domain or any(not re.fullmatch(
                r"[A-Za-z0-9](?:[a-zA-Z0-9-]{0,61}[A-Za-z0-9])?", part
            ) for part in domain.split("."))):
        fail("请填写单个有效邮箱地址")


def money(value: object, *, zero: bool = False) -> Decimal:
    try:
        if not isinstance(value, (int, str, float)) or len(str(value)) > 28:
            raise ValueError
        amount = Decimal(str(value))
        if (not amount.is_finite() or amount < 0 or amount > Decimal("9999999999999.99")
                or amount.as_tuple().exponent < -2):
            raise ValueError
    except (InvalidOperation, ValueError):
        fail("金额需为非负有效数字，最多两位小数，整数部分不超过 13 位")
    if not zero and amount == 0:
        fail("金额必须大于零")
    return amount


def fields(data: Row, allowed: str, required: str = "", *, creating: bool = False) -> Row:
    result = {}
    for key in allowed.split():
        mandatory = key in required.split()
        if key in data or (creating and mandatory):
            result[key] = text(data, key, mandatory)
    return result


def ids(value: object) -> list[str]:
    if (not isinstance(value, list) or len(value) > 100
            or any(not isinstance(v, str) or not v or len(v) > 120 for v in value)
            or len(set(value)) != len(value)):
        fail("关联记录须为不重复的编号列表，最多 100 项")
    return value


def versions(db: DB, user: User, customer_id: str, values: object, *, required: bool = False) -> list[str]:
    keys = ids(values)
    if required and not keys:
        fail("请选择文件版本")
    for key in keys:
        v = authorized(db, user, "versions", key, active=True)
        if get(db, "documents", v["document_id"])["customer_id"] != customer_id:
            fail("仅可选用该客户名下的文件")
    return keys


def same_parent(data: Row, old: Row, *keys: str) -> None:
    for key in keys:
        if key in data and data[key] != old[key]:
            fail(f"{LABELS.get(key, key)}关联不可更换，请归档后另建记录", 409)


def save(db: DB, user: User, table: str, old: Row, values: Row, label: str) -> Row:
    if not old:
        key = insert(db, table, values)
        audit(db, user, f"新增{NAMES[table]}", table, key, label)
        return {"id": key}
    key = old["id"]
    if not values:
        fail("没有可以更正的字段")
    row = raw(db, table, key)
    if all(row[k] == v for k, v in encode(values).items()):
        return {"id": key}
    update(db, table, key, values)
    changed = get(db, table, key)
    changes = []
    for field in values:
        if changed.get(field) != old.get(field):
            before, after = old.get(field), changed.get(field)
            before = "空" if before in ("", None, []) else before
            after = "空" if after in ("", None, []) else after
            changes.append(f"{LABELS.get(field, field)} {before} → {after}")
    if changes:
        audit(db, user, f"更正{NAMES[table]}", table, key, f"{label} · " + "；".join(changes))
    return {"id": key}


@router.post("/customers")
@router.post("/customers/{key}")
def customer(request: Request, data: dict, key: str = ""):
    with workspace(request, write=True) as (db, user):
        old = customer_for(db, user, key, active=True) if key else {}
        values = fields(data, "name kind industry phone address notes preference recent_deal", "name kind",
                        creating=not old)
        if "kind" in values and values["kind"] not in ("customer", "competitor"):
            fail("档案类型需为客户或竞争对手")
        if not old or "owner_id" in data:
            owner = text(data, "owner_id") or user["id"]
            if old and owner != old["owner_id"]:
                require_boss(user)
            if not old and owner != user["id"]:
                require_manager(user)
            values["owner_id"] = get(db, "users", owner)["id"]
            if owner in old.get("grant_ids", []):
                values["grant_ids"] = [x for x in old["grant_ids"] if x != owner]
        if old:
            check_current(old, data)
        result = save(db, user, "customers", old, values, values.get("name") or old["name"])
        if old and "owner_id" in values and old["owner_id"] != values["owner_id"]:
            controls.handover(db, user, key, [old["owner_id"]], values["owner_id"])
        return result


@router.post("/customers/{key}/grants")
def grant(request: Request, key: str, data: dict):
    with workspace(request, write=True, boss=True) as (db, user):
        c = customer_for(db, user, key, active=True)
        check_current(c, data)
        users = [get(db, "users", x) for x in ids(data.get("user_ids"))]
        if any(u["role"] != "sales" or u["id"] == c["owner_id"] for u in users):
            fail("只能额外授权给非负责人的销售人员")
        update(db, "customers", key, {"grant_ids": [u["id"] for u in users]})
        removed = set(c["grant_ids"]) - {u["id"] for u in users}
        controls.handover(db, user, key, list(removed), c["owner_id"])
        audit(db, user, "变更授权", "customers", key,
              f"{c['name']} · 原授权 {', '.join(c['grant_ids']) or '无'} → "
              f"{'、'.join(u['name'] for u in users) or '无额外授权'}")
        return {"id": key}


def child_of_customer(db: DB, user: User, table: str, key: str, data: Row) -> tuple[Row, str]:
    if key:
        old = authorized(db, user, table, key, active=True)
        same_parent(data, old, "customer_id")
        return old, old["customer_id"]
    customer_id = text(data, "customer_id", required=True)
    customer_for(db, user, customer_id, active=True)
    return {}, customer_id


@router.post("/contacts")
@router.post("/contacts/{key}")
def contact(request: Request, data: dict, key: str = ""):
    with workspace(request, write=True) as (db, user):
        old, cid = child_of_customer(db, user, "contacts", key, data)
        values = fields(data, "name phone position email notes", "name", creating=not old)
        if not old:
            values["customer_id"] = cid
        return save(db, user, "contacts", old, values, values.get("name") or old["name"])


@router.post("/opportunities")
@router.post("/opportunities/{key}")
def opportunity(request: Request, data: dict, key: str = ""):
    with workspace(request, write=True) as (db, user):
        old, cid = child_of_customer(db, user, "opportunities", key, data)
        submission = controls.Submission(db, user, "opportunity:" + cid + ":" + key, data)
        if submission.previous:
            return {"id": submission.previous, "duplicate": True}
        if old:
            check_current(old, data)
        values = fields(data, "title stage next_date notes", "title stage", creating=not old)
        if "amount" in data:
            values["amount"] = money(data["amount"], zero=True)
        stage = values.get("stage", old.get("stage"))
        if stage not in ("lead", "contact", "proposal", "negotiation", "won", "lost"):
            fail("商机阶段无效")
        if stage == "won" and old.get("stage") != "won":
            fail("商机在合同确认签约时自动转为赢单", 409)
        if old.get("stage") == "won" and stage != "won":
            fail("商机已签约，无法手动修改赢单阶段", 409)
        if not old:
            values["customer_id"] = cid
        result = save(db, user, "opportunities", old, values, values.get("title") or old["title"])
        controls.track_lead(db, user, result["id"], stage, origin="manual" if not old else "",
                            previous=old.get("stage", ""))
        return submission.finish(result["id"])


@router.post("/followups")
@router.post("/followups/{key}")
def followup(request: Request, data: dict, key: str = ""):
    with workspace(request, write=True) as (db, user):
        old, cid = child_of_customer(db, user, "followups", key, data)
        if old:
            check_current(old, data)
            if db.execute("SELECT 1 FROM work_tasks WHERE followup_id=?", (key,)).fetchone():
                fail("任务完成记录不可改写，请追加跟进说明", 409)
        values = fields(data, "body next_date", "body", creating=not old)
        if old:
            same_parent(data, old, "opportunity_id")
        else:
            oid = text(data, "opportunity_id")
            if oid and authorized(db, user, "opportunities", oid, active=True)["customer_id"] != cid:
                fail("所选商机与客户不一致")
            values.update(customer_id=cid, opportunity_id=oid, user_id=user["id"])
            if oid and values.get("next_date"):
                update(db, "opportunities", oid, dict(next_date=values["next_date"]))
                audit(db, user, "更新跟进日期", "opportunities", oid, values["next_date"])
        if old and data.get("reschedule") is True:
            oid = old["opportunity_id"]
            if not oid or "next_date" not in values:
                fail("仅商机跟进可同步改期")
            opp = authorized(db, user, "opportunities", oid, active=True)
            if (opp["updated_at"] != data.get("opportunity_updated_at") or opp["next_date"] != old["next_date"]
                    or opp["stage"] in ("won", "lost") or not old["next_date"]):
                fail("当前商机计划已变化，请刷新后核对", 409)
            if opp["next_date"] != values["next_date"]:
                update(db, "opportunities", oid, {"next_date": values["next_date"]})
                audit(db, user, "同步跟进改期", "opportunities", oid,
                      old["next_date"] + " → " + (values["next_date"] or "待排期"))
        if "version_ids" in data:
            values["version_ids"] = versions(db, user, cid, data["version_ids"])
        return save(db, user, "followups", old, values, (values.get("body") or old["body"])[:120])


def open_opportunity(db: DB, user: User, key: str) -> Row:
    opp = authorized(db, user, "opportunities", key, active=True)
    if opp["stage"] == "lost":
        fail("商机已失单，请先重新开启商机", 409)
    return opp


@router.post("/contracts")
@router.post("/contracts/{key}")
def contract(request: Request, data: dict, key: str = ""):
    with workspace(request, write=True) as (db, user):
        old = authorized(db, user, "contracts", key, active=True) if key else {}
        if old:
            if old["status"] not in ("draft", "rejected"):
                fail("仅草稿或已驳回合同可以更正", 409)
            same_parent(data, old, "customer_id", "opportunity_id")
        oid = old.get("opportunity_id") or text(data, "opportunity_id", True)
        opp = open_opportunity(db, user, oid)
        values = fields(data, "title number notes version_id", "title number version_id", creating=not old)
        if not old or "amount" in data:
            values["amount"] = money(data.get("amount"))
        version_id = values.get("version_id") or old["version_id"]
        versions(db, user, opp["customer_id"], [version_id], required=True)
        if not old:
            values.update(opportunity_id=oid, customer_id=opp["customer_id"], status="draft")
        elif old["status"] == "rejected":
            values.update(status="draft", reviewer_id="", reviewed_at="", review_comment="")
        return save(db, user, "contracts", old, values,
                    f"{values.get('number') or old['number']} · 版本 {version_id}")


def check_current(item: Row, data: Row | None) -> None:
    if data is not None and "updated_at" in data and data["updated_at"] != item["updated_at"]:
        fail("记录已被其他人修改，请刷新并重新核对", 409)


def valid_contract(db: DB, user: User, key: str, expected: str, data: Row | None = None) -> Row:
    item = authorized(db, user, "contracts", key, active=True)
    check_current(item, data)
    if item["status"] not in expected.split():
        fail("合同状态已变化，请刷新页面后重试", 409)
    if data is not None and item["version_id"] != text(data, "version_id", required=True):
        fail("合同版本已变化，请重新核对", 409)
    open_opportunity(db, user, item["opportunity_id"])
    versions(db, user, item["customer_id"], [item["version_id"]])
    return item


@router.post("/contracts/{key}/submit")
def submit(request: Request, key: str, data: dict | None = None):
    with workspace(request, write=True) as (db, user):
        item = valid_contract(db, user, key, "draft rejected")
        check_current(item, data)
        require_verified(request.app.state.cfg, get(db, "versions", item["version_id"]))
        update(db, "contracts", key, dict(status="pending", review_comment="", reviewer_id="", reviewed_at=""))
        audit(db, user, "提交审批", "contracts", key,
              f"{item['number']} · {item['amount']:.2f} 元 · 版本 {item['version_id']}")
        return {"id": key}


@router.post("/contracts/{key}/review")
def review(request: Request, key: str, data: dict):
    with workspace(request, write=True, boss=True) as (db, user):
        item = valid_contract(db, user, key, "pending", data)
        approved = data.get("approved")
        if not isinstance(approved, bool):
            fail("请明确是否批准")
        if approved:
            require_verified(request.app.state.cfg, get(db, "versions", item["version_id"]))
        comment = text(data, "comment")
        update(db, "contracts", key, dict(status="approved" if approved else "rejected",
               review_comment=comment, reviewer_id=user["id"], reviewed_at=now()))
        audit(db, user, "批准合同" if approved else "驳回合同", "contracts", key,
              f"{item['number']} · 版本 {item['version_id']} · {comment or '无补充意见'}")
        return {"id": key}


@router.post("/contracts/{key}/sign")
def sign(request: Request, key: str, data: dict):
    with workspace(request, write=True) as (db, user):
        existing = authorized(db, user, "contracts", key)
        if existing["status"] == "signed":
            if existing["version_id"] != data.get("version_id"):
                fail("该合同已按其他版本签约", 409)
            return {"id": existing["project_id"]}
        item = valid_contract(db, user, key, "approved", data)
        signed_date = text(data, "signed_date", True)
        require_verified(request.app.state.cfg, get(db, "versions", item["version_id"]))
        oid = item["opportunity_id"]
        pid = insert(db, "projects", dict(customer_id=item["customer_id"], opportunity_id=oid,
                     contract_id=key, title=item["title"], status="active"))
        update(db, "contracts", key, dict(status="signed", signed_date=signed_date, project_id=pid))
        audit(db, user, "确认签约", "contracts", key,
              f"{item['number']} · {signed_date} · 版本 {item['version_id']}")
        audit(db, user, "签约建项", "projects", pid, f"{item['title']} · 依据 {item['number']}")
        previous = get(db, "opportunities", oid)["stage"]
        if previous != "won":
            controls.track_lead(db, user, oid, "won", previous=previous)
            update(db, "opportunities", oid, dict(stage="won", next_date=""))
            audit(db, user, "商机转为赢单", "opportunities", oid, f"首份签约合同 {item['number']}")
        return {"id": pid}


@router.post("/projects/{key}")
def project(request: Request, key: str, data: dict):
    with workspace(request, write=True, manager=True) as (db, user):
        old = authorized(db, user, "projects", key, active=True)
        check_current(old, data)
        same_parent(data, old, "customer_id", "opportunity_id", "contract_id")
        values = fields(data, "title notes due_date status", "title status")
        if "status" in values and values["status"] not in ("active", "completed", "paused"):
            fail("项目状态无效")
        controls.guard_project(db, user, old, values)
        return save(db, user, "projects", old, values, old["title"])


def check_refunds(db: DB, project_id: str) -> None:
    total = db.execute(
        "SELECT coalesce(sum(CASE kind WHEN 'payment' THEN amount WHEN 'refund' THEN -amount ELSE 0 END),0) "
        "FROM entries WHERE project_id=? AND archived=0", (project_id,)
    ).fetchone()[0]
    if total < 0:
        fail("项目累计退款不可超过未归档回款，请核对该项目的回款与退款", 409)


@router.post("/entries")
@router.post("/entries/{key}")
def entry(request: Request, data: dict, key: str = ""):
    with workspace(request, write=True, manager=True) as (db, user):
        old = authorized(db, user, "entries", key, active=True) if key else {}
        if old:
            same_parent(data, old, "customer_id", "project_id")
        pid = old.get("project_id") or text(data, "project_id", True)
        cid = authorized(db, user, "projects", pid, active=True)["customer_id"]
        submission = controls.Submission(db, user, "entry:" + pid + ":" + key, data)
        if submission.previous:
            return {"id": submission.previous, "duplicate": True}
        if old:
            check_current(old, data)
        values = fields(data, "kind date number note", "kind date", creating=not old)
        labels = {"invoice": "开票", "payment": "回款", "refund": "退款"}
        if "kind" in values and values["kind"] not in labels:
            fail("票款类型无效")
        if not old:
            values.update(customer_id=cid, project_id=pid)
        if "version_ids" in data:
            values["version_ids"] = versions(db, user, cid, data["version_ids"])
        if "amount" in data or not old:
            values["amount"] = money(data.get("amount"))
        kind = values.get("kind") or old["kind"]
        amount = values.get("amount") or old["amount"]
        number = values.get("number", old.get("number", ""))
        if not old or (kind, number) != (old["kind"], old["number"]):
            controls.check_reference(db, kind, number, key)
        separate = False
        if not old and not number:
            matches = db.execute(
                "SELECT note FROM entries WHERE project_id=? AND archived=0 AND number='' AND date=? "
                "AND kind=? AND amount=?", (pid, values["date"], kind, int(amount * 100)))
            # Different submitters have different retry keys. Serialize the duplicate check too.
            if submission.token and matches.fetchone():
                if data.get("confirm_separate") is not True:
                    fail("已有同日同金额的无单号记录，请核实流水并确认是另一笔独立交易", 409)
                separate = True
            elif not submission.token and any(r[0] == values.get("note", "") for r in matches):
                fail("当天已有同项目、同金额、同备注的无单号记录，请核实流水或补充单号", 409)
        if old and ("version_ids" in values or "kind" in values):
            linked = {r[0] for r in db.execute("SELECT version_id FROM intake WHERE entry_id=?", (key,))}
            if linked and (kind != "invoice" or not linked.issubset(values.get("version_ids", old["version_ids"]))):
                fail("这条开票记录已补存发票原件，不能更改类别或移除对应原件", 409)
        if old and not values and "plan_id" in data:
            result = {"id": key}  # The link has its own timestamp update and audit entry.
        else:
            result = save(db, user, "entries", old, values, f"{labels[kind]} {amount:.2f} 元 · 项目 {pid}")
        check_refunds(db, pid)
        if separate:
            audit(db, user, "确认独立交易", "entries", result["id"], f"同日同金额无单号 · {labels[kind]} {amount:.2f} 元")
        controls.link_payment(db, user, result["id"], pid, kind,
                              text(data, "plan_id") if "plan_id" in data else None)
        return submission.finish(result["id"])


@router.post("/archive")
def archive(request: Request, data: dict):
    with workspace(request, write=True) as (db, user):
        table, key = text(data, "entity", True), text(data, "id", True)
        archived = data.get("archived")
        if table not in BUSINESS or not isinstance(archived, bool):
            fail("请选择可归档的记录和操作")
        if table in ("projects", "entries", "deliveries"):
            require_manager(user)
        item = authorized(db, user, table, key, parents_active=True)
        if item["archived"] == archived:
            return {"id": key}
        reason = text(data, "reason", True)
        if table == "deliveries" and item["status"] == "sending":
            fail("交付正在发送，暂不能归档", 409)
        if table == "deliveries" and not archived and item["status"] != "sent":
            controls.require_unfinished(db, item["project_id"])
        if table == "entries" and not archived:
            controls.check_reference(db, item["kind"], item["number"], key)
        if table == "followups" and archived and db.execute(
                "SELECT 1 FROM work_tasks WHERE followup_id=?", (key,)).fetchone():
            fail("该记录是任务完成依据，请保留原记录", 409)
        update(db, table, key, dict(archived=archived))
        if table == "entries":
            check_refunds(db, item["project_id"])
            controls.validate_allocation(db, item["project_id"])
        audit(db, user, ("归档" if archived else "恢复") + NAMES[table], table, key, reason)
        return {"id": key}
