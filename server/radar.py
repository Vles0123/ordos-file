"""First-party opportunity inbox. Input is supplied data, never a URL to fetch."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import time
from collections import OrderedDict, defaultdict
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import FileResponse
from starlette.concurrency import run_in_threadpool

from .business import text
from .library import visible_customers
from .objects import available, publish, require_verified, safe_name, temporary, write_file
from .research import LIMIT, day, history, profiles, json_object
from .store import (DB, TZ, audit, canonical, columns, customer_for, digest, fail, get, insert,
                    missing, now, transaction, update, workspace)
from .survey_reader import FIELDS, normalized, read_document

router = APIRouter(prefix="/api/resources")
KINDS = {"tender":"标讯","policy":"政策","research":"科研成果","finance":"融资信息"}
TERMS = (
    ("换热器","热交换器","换热设备"),("结垢","除垢","防垢","水垢","垢层"),("超声波","超声技术"),
    ("甲醇","甲醇生产"),("节能","节电","降耗","降能耗","能效提升","能效改造"),
    ("固废","固体废物","工业废物"),("资源化","再生利用","循环利用"),("粉煤灰","炉渣综合利用"),
    ("良种扩繁","良种繁育","种子扩繁","良种繁殖"),("牧草","饲草","羊草","苜蓿","草种"),
    ("储能","电力储能"),("知识产权","专利申请","申请专利"),("污水","废水"),("余热","余热回收"),
    ("流动资金","周转资金","流贷"),("设备更新","设备改造"),("技术改造","技改"),
    ("智慧农业","数字农业"),("生物育种","种质资源"),("风电","风力发电"),("光伏","光电发电"),
    ("清洁生产","绿色生产"),("水处理","净水处理"),("融资","贷款","授信"),
)
ALIASES = {a:words[0] for words in TERMS for a in words}
STOP = {"项目","公司","集团","科技","学校","方案","投标","招标","采购","技术","政策","企业","服务","行业",
        "融资产品","产品","需求","问题","设备","研究","申报","其他","系统","管理","客户","生产","发展","合作",
        "经营","技术需求","支持","成果","使用","开展","介绍","供应","工业","工程","科研","能力","专业","单位"}
FIELDS_IN_ORDER = ("issue","needs","equipment","scope","tags","funding","energy","industry")
DEFAULTS = {"source":"","external_id":"","title":"","kind":"","description":"","keywords":[],
            "region":"","published_on":"","deadline":"","url":"","visibility":"managers"}
FEED_PREFIX = "本机接入 · "


def terms(value):
    words = re.split(r"[\s、/,，;；|#]+",value) if isinstance(value,str) else value
    return list(dict.fromkeys(k.strip() for k in words if 2<=len(k.strip())<=36 and k.strip() not in STOP))


def validate(raw):
    if not isinstance(raw,dict) or set(raw)-set(DEFAULTS):
        fail("资源字段不受支持，请按接口示例提供内容。")
    result = dict(DEFAULTS,**raw)
    for k,n in (("title",240),("kind",16),("source",100),("external_id",160),("description",18000),
                ("region",120),("url",1200),("visibility",16),("published_on",10),("deadline",10)):
        result[k] = text(result,k,k in ("title","kind","source","external_id"),n)
        if k!="description" and not result[k].isprintable():
            fail("资源字段不能含控制字符")
    if result["kind"] not in KINDS or result["visibility"] not in ("team","managers"):
        fail("请核对资源类型或可见范围。")
    if result["url"]:
        try:
            u=urlsplit(result["url"])
            if (u.scheme not in ("http","https") or not u.hostname or "@" in u.netloc or
                    "\\" in result["url"] or u.query or u.fragment or any(c.isspace() for c in result["url"])):
                raise ValueError
            _=u.port
        except ValueError:
            fail("仅保存无账号、参数和片段的 HTTP(S) 公共来源链接。也可留空。")
    if day(result["deadline"]) and result["published_on"]>result["deadline"]:
        fail("截止日期不能早于发布日期")
    day(result["published_on"])
    keys=result["keywords"]
    if not isinstance(keys,list) or len(keys)>24 or any(not isinstance(k,str)
            or not 2<=len(k.strip())<=36 or not k.isprintable() for k in keys):
        fail("最多 24 个关键词，每个 2 至 36 字")
    result["keywords"]=terms(keys)
    if not result["description"] and not result["keywords"]:
        fail("请填写正文或有效关键词。")
    return result


def put(db,user,item,attachment=None,when="",*,expected=0,feed=False):
    previous = db.execute("SELECT * FROM resources WHERE source=? AND external_id=?",
                          (item["source"],item["external_id"])).fetchone()
    stamp=when or now()
    values=dict(item)
    if attachment:
        values.update(attachment)
    if previous:
        before=columns(previous)
        if all(before[k]==v for k,v in values.items() if not (feed and k=="visibility")):
            return dict(id=before["id"],outcome="unchanged",revision=before["revision"])
        if expected!=before["revision"]:
            fail("同一来源编号已有其他内容。请先核对旧版本，再带上当前 revision 提交修改。",409)
        if attachment and before["sha256"] and before["sha256"]!=attachment["sha256"]:
            fail("已留存原件。新版资料请以新的来源编号入库。",409)
        if before["visibility"]=="team" and item["visibility"]!="team":
            fail("已共享的历史记录请归档保留。",409)
        key=before["id"]
        rev=before["revision"]+1
        update(db,"resources",key,dict(values,updated_at=stamp,user_id=user["id"],revision=rev))
        outcome="updated"
    else:
        if expected:
            fail("来源编号不存在，不能更新。",409)
        rev=1
        key=insert(db,"resources",dict(values,user_id=user["id"],created_at=stamp,updated_at=stamp))
        outcome="created"
    audit(db,user,"本机接入机会资料" if feed else "收录机会资料" if outcome=="created" else "更新机会资料","resources",key,
          f"{KINDS[item['kind']]} · {item['source']} · {item['title']} · 第 {rev} 版 · {digest(canonical(values).encode())}",stamp)
    return dict(id=key,outcome=outcome,revision=rev)


def bulk(db,user,data,*,feed=False):
    items=data.get("items")
    if not isinstance(data,dict) or set(data)!={"items"} or not isinstance(items,list) or not 1<=len(items)<=100:
        fail("请在 items 中提供 1 至 100 条记录。")
    prepared,seen=[],set()
    for raw in items:
        if not isinstance(raw,dict):
            fail("每条资源须为一个对象。")
        if feed and ("revision" in raw or raw.get("visibility","managers")!="managers"):
            fail("接入端仅可新增管理岗可见的资料。")
        current=dict(raw)
        expected=current.pop("revision",0)
        if type(expected)!=int or expected<0:
            fail("版本号必须是整数。")
        item=validate(current)
        if feed:
            item["source"]=FEED_PREFIX+item["source"]
            if len(item["source"])>100:
                fail("接入资料的来源名称过长。")
        pair=(item["source"],item["external_id"])
        if pair in seen:
            fail("同一批次存在重复来源编号。")
        seen.add(pair)
        prepared.append((item,expected))
    results=[put(db,user,item,expected=rev,feed=feed) for item,rev in prepared]
    return dict(items=results,created=sum(x["outcome"]=="created" for x in results),
                unchanged=sum(x["outcome"]=="unchanged" for x in results),
                updated=sum(x["outcome"]=="updated" for x in results))


def match_words(item):
    text_lower=normalized(item["title"]+" "+item["description"][:9000])
    keys=list(item["keywords"])+[key for key in ALIASES if active_hit(text_lower,key)]
    groups={}
    for k in keys:
        root=ALIASES.get(k,k)
        if root not in groups:
            groups[root] = tuple(normalized(a) for a in next((g for g in TERMS if g[0]==root),(k,)))
    return groups


def candidates(customers,profiles_):
    for c in customers:
        if c["archived"] or c["kind"]!="customer":
            continue
        p=profiles_.get(c["id"],{})
        values={**p.get("values",{}),"industry":c["industry"]}
        fields=[]
        for key in FIELDS_IN_ORDER:
            value=values.get(key,"")
            if value and normalized(value) not in {"无","暂无","未知","不详","不需要","无需求"}:
                fields.append((key,value,normalized(value),p.get("sources",{}).get(key,"")))
        if fields:
            yield c["id"],fields


def active_hit(body,word):
    offset=0
    while (pos:=body.find(word,offset))>=0:
        if not re.search(r"(?:暂无|没有|无需|不需要|不涉及|无|不做|暂不|已解决|不再|不含|不开展|未涉及)[\w]{0,4}$", body[max(0,pos-8):pos]):
            return True
        offset=pos+len(word)
    return False


def explain(item,fields,groups):
    found=[]
    for term,words in groups.items():
        for key,value,norm,version in fields:
            if key=="funding" and item["kind"]!="finance":
                continue
            word=next((w for w in words if active_hit(norm,w)),None)
            if not word:
                continue
            index=normalized(value).find(word)
            start=max(0,index-45)
            snippet=("…" if start else "")+value[start:start+135]+("…" if len(value)>start+135 else "")
            found.append(dict(term=term,word=word,field=key,label=FIELDS[key][0],quote=snippet,
                              version_id=version))
            break
    return found[:8]


def visibility(user,r):
    return user["role"] in ("boss","ops") or r["visibility"]=="team" and not r["archived"]


def availability(item):
    today=datetime.now(TZ).date().isoformat()
    if item["archived"]:
        return "archived"
    if item["deadline"] and item["deadline"]<today:
        return "expired"
    if item["published_on"] and item["published_on"]>today:
        return "upcoming"
    return "open"


def by_term(profiles_by_id):
    """Reuse common industry/technology terms inside one user's read transaction only."""
    known=OrderedDict()
    # The separator is never in a validated keyword. Avoid a profile loop for irrelevant terms.
    corpus="\0".join(norm for fields in profiles_by_id.values() for _,_,norm,_ in fields)

    def collect(item,groups):
        hits=defaultdict(list)
        for term,words in groups.items():
            key=item["kind"]=="finance",term
            if key not in known:
                matches={}
                if any(w in corpus for w in words):
                    for cid,fields in profiles_by_id.items():
                        result=explain(item,fields,{term:words})
                        if result:
                            matches[cid]=result[0]
                if len(known)>=256:
                    known.popitem(last=False)
                known[key]=matches
            else:
                known.move_to_end(key)
            for cid,reason in known[key].items():
                if len(hits[cid])<8:
                    hits[cid].append(reason)
        return hits
    return collect


def group_matches(db,user,customers,people,*,open_only=False):
    profiles_by_id=dict(candidates(customers,people))
    collect=by_term(profiles_by_id)
    active={c["id"] for c in customers if not c["archived"] and c["kind"]=="customer"}
    actions={(a["resource_id"],a["customer_id"]):columns(a) for a in db.execute("SELECT * FROM resource_actions")
             if a["customer_id"] in active}
    actions_by_item=defaultdict(set)
    for rid,cid in actions:
        actions_by_item[rid].add(cid)
    for row in db.execute("SELECT * FROM resources ORDER BY updated_at DESC,rowid DESC"):
        if not visibility(user,row):
            continue
        item=columns(row)
        current=availability(item)
        if open_only and current!="open":
            continue
        hits=collect(item,match_words(item))
        matches=[]
        for cid in sorted(hits.keys()|actions_by_item[item["id"]]):
            evidence=hits.get(cid,[])
            action=actions.get((item["id"],cid))
            if action and action["status"]=="dismissed" and action["revision"]!=item["revision"]:
                action=None
            if not (evidence or action):
                continue
            matches.append(dict(customer_id=cid,reasons=evidence,
                industry_only=bool(evidence) and all(r["field"]=="industry" for r in evidence),
                status=action["status"] if action else "pending",
                opportunity_id=action["opportunity_id"] if action else ""))
        matches.sort(key=lambda m:(m["status"]=="pending" and m["industry_only"], m["status"]!="pending",-len(m["reasons"])))
        item.update(matches=matches, availability=current)
        yield item


def highlights(db,user,customers,profiles_):
    counts=defaultdict(int)
    total=resources=0
    for item in group_matches(db,user,customers,profiles_,open_only=True):
        pending=[m for m in item["matches"] if m["status"]=="pending" and not m["industry_only"]]
        if pending:
            resources+=1
        for m in pending:
            counts[m["customer_id"]]+=1
            total+=1
    return dict(pending=total,resources=resources,customers=counts)


def visible_item(db,user,key):
    current=get(db,"resources",key)
    if not visibility(user,current):
        missing()
    return current


@router.get("")
def items(request: Request):
    with workspace(request) as (db,user):
        customers=visible_customers(db,user)
        people=profiles(customers,history(db,{c["id"] for c in customers}))
        result=[]
        for item in group_matches(db,user,customers,people):
            item["description"]=item["description"][:380]
            result.append(item)
        return {"items":result}


@router.get("/{key}")
def detail(request: Request,key: str):
    with workspace(request) as (db,user):
        return visible_item(db,user,key)


@router.post("/import")
def import_batch(request: Request,data: dict):
    with workspace(request,manager=True,write=True) as (db,user):
        return bulk(db,user,data)


def feed_key():
    secret=os.getenv("NEXUS_RESOURCE_FEED_SECRET","")
    if not re.fullmatch("[0-9a-f]{64}",secret):
        fail("本机资料接入未启用或签名不匹配。",403)
    return secret.encode("ascii")


def process_feed(cfg,body,stamp,signature):
    if not re.fullmatch(r"\d{10}",stamp,re.ASCII) or abs(time.time()-int(stamp))>300:
        fail("接入时间无效，请校准时钟。",403)
    message=b"nexus.resources.v1\n"+stamp.encode("ascii")+b"\n"+body
    expected=hmac.new(feed_key(),message,hashlib.sha256).hexdigest()
    if not re.fullmatch("[0-9a-f]{64}",signature) or not hmac.compare_digest(signature,expected):
        fail("本机资料接入未启用或签名不匹配。",403)

    def unique(pairs):
        obj=dict(pairs)
        if len(obj)!=len(pairs):
            raise ValueError
        return obj

    try:
        payload=json.loads(body.decode("utf-8"),object_pairs_hook=unique)
    except (ValueError,RecursionError):
        fail("请提供 UTF-8 编码的 JSON，键名不可重复。")
    if not isinstance(payload,dict):
        fail("请提供包含 items 数组的 JSON 对象。")
    # The write-only client has no user session. Audit as an integration under the ops role.
    with transaction(cfg.db) as db:
        if not db.execute("SELECT 1 FROM users WHERE id='ops' AND role='ops'").fetchone():
            fail("本机资料接入未启用。",403)
        out=bulk(db,{"id":"ops"},payload,feed=True)
        return {"created":out["created"],"unchanged":out["unchanged"]}


@router.post("/feed")
async def ingestion(request: Request):
    if (not request.client or request.client.host not in {"127.0.0.1","::1"} or
            any(k in request.headers for k in ("cookie","origin","sec-fetch-site","forwarded","x-forwarded-for","x-real-ip"))):
        fail("接入端仅允许本机脚本提交。",403)
    feed_key()
    return await run_in_threadpool(process_feed,request.app.state.cfg,await request.body(),
                                   request.headers.get("x-nexus-time",""),request.headers.get("x-nexus-signature",""))


@router.post("/read")
def resource_read(request: Request,file: UploadFile=File(...)):
    with workspace(request,manager=True):
        pass
    name=safe_name(file.filename)
    cfg=request.app.state.cfg
    with temporary(cfg) as tmp:
        sha,_=write_file(tmp,file.file,min(LIMIT,cfg.max_file_bytes))
        info=read_document(tmp,name)
        body=info["text"]
        keys=list(match_words(dict(title=name,description=body,keywords=[])))[:10]
        return dict(sha256=sha,title=Path(name).stem,description=body[:18000],keywords=keys,
                    truncated=len(body)>18000,engine=info["engine"])


@router.post("/attach")
def attach_resource(request: Request,file: UploadFile=File(...),review: str=Form(...)):
    info=json_object(review)
    expected=info.pop("sha256","")
    item=validate(info)
    cfg=request.app.state.cfg
    with workspace(request,manager=True):
        pass
    name=safe_name(file.filename)
    with temporary(cfg) as tmp:
        sha,size=write_file(tmp,file.file,min(LIMIT,cfg.max_file_bytes))
        if sha!=expected:
            fail("所选原件已变化，请重新核对。",409)
        with workspace(request,manager=True,write=True) as (db,user):
            result=put(db,user,item,dict(filename=name,sha256=sha,size=size))
            publish(cfg,tmp,sha)
            return result


@router.get("/{key}/original")
def original(request: Request,key: str):
    cfg=request.app.state.cfg
    with workspace(request,write=True) as (db,user):
        item=visible_item(db,user,key)
        if not item["sha256"]:
            missing()
        require_verified(cfg,item)
        audit(db,user,"下载机会资料","resources",key,item["filename"])
        return FileResponse(available(cfg,item["sha256"]),media_type="application/octet-stream",
                            filename=item["filename"],content_disposition_type="attachment")


@router.post("/{key}/status")
def setting(request: Request,key: str,data: dict):
    with workspace(request,manager=True,write=True) as (db,user):
        item=visible_item(db,user,key)
        if type(data.get("revision"))!=int or data["revision"]!=item["revision"]:
            fail("资料有更新，请刷新。",409)
        action=data.get("action")
        if action not in ("share","archive","restore"):
            fail("不支持该操作")
        patch={"visibility":"team"} if action=="share" else {"archived":int(action=="archive")}
        if any(item[k]!=v for k,v in patch.items()):
            update(db,"resources",key,dict(patch,updated_at=now(),revision=item["revision"]+1))
            # An access or archive change does not invalidate an earlier human decision.
            db.execute("UPDATE resource_actions SET revision=revision+1 WHERE resource_id=? AND revision=?",
                       (key,item["revision"]))
            audit(db,user,{"share":"向团队共享","archive":"归档机会资料","restore":"恢复机会资料"}[action],
                  "resources",key,item["title"])
        return dict(id=key)


@router.post("/{key}/decision")
def decide(request: Request,key: str,data: dict):
    with workspace(request,write=True) as (db,user):
        item=visible_item(db,user,key)
        cid=text(data,"customer_id",True)
        customer=customer_for(db,user,cid,active=True)
        if customer["kind"]!="customer":
            missing()
        prior=db.execute("SELECT * FROM resource_actions WHERE customer_id=? AND resource_id=?",(cid,key)).fetchone()
        action=data.get("action")
        if prior and prior["status"]=="lead":
            if action=="lead":
                return dict(id=prior["opportunity_id"],duplicate=True)
            fail("该匹配已建立线索，请在商机中维护。",409)
        if type(data.get("revision"))!=int or data["revision"]!=item["revision"]:
            fail("资料已有更新，请刷新再核对。",409)
        if action=="restore":
            if prior:
                db.execute("DELETE FROM resource_actions WHERE id=?",(prior["id"],))
                audit(db,user,"恢复匹配","customers",cid,item["title"])
            return dict(id=cid)
        if action not in ("lead","dismiss"):
            fail("请选择有效跟进动作")
        if availability(item)!="open":
            fail("该资料未开放、已归档或已截止。",409)
        visits=history(db,{cid},cid)
        fields=dict(candidates([customer],profiles([customer],visits))).get(cid,[])
        reasons=explain(item,fields,match_words(item))
        if not reasons:
            fail("客户档案已变化，当前没有可核对的匹配依据。",409)
        if data.get("customer_revision")!=customer["updated_at"]:
            fail("客户档案已更新，请刷新后核对。",409)
        status="lead" if action=="lead" else "dismissed"
        record=dict(resource_id=key,customer_id=cid,user_id=user["id"],updated_at=now(),
                    revision=item["revision"],status=status,opportunity_id="")
        if action=="lead":
            if item["visibility"]!="team":
                fail("资料仅管理岗可见，创建共享线索前请先核对并共享。",409)
            next_date=text(data,"next_date")
            if day(next_date) and item["deadline"] and next_date>item["deadline"]:
                fail("跟进日期不能晚于截止日期")
            evidence="、".join(r["term"] for r in reasons)
            summary=f"{KINDS[item['kind']]} · {item['source']} · {item['external_id']}\n匹配字段涉及{evidence}。请核实适用条件和客户意愿。"
            if item["deadline"]:
                summary+="\n截止 "+item["deadline"]
            oid=insert(db,"opportunities",dict(customer_id=cid,title=item["title"],stage="lead",notes=summary,next_date=next_date))
            from .controls import track_lead
            track_lead(db, user, oid, "lead", origin="radar")
            record["opportunity_id"]=oid
            sources=list(dict.fromkeys(r["version_id"] for r in reasons if r["version_id"]))
            versions=[v for v in sources if not db.execute("SELECT d.archived FROM versions v JOIN documents d ON d.id=v.document_id WHERE v.id=?",(v,)).fetchone()[0]]
            insert(db,"followups",dict(customer_id=cid,opportunity_id=oid,body=item["title"]+"\n"+summary,
                   user_id=user["id"],next_date=next_date,version_ids=versions))
            audit(db,user,"匹配转线索","opportunities",oid,f"{key} · {customer['name']} · {item['title']}")
        else:
            audit(db,user,"暂不跟进","customers",cid,item["title"])
        if prior:
            update(db,"resource_actions",prior["id"],record)
        else:
            insert(db,"resource_actions",record)
        return dict(id=record["opportunity_id"] or cid,duplicate=False)


def valid_snapshot(db):
    from fastapi import HTTPException
    if db.execute("""SELECT 1 FROM resource_actions a JOIN opportunities o ON o.id=a.opportunity_id
          WHERE a.customer_id<>o.customer_id""").fetchone():
        return False
    for r in db.execute("SELECT * FROM resources"):
        try:
            item=columns(r)
            validate({k:item[k] for k in DEFAULTS})
            if item["filename"]:
                safe_name(item["filename"])
        except HTTPException:
            return False
    return True
