"""Review visits locally, retain the source version and expose only authorized records."""
from __future__ import annotations

import json
import secrets
import threading
import time
from collections import OrderedDict
from pathlib import Path

from fastapi import APIRouter, File, Form, Request, UploadFile

from .business import text
from .config import MIB
from .library import attach, file_target
from .objects import available, publish, require_verified, safe_name, temporary, write_file
from .store import (DB, Row, User, audit, authorized, canonical, columns, customer_for, digest,
                    fail, get, insert, missing, now, token_hash, update, workspace)
from .survey_reader import FIELDS, LIMITS, convert_date, normalized, read_survey

router = APIRouter(prefix="/api")
LIMIT = 16 * MIB
LINES = ("企业调研", "招投标", "项目申报", "成果转化", "知识产权", "技术咨询", "产品销售", "融资对接", "其他")
MATERIALS = ("过程资料", "合同与凭证", "交付成果")
REVIEW_TABLES = ("surveys","classifications","resources","resource_actions")
BASE_KEYS = ("name","industry","address","phone")


class Readings:
    """Bounded, short-lived previews. No upload is archived before explicit confirmation."""
    def __init__(self):
        self.rows = OrderedDict()
        self.lock = threading.Lock()

    def add(self, owner: str, result: Row) -> str:
        token = secrets.token_hex(20)
        with self.lock:
            self.rows[token] = (time.monotonic()+1800, owner, result)
            self.clean()
        return token

    def clean(self):
        while self.rows and (len(self.rows) > 32 or next(iter(self.rows.values()))[0] < time.monotonic()):
            self.rows.popitem(last=False)

    def read(self, owner: str, token: str) -> Row:
        with self.lock:
            self.clean()
            hit = self.rows.get(token)
            if not hit or hit[1] != owner:
                fail("预览已到期或登录身份变化，请重新选择文件。", 409)
            return hit[2]


def day(value: str) -> str:
    if value and (convert_date(value) != value or not "1900" <= value[:4] <= "2199"):
        fail("请填写有效的业务日期")
    return value


def json_object(value: str) -> Row:
    if len(value)>100000:
        fail("填写的信息过长，请精简。")
    try:
        out = json.loads(value)
    except (ValueError, RecursionError):
        fail("表单格式无效")
    if not isinstance(out,dict):
        fail("表单格式无效")
    return out


def labels(data: Row, project=False) -> Row:
    line = text(data,"line",False,20)
    material = text(data,"material",False,20)
    occurred = day(text(data,"occurred_on",False,10))
    if line and line not in LINES or material and material not in MATERIALS or project and (material or occurred):
        fail("请核对业务类型、资料类别和日期。")
    return dict(line=line,material=material,occurred_on=occurred)


def classify(db: DB, user: User, target: str, key: str, values: Row, *, when: str=""):
    if target not in ("versions","projects"):
        missing()
    row = authorized(db,user,target,key,active=True)
    doc = get(db,"documents",row["document_id"]) if target=="versions" else row
    column = "version_id" if target=="versions" else "project_id"
    old = db.execute(f"SELECT * FROM classifications WHERE {column}=?", (key,)).fetchone()
    if old and all(old[k]==v for k,v in values.items()):
        return
    if not old and not any(values.values()):
        return
    values = dict(values,user_id=user["id"],updated_at=when or now())
    if old:
        update(db,"classifications",old["id"],values)
    else:
        insert(db,"classifications",dict(values,customer_id=doc["customer_id"],**{column:key}))
    audit(db,user,"标注业务资料",target,key," · ".join(filter(None,(
        row.get("name") or row.get("title"),values["line"] or "自动分类",values["material"],values["occurred_on"]))),when)


@router.post("/classify/{target}/{key}")
def set_label(request: Request,target: str,key: str,data: dict):
    with workspace(request,write=True,manager=target=="projects") as (db,user):
        classify(db,user,target,key,labels(data,target=="projects"))
        return {"id":key}


def history(db: DB, cids: set[str], customer_id: str="") -> list[Row]:
    sql = "SELECT * FROM surveys"
    rows = db.execute(sql+" WHERE customer_id=? ORDER BY rowid", (customer_id,)) if customer_id else db.execute(sql+" ORDER BY rowid")
    output = []
    for r in rows:
        if r["customer_id"] in cids:
            item = dict(r)
            for k in ("approved","evidence"):
                item[k] = json.loads(item[k])
            output.append(item)
    return output


def profiles(customers: list[Row], visits: list[Row]) -> dict:
    people = {c["id"]:c for c in customers}
    result = {}
    for v in visits:
        cid = v["customer_id"]
        if cid not in people:
            continue
        item = result.setdefault(cid,dict(values={},sources={},count=0,last=""))
        item["count"] += 1
        item["last"] = max(item["last"],v["visited_on"])
        for k,value in v["approved"].items():
            item["values"][k] = value
            item["sources"][k] = v["version_id"]
    # CRM edits win over a survey. Do not attribute edited values to an old source.
    for cid,item in result.items():
        for k in BASE_KEYS:
            current = people[cid][k]
            if item["values"].get(k) != current:
                item["sources"].pop(k,None)
            item["values"][k] = current
    return result


def read_state(db: DB, customers: list[Row]) -> Row:
    cids = {c["id"] for c in customers}
    visits = history(db,cids)
    return dict(surveys=list(reversed(visits)),profiles=profiles(customers,visits),
        classifications=[columns(r) for r in db.execute("SELECT * FROM classifications") if r["customer_id"] in cids],
        lines=LINES,materials=MATERIALS)


def same_name(db: DB, user: User, value: str) -> list[Row]:
    from .library import visible_customers
    return [c for c in visible_customers(db,user) if not c["archived"] and c["kind"]=="customer"
            and normalized(c["name"])==normalized(value)] if value else []


@router.post("/surveys/read")
def read(request: Request,file: UploadFile|None=File(None),version_id: str=Form(""),use_model: bool=Form(True)):
    cfg = request.app.state.cfg
    if bool(file)==bool(version_id):
        fail("请选一份本地文件或库内版本")
    with workspace(request) as (db,user):
        version = authorized(db,user,"versions",version_id,active=True) if version_id else None
    if version:
        if version["size"]>LIMIT:
            fail("调研表最大 16 MB",413)
        require_verified(cfg,version)
        name,sha,size = version["name"],version["sha256"],version["size"]
        result = read_survey(available(cfg,sha),name,use_model and cfg.ai_enabled)
    else:
        name = safe_name(file.filename)
        with temporary(cfg) as tmp:
            sha,size = write_file(tmp,file.file,min(LIMIT,cfg.max_file_bytes))
            result = read_survey(tmp,name,use_model and cfg.ai_enabled)
    with workspace(request) as (db,fresh):
        if fresh["id"]!=user["id"]:
            missing()
        existing = ""
        if version:
            authorized(db,fresh,"versions",version_id,active=True)
            existing = get(db,"documents",version["document_id"])["customer_id"]
        hits = same_name(db,fresh,result["fields"].get("name",""))
        ticket = request.app.state.readings.add(token_hash(request),dict(result,sha=sha,size=size,use_model=use_model,
            name=name,version_id=version_id,customer_id=existing))
        return dict(ticket=ticket,sha256=sha,name=name,version_id=version_id,
            customer_id=existing or (hits[0]["id"] if len(hits)==1 else ""),
            candidates=[c["id"] for c in hits],fields=result["fields"],evidence=result["evidence"],
            method=result["method"],warnings=result["warnings"],body=result["info"]["text"])


def checked_fields(data: Row) -> dict:
    values = data.get("fields")
    if not isinstance(values,dict) or "name" in values or set(values)-set(LIMITS):
        fail("请核对调研字段")
    return {k:text(values,k,True,LIMITS[k]) for k in values}


def approved_evidence(reading: Row, values: Row) -> Row:
    return {k:reading["evidence"][k] if reading["fields"].get(k)==v and k in reading["evidence"]
            else {"via":"manual","quote":"","line":0} for k,v in values.items()}


def record_survey(db, user, cid, version, values, visited, reading, when=""):
    stamp = when or now()
    sid = insert(db,"surveys",dict(customer_id=cid,version_id=version["version_id"],sha256=version["sha256"],
                 user_id=user["id"],created_at=stamp,visited_on=visited,method=reading["method"],
                 approved=canonical(values),evidence=canonical(approved_evidence(reading,values))))
    changes = {k:v for k,v in values.items() if k in BASE_KEYS and k!="name"}
    update(db,"customers",cid,changes,stamp if when else "")
    if values.get("contact"):
        previous = db.execute("SELECT * FROM contacts WHERE customer_id=? AND name=? AND archived=0",
                               (cid,values["contact"])).fetchall()
        contact = dict(name=values["contact"],position=values.get("position",""),phone=values.get("phone",""))
        if not previous:
            insert(db,"contacts",dict(contact,customer_id=cid,notes="企业调研 · "+visited),stamp)
            audit(db,user,"新增调研联系人","customers",cid,values["contact"],stamp)
        elif len(previous)==1:
            fill = {k:v for k,v in contact.items() if v and not previous[0][k]}
            if fill:
                update(db,"contacts",previous[0]["id"],fill)
                audit(db,user,"补全联系人","contacts",previous[0]["id"],"、".join(FIELDS[k][0] for k in fill),stamp)
    audit(db,user,"确认企业调研","customers",cid,
          f"{visited} · 原件 {version['sha256']} · "+ "、".join(FIELDS[k][0] for k in values)
          + " · 核对结果 "+digest(canonical(values).encode("utf-8")),stamp)
    return sid


def confirm(db,user,cfg,reading,tmp,data):
    cid = text(data,"customer_id")
    pid = text(data,"project_id")
    values = checked_fields(data)
    company = text(data,"name",True,240)
    visited = day(text(data,"visited_on",True,10))
    if reading["customer_id"] and reading["customer_id"]!=cid:
        fail("库内文件须保留原客户归属",409)
    alleged = reading["fields"].get("name","")
    if (reading["evidence"].get("name",{}).get("via")=="model" or
            alleged and normalized(alleged)!=normalized(company)) and data.get("name_checked") is not True:
        fail("识别的企业名与目标客户不一致，请明确核对归属。",409)
    if not cid:
        hits = same_name(db,user,company)
        if len(hits)==1:
            previous = db.execute("SELECT * FROM surveys WHERE customer_id=? AND sha256=?",(hits[0]["id"],reading["sha"])).fetchone()
            if previous:
                return dict(id=hits[0]["id"],version_id=previous["version_id"],survey_id=previous["id"],duplicate=True)
        if hits:
            fail("已有同名客户，请选择原档案后逐项确认。",409)
        if pid or reading["version_id"]:
            fail("新档案不能直接关联已有项目")
        cid = insert(db,"customers",dict(name=company,kind="customer",owner_id=user["id"]))
        audit(db,user,"调研建档","customers",cid,company)
        customer = get(db,"customers",cid)
    else:
        customer = customer_for(db,user,cid,active=True)
        if customer["kind"]!="customer" or normalized(customer["name"])!=normalized(company):
            fail("目标客户已变化，请重新选择。",409)
        previous = db.execute("SELECT * FROM surveys WHERE customer_id=? AND sha256=?",(cid,reading["sha"])).fetchone()
        if previous:
            return dict(id=cid,version_id=previous["version_id"],survey_id=previous["id"],duplicate=True)
        if text(data,"updated_at")!=customer["updated_at"]:
            fail("档案已被其他人更新，请刷新并重新核对字段。",409)
        profile = profiles([customer],history(db,{cid},cid)).get(cid,{}).get("values",{})
        current = dict(profile,**{k:customer[k] for k in BASE_KEYS})
        replacements = data.get("replace",[])
        if not isinstance(replacements,list) or any(not isinstance(k,str) for k in replacements):
            fail("需逐项确认要覆盖的原字段")
        if any(current.get(k) and current[k]!=v and k not in replacements for k,v in values.items()):
            fail("存在未确认的档案变更，请逐项勾选。",409)
    values["name"] = customer["name"]
    opts = file_target(db,user,customer_id=cid,project_id=pid)
    vid = reading["version_id"]
    # Reuse an already filed identical original in the selected project.
    if not vid:
        row = db.execute("""SELECT v.id FROM versions v JOIN documents d ON d.id=v.document_id
                     WHERE d.customer_id=? AND d.archived=0 AND v.sha256=? AND coalesce(d.project_id,'')=?
                     ORDER BY v.version DESC LIMIT 1""",(cid,reading["sha"],pid)).fetchone()
        vid = row["id"] if row else ""
    if vid:
        version = authorized(db,user,"versions",vid,active=True)
        doc = get(db,"documents",version["document_id"])
        if doc["customer_id"]!=cid or doc["project_id"]!=pid or version["sha256"]!=reading["sha"]:
            fail("原件与所选项目不一致，请重新预览。",409)
        require_verified(cfg,version)
        out = dict(version_id=vid,sha256=version["sha256"])
    else:
        publish(cfg,tmp,reading["sha"])
        out = attach(db,cfg,user,opts,reading["name"],reading["sha"],reading["size"],reading["info"],
                     note="企业调研 · "+visited,queue_analysis=reading["use_model"])
    if not db.execute("SELECT 1 FROM classifications WHERE version_id=?", (out["version_id"],)).fetchone():
        classify(db,user,"versions",out["version_id"],dict(line="" if pid else "企业调研",material="过程资料",occurred_on=visited))
    sid = record_survey(db,user,cid,out,values,visited,reading)
    return dict(id=cid,version_id=out["version_id"],survey_id=sid,duplicate=False)


@router.post("/surveys/confirm")
def commit(request: Request, ticket: str=Form(...), review: str=Form(...), file: UploadFile|None=File(None)):
    cfg = request.app.state.cfg
    reading = request.app.state.readings.read(token_hash(request),ticket)
    data = json_object(review)
    if reading["version_id"]:
        if file:
            fail("库内版本不接受替换文件")
        with workspace(request, write=True) as (db,user):
            return confirm(db,user,cfg,reading,None,data)
    if not file or safe_name(file.filename)!=reading["name"]:
        fail("原件已变化，请重新预览",409)
    with temporary(cfg) as tmp:
        sha,_ = write_file(tmp,file.file,min(LIMIT,cfg.max_file_bytes))
        if sha!=reading["sha"]:
            fail("文件指纹与预览不一致，请重新选择",409)
        with workspace(request,write=True) as (db,user):
            return confirm(db,user,cfg,reading,tmp,data)


def valid_snapshot(db):
    if db.execute("""SELECT 1 FROM surveys s JOIN versions v ON v.id=s.version_id
        JOIN documents d ON d.id=v.document_id WHERE d.customer_id<>s.customer_id OR s.sha256<>v.sha256""").fetchone():
        return False
    if db.execute("""SELECT 1 FROM classifications c LEFT JOIN versions v ON v.id=c.version_id
        LEFT JOIN documents d ON v.document_id=d.id LEFT JOIN projects p ON p.id=c.project_id
        WHERE c.customer_id<>coalesce(d.customer_id,p.customer_id)""").fetchone():
        return False
    for r in db.execute("SELECT * FROM surveys"):
        fields,proof = json.loads(r["approved"]),json.loads(r["evidence"])
        if not isinstance(fields,dict) or not isinstance(proof,dict) or not fields.get("name") or set(fields)!=set(proof):
            return False
        if any(k not in LIMITS or not isinstance(v,str) or not v or len(v)>LIMITS[k] for k,v in fields.items()):
            return False
        if not r["visited_on"] or convert_date(r["visited_on"])!=r["visited_on"]:
            return False
        for k,p in proof.items():
            if not isinstance(p,dict) or p.get("via") not in {"model","manual","label"} or not isinstance(p.get("quote"),str) or type(p.get("line"))!=int:
                return False
    for r in db.execute("SELECT * FROM classifications"):
        if r["line"] not in ("",*LINES) or r["material"] not in ("",*MATERIALS) or convert_date(r["occurred_on"])!=r["occurred_on"]:
            return False
    return True
