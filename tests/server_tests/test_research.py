"""Private in-memory HTTP clients over disposable demo stores. No live data or remote calls."""
from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
import secrets
import sqlite3
import time
import zipfile

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from connectors.resources import push
from server import radar, survey_reader
from server.main import create_app
from server.objects import object_path
from server.store import transaction

from .conftest import archive, get_row, login, post, state, upload

ROOT = Path(__file__).resolve().parents[2]
SAMPLES = ROOT / "web/public/research"
REVISIT = (SAMPLES/"revisit.txt").read_bytes()
FIRST = (SAMPLES/"first-visit.csv").read_bytes()
CID, PID = "c-chengchuan", "p-chengchuan"
SECRET = {"passphrase":"研究资料离线备份测试"}
ITEM = dict(source="自建成果库", external_id="internal-1", title="粉煤灰成分分析项目", kind="research",
            description="支持工业固废处置客户分析粉煤灰成分。", keywords=["固废","粉煤灰"])


def read(client, raw=REVISIT, name="走访.txt", *, vid="", status=200):
    request = {"files":{"version_id":(None,vid)}} if vid else {"files":{"file":(name,raw)}}
    res = client.post("/api/surveys/read",**request)
    assert res.status_code == status, res.text[:300]
    return res.json()


def confirm(client, review, raw=REVISIT, *, status=200, **changes):
    target = review["customer_id"]
    defaults = dict(name=review["fields"].get("name",""), visited_on=review["fields"].get("visited_on","2026-11-11"),
                    customer_id=target, fields={"issue":review["fields"]["issue"]} if "issue" in review["fields"] else {})
    if "updated_at" not in changes and target:
        defaults["updated_at"] = get_row(client,"customers",target)["updated_at"]
    defaults.update(changes)
    part = {"files":{"ticket":(None,review["ticket"])}}
    if raw is not None:
        part["files"]["file"]=(review["name"],raw)
    res = client.post("/api/surveys/confirm",data={"review":json.dumps(defaults)},**part)
    assert res.status_code == status, res.text[:300]
    return res.json()


def listing(client):
    response = client.get("/api/resources")
    assert response.status_code == 200
    return response.json()["items"]


def fetch(client, code):
    return next(row for row in listing(client) if row["external_id"]==code)


def import_one(client, item=ITEM, status=200):
    return post(client,"resources/import",{"items":[item]},status)


def decision(client, row, action="lead", cid="c-yuanbei", status=200, **extra):
    args = {"revision":row["revision"],"action":action,"customer_id":cid,
            "customer_revision":get_row(client,"customers",cid)["updated_at"]}
    return post(client,"resources/"+row["id"]+"/decision",dict(args,**extra),status)


def attach(client, body, *, sample=ITEM, wrong=False, status=200):
    files = {"file":("研究内容.txt",body)}
    read = client.post("/api/resources/read",files=files)
    assert read.status_code==200
    info = read.json()
    assert info["description"]==body.decode() and info["sha256"]==hashlib.sha256(body).hexdigest()
    data = dict(**sample,sha256="0"*64 if wrong else info["sha256"])
    out = client.post("/api/resources/attach",data={"review":json.dumps(data)},files=files)
    assert out.status_code==status, out.text[:300]
    return out.json()


def test_preview_cancel_revisit_idempotence_and_original(client):
    read(client,status=401)
    login(client)
    before = state(client)
    preview = read(client)
    assert preview["fields"]["energy"]=="5 亿度" and preview["fields"]["visited_on"]=="2026-11-26"
    assert preview["evidence"]["issue"]["line"]==10 and preview["method"]=="本地字段识别"
    assert preview["customer_id"]==CID and preview["candidates"]==[CID]
    assert state(client)["surveys"]==before["surveys"]
    assert state(client)["versions"]==before["versions"]
    values = {"energy":"5 亿度","issue":preview["fields"]["issue"]}
    confirm(client,preview,fields=values,status=409)
    confirm(client,preview,REVISIT+b"x",status=409)
    confirm(client,preview,updated_at="outdated",status=409)
    confirm(client,preview,project_id="p-beimu",status=400)
    confirm(client,preview,name="错误名称",status=409)
    confirm(client,preview,fields={"bad":"x"},status=400)
    assert state(client)["surveys"]==before["surveys"]
    out = confirm(client,preview,project_id=PID)
    again = confirm(client,preview,project_id=PID)
    assert not out["duplicate"] and again["duplicate"] and again["survey_id"]==out["survey_id"]
    s = state(client)
    assert s["profiles"][CID]["count"]==2 and s["profiles"][CID]["last"]=="2026-11-26"
    assert s["profiles"][CID]["values"]["energy"]=="4.6 亿度"
    assert s["profiles"][CID]["sources"]["issue"]==out["version_id"]
    assert len(s["versions"])==len(before["versions"])+1
    assert client.get("/api/versions/"+out["version_id"]+"/download").content==REVISIT
    assert next(x for x in s["classifications"] if x["version_id"]==out["version_id"])["occurred_on"]=="2026-11-26"
    assert s["surveys"][0]["evidence"]["issue"]["via"]=="label"
    resource = fetch(client,"KJ-014")
    match = next(m for m in resource["matches"] if m["customer_id"]==CID)
    assert not match["industry_only"] and match["reasons"][0]["version_id"]==out["version_id"]
    action = decision(client,resource,cid=CID)
    assert decision(client,resource,cid=CID)["duplicate"]
    assert next(f for f in state(client)["followups"] if f["opportunity_id"]==action["id"])["version_ids"]==[out["version_id"]]
    assert get_row(client,"opportunities",action["id"])["stage"]=="lead"


def test_manual_correction_replace_guard_backdating_and_name(client):
    login(client,"ops")
    v = read(client)
    values = {"energy":"5.1 亿度","needs":"需工程师再次核实","contact":"甲工程师","position":"技术员"}
    confirm(client,v,fields=values,replace=["energy"],status=409)
    confirmed = confirm(client,v,fields=values,replace=["energy","needs","contact","position"])
    s = state(client)
    assert s["profiles"][CID]["values"]["energy"]=="5.1 亿度"
    assert s["surveys"][0]["evidence"]["energy"]==dict(via="manual",quote="",line=0)
    assert any(c["name"]=="甲工程师" and c["customer_id"]==CID for c in s["contacts"])
    extra = "企业名称：澄川化工\n调研日期：2026-01-03\n技术难题：工艺不稳定".encode()
    preview = read(client,extra)
    confirm(client,preview,extra)
    s=state(client)
    assert s["profiles"][CID]["last"]=="2026-11-26" and s["profiles"][CID]["count"]==3
    assert s["profiles"][CID]["sources"]["energy"]==confirmed["version_id"]
    assert next(v for v in s["surveys"] if v["id"]==confirmed["survey_id"])["approved"]["energy"]=="5.1 亿度"


def test_first_visit_duplicate_and_csv(client):
    login(client,"sales")
    r = read(client,FIRST,"第一份.csv")
    assert not r["customer_id"] and r["fields"]["tags"]=="固废、粉煤灰、资源化"
    fields = {k:v for k,v in r["fields"].items() if k not in ("name","visited_on")}
    confirm(client,r,FIRST,project_id=PID,status=400)
    first = confirm(client,r,FIRST,fields=fields)
    other = confirm(client,r,FIRST,fields=fields)
    assert first["id"]==other["id"] and other["duplicate"]
    assert get_row(client,"customers",first["id"])["owner_id"]=="sales"
    assert any(m["customer_id"]==first["id"] for m in fetch(client,"ZC-025")["matches"])
    changed = FIRST+b"\n"
    confirm(client,read(client,changed,"第二份.csv"),changed,customer_id="",status=409)
    assert len([c for c in state(client)["customers"] if c["name"]=="星桥新材"])==1


def test_existing_source_cannot_move_and_is_reused(client):
    login(client)
    saved = upload(client,raw=REVISIT,name="复访.txt",project_id=PID)
    n = len(state(client)["versions"])
    preview = read(client,vid=saved["version_id"])
    confirm(client,preview,raw=None,status=409)
    confirm(client,preview,raw=None,customer_id="c-beimu",status=409)
    confirm(client,preview,project_id=PID,status=400)
    out=confirm(client,preview,None,project_id=PID)
    assert out["version_id"]==saved["version_id"] and len(state(client)["versions"])==n
    assert confirm(client,read(client),project_id=PID)["duplicate"]
    archive(client,"documents",saved["id"])
    read(client,vid=saved["version_id"],status=409)


def test_preview_bound_to_session_grant_revocation_and_archive(client):
    login(client)
    ver = upload(client,name="原件.txt",raw=REVISIT,project_id=PID)
    ticket = read(client)
    stamps = get_row(client,"customers",CID)["updated_at"]
    login(client,"sales")
    confirm(client,ticket,updated_at=stamps,status=409)
    read(client,vid=ver["version_id"],status=404)
    assert CID not in str(listing(client)) and CID not in str(state(client)["profiles"])
    post(client,"classify/versions/"+ver["version_id"],{"line":"技术咨询"},404)
    post(client,"classify/projects/"+PID,{"line":"技术咨询"},403)
    with TestClient(client.app,headers={"X-Nexus":"1"}) as admin:
        login(admin)
        post(admin,"customers/"+CID+"/grants",{"user_ids":["sales"]})
        preview = read(client,vid=ver["version_id"])
        stamp = get_row(client,"customers",CID)["updated_at"]
        post(admin,"customers/"+CID+"/grants",{"user_ids":[]})
        confirm(client,preview,None,project_id=PID,updated_at=stamp,status=404)
        assert CID not in str(state(client)["surveys"]) and CID not in str(listing(client))
        assert CID not in str(state(client)["classifications"])


def test_invalid_formats_and_classifications(client):
    login(client)
    read(client,b"abcd","不支持.pptx",status=400)
    read(client,"企业名称：甲公司\n企业名称：乙公司".encode(),status=422)
    read(client,"序号,企业名称,备注,技术难题,联系电话\n1,甲公司,注意,结垢,234\n2,乙公司,备注,降耗,456".encode(),"两家.csv",status=422)
    post(client,"classify/projects/"+PID,{"material":"过程资料"},400)
    post(client,"classify/projects/"+PID,{"line":"不存在"},400)
    post(client,"classify/projects/"+PID,{"line":"成果转化"})
    saved = upload(client,name="待核.txt",raw=b"review",project_id=PID,
                   material="合同与凭证",line="项目申报",occurred_on="2026-11-29")
    route = "classify/versions/"+saved["version_id"]
    post(client,route,{"occurred_on":"2026-02-29"},400)
    post(client,route,{"line":"其他","occurred_on":"2026-10-01","material":"交付成果"})
    c = state(client)["classifications"]
    assert next(x for x in c if x["project_id"]==PID)["line"]=="成果转化"
    assert next(x for x in c if x["version_id"]==saved["version_id"])["material"]=="交付成果"
    assert not [x for x in state(client)["entries"] if saved["version_id"] in x["version_ids"]]


def office(name, content):
    file=io.BytesIO()
    with zipfile.ZipFile(file, "w",zipfile.ZIP_DEFLATED) as z:
        z.writestr(name,content)
    return file.getvalue()


def test_word_table_excel_missing_cells_and_csv_quoted_cells(client):
    login(client)
    word = office("word/document.xml", """<document><body><tbl>
      <tr><tc><p><t>企业</t><t>名称</t></p></tc><tc><p><t>主要设备</t></p></tc><tc><p><t>技术难题</t></p></tc></tr>
      <tr><tc><p><t>金汉测试</t></p></tc><tc><p><t>换热器</t></p></tc>
      <tc><p><t>结垢</t></p><p><t>停机时间长</t></p></tc></tr></tbl>
      <p><t>实际需求：工艺改进</t></p></body></document>""")
    data = read(client,word,"转化访谈.docx")
    assert data["fields"]=={"name":"金汉测试","equipment":"换热器","issue":"结垢 停机时间长","needs":"工艺改进"}
    xlsx = office("xl/worksheets/sheet1.xml", """<worksheet><sheetData>
      <row><c r="A1" t="inlineStr"><is><t>企业名称</t></is></c>
           <c r="B1" t="inlineStr"><is><t>联系方式</t></is></c>
           <c r="C1" t="inlineStr"><is><t>年用电量（万度）</t></is></c>
           <c r="D1" t="inlineStr"><is><t>走访日期</t></is></c></row>
      <row><c r="A2" t="inlineStr"><is><t>青岸试验</t></is></c>
           <c r="C2"><v>50000</v></c><c r="D2"><v>46023</v></c></row></sheetData></worksheet>""")
    excel = read(client,xlsx,"走访.xlsx")
    assert excel["fields"]=={"name":"青岸试验","energy":"50000万度","visited_on":"2026-01-01"}
    csv = '编号,企业名称,联系方式,生产难题,业务范围\nA,开川新材,,"低温,高压\n设备",利用 | 加工'.encode("gb18030")
    assert read(client,csv,"带引号.csv")["fields"]=={"name":"开川新材","issue":"低温,高压 设备","scope":"利用 | 加工"}
    tsv = '客户名称\t生产难题\t采访人\n星河\t结垢\t王某'.encode("utf-16")
    assert read(client,tsv,"访谈.tsv")["fields"]=={"name":"星河","issue":"结垢"}


def test_label_and_date_extraction_no_remote_model(monkeypatch,tmp_path):
    source = tmp_path/"测试.md"
    source.write_text("**公司名称**：新木建材；联系人：赵工；访谈日期：2026/11/23\n实际需求：固废处置")
    monkeypatch.setattr(survey_reader.indexer,"_local_json",lambda *a:pytest.fail("No remote inference permitted"))
    found = survey_reader.read_survey(source,source.name,False)
    assert found["fields"]==dict(name="新木建材",contact="赵工",visited_on="2026-11-23",needs="固废处置")
    assert all(v["via"]=="label" for v in found["evidence"].values())
    assert not survey_reader.convert_date("2026-02-29")
    assert not survey_reader.convert_date("46023")
    assert survey_reader.convert_date("2026-11-26T00:00:00.000Z",True)=="2026-11-26"
    blank=SAMPLES/"visit-template.xlsx"
    d=survey_reader.read_survey(blank,blank.name,True)
    assert not d["fields"] and any("尚未填写" in w for w in d["warnings"])


def test_only_local_source_quotes_can_be_suggested(monkeypatch):
    calls=[]
    def model(url,body,timeout):
        assert url.startswith("http://127.0.0.1:11434/api/")
        calls.append(url)
        if url.endswith("/show"):
            return {"capabilities":["completion"]}
        assert body["stream"] is False and body["format"]=="json"
        return {"message":{"content":json.dumps({"name":"其他","issue":"换热器结垢","energy":"5 亿度",
               "scope":"不会出现","tags":["无效"],"position":"维修\n调研","visited_on":"2026.11.2"})}}
    monkeypatch.setenv("NEXUS_OLLAMA_URL","http://127.0.0.1:11434")
    monkeypatch.setenv("NEXUS_AI_MODEL","local-example")
    monkeypatch.setattr(survey_reader.indexer,"_local_json",model)
    fields={"name":"内部客户"}
    proof={}
    body="2026.11.2 去现场维修\n调研发现换热器结垢，需核实其他需求。"
    assert survey_reader.local_complete(body,fields,proof)==2
    assert fields=={"name":"内部客户","issue":"换热器结垢","visited_on":"2026-11-02"}
    assert proof["issue"]==dict(via="model",quote="换热器结垢",line=2)
    monkeypatch.setattr(survey_reader.indexer,"_local_json",lambda *a: {"remote_host":"test.invalid"})
    assert survey_reader.local_complete(body,{}, {})==0
    assert len(calls)==2


@pytest.mark.parametrize("patch", [
    {"kind":"unlisted"}, {"source":""},{"external_id":0}, {"title":"a\nb"}, {"deadline":"2026-02-29"},
    {"published_on":"2026-12-01","deadline":"2026-01-01"}, {"keywords":["投"]},
    {"description":"","keywords":["企业","项目"]}, {"url":"https://test.invalid/x?query=1"},
    {"url":"https://user@test.invalid/a"}, {"url":"javascript:void(0)"}, {"url":"file:///demo"},
    {"url":"https://test.invalid/a#token"}, {"url":"https://test.invalid\\a"},
    {"visibility":"public"},{"extra":False},
])
def test_invalid_announcement_inputs(patch):
    with pytest.raises(HTTPException) as exc:
        radar.validate(dict(ITEM,**patch))
    assert exc.value.status_code==400


def test_relevance_and_no_followup_from_negative_demand(client):
    login(client)
    r=fetch(client,"ZB-072")
    loose=[m for m in r["matches"] if m["industry_only"]]
    assert loose and all(all(reason["field"]=="industry" for reason in m["reasons"]) for m in loose)
    assert "c-qinghe" in {m["customer_id"] for m in r["matches"] if not m["industry_only"]}
    assert "c-qinghe" in state(client)["radar"]["customers"]
    strong=sum(m["status"]=="pending" and not m["industry_only"] for item in listing(client)
               if item["availability"]=="open" for m in item["matches"])
    assert state(client)["radar"]["pending"]==strong
    assert not radar.active_hit("暂时没有流动资金需求","流动资金")
    assert not radar.active_hit("暂无融资需求","融资")
    assert radar.active_hit("无需多余工序，考虑流动资金","流动资金")
    assert not radar.match_words(dict(title="不涉及固废",description="",keywords=[]))


def test_bulk_atomic_revision_and_duplicate_handling(client):
    login(client,"ops")
    item = dict(ITEM,url="https://test.invalid/docs/1")
    result=import_one(client,item)
    assert result["created"]==1 and result["items"][0]["revision"]==1
    assert import_one(client,item)["unchanged"]==1
    changed=dict(item,title="固废再生材料")
    import_one(client,changed,409)
    post(client,"resources/import",{"items":[dict(item,external_id="different"),changed]},409)
    assert "different" not in [x["external_id"] for x in listing(client)]
    assert import_one(client,dict(changed,revision=1))["updated"]==1
    import_one(client,dict(item,revision=1),409)
    import_one(client,dict(item,revision=True),400)
    post(client,"resources/import",{"items":[item,item]},400)
    post(client,"resources/import",{"items":[item]*101},400)
    post(client,"resources/import",{"items":[]},400)
    post(client,"resources/import",{"items":[dict(item,description="x"*1048576)]},413)
    assert fetch(client,item["external_id"])["revision"]==2


def test_visibility_dismissals_share_and_dates(client):
    login(client)
    import_one(client)
    r=fetch(client,ITEM["external_id"])
    decision(client,r,status=409)
    decision(client,r,action="dismiss")
    match=lambda: next(x for x in fetch(client,ITEM["external_id"])["matches"] if x["customer_id"]=="c-yuanbei")
    assert match()["status"]=="dismissed"
    path="resources/"+r["id"]
    post(client,path+"/status",{"action":"share","revision":1})
    assert match()["status"]=="dismissed"
    decision(client,r,action="restore",status=409)
    r=fetch(client,ITEM["external_id"])
    decision(client,r,action="restore")
    assert match()["status"]=="pending"
    decision(client,r,customer_revision="stale",status=409)
    decision(client,r,next_date="2026-02-29",status=400)
    post(client,path+"/status",{"action":"archive","revision":r["revision"]})
    assert fetch(client,ITEM["external_id"])["availability"]=="archived"
    decision(client,fetch(client,ITEM["external_id"]),status=409)
    for days, status in (({"deadline":"1999-12-22"},"expired"),({"published_on":"2199-12-22"},"upcoming")):
        import_one(client,dict(ITEM,external_id=status,visibility="team",**days))
        r=fetch(client,status)
        assert r["availability"]==status
        decision(client,r,status=409)
    login(client,"sales")
    import_one(client,status=403)
    assert client.get("/api/"+path).status_code==404
    assert client.post("/api/resources/read",files={"file":("技术.txt",b"text")}).status_code==403
    assert "c-yuanbei" not in str(listing(client))
    post(client,path+"/status",{"action":"restore","revision":3},403)


def test_encrypted_roundtrip_survey_docs_actions_and_immutable_records(client):
    login(client)
    survey = confirm(client,read(client),project_id=PID)
    payload = "适用于工业固废处置，需评估粉煤灰成分。".encode()
    attach(client,payload,wrong=True,status=409)
    saved = attach(client,payload,sample=dict(ITEM,visibility="team"))
    r=fetch(client,ITEM["external_id"])
    action=decision(client,r)
    assert r["id"]==saved["id"]
    assert client.get("/api/resources/"+r["id"]+"/original").content==payload
    key=post(client,"backups",SECRET)["id"]
    assert post(client,f"backups/{key}/check",SECRET)["ok"]
    assert payload not in client.get(f"/api/backups/{key}/download").content
    post(client,"resources/"+r["id"]+"/status",{"action":"archive","revision":r["revision"]})
    post(client,"classify/versions/"+survey["version_id"],dict(line="其他",occurred_on="2026-12-14"))
    assert post(client,f"backups/{key}/restore",dict(SECRET,confirm="恢复"))["safety_complete"]
    assert client.get("/api/resources").status_code==401
    login(client)
    assert client.get("/api/resources/"+r["id"]+"/original").content==payload
    fresh=fetch(client,ITEM["external_id"])
    assert fresh["availability"]=="open" and decision(client,fresh)["id"]==action["id"]
    s=state(client)
    assert s["profiles"][CID]["sources"]["issue"]==survey["version_id"]
    assert next(x for x in s["classifications"] if x["version_id"]==survey["version_id"])["occurred_on"]=="2026-11-26"
    with transaction(client.app.state.cfg.db) as db:
        with pytest.raises(sqlite3.IntegrityError,match="immutable"):
            db.execute("UPDATE surveys SET approved='{}' WHERE id=?",(survey["survey_id"],))
        with pytest.raises(sqlite3.IntegrityError,match="immutable"):
            db.execute("DELETE FROM surveys WHERE id=?",(survey["survey_id"],))
    assert client.get("/api/audit/verify?blobs=1").json()["ok"]


def test_attachment_access_and_bad_blob(client):
    login(client)
    payload = "粉煤灰试验资料".encode()
    row=attach(client,payload)
    path="/api/resources/"+row["id"]+"/original"
    assert client.get(path).content==payload
    login(client,"sales")
    assert client.get(path).status_code==404
    assert row["id"] not in str(listing(client))
    login(client)
    object_path(client.app.state.cfg,hashlib.sha256(payload).hexdigest()).write_bytes(b"local test damage")
    report=client.get("/api/audit/verify?blobs=1").json()
    assert not report["ok"] and report["corrupt_resource_ids"]==[row["id"]]
    assert client.get(path).status_code==409
    post(client,"backups",SECRET,409)


def test_feeds_disabled_signed_local_only_no_browser_or_read(client,monkeypatch):
    monkeypatch.delenv("NEXUS_RESOURCE_FEED_SECRET",raising=False)
    body,count=push.normalize((ROOT/"connectors/resources/example.json").read_bytes())
    assert count==2
    key=secrets.token_hex(32)
    def send(user,raw=body,now=None,status=403,**headers):
        result=user.post(push.PATH,content=raw,headers={**push.headers(raw,key,now),**headers})
        assert result.status_code==status, result.text[:240]
        return result.json()
    with TestClient(client.app,client=("127.0.0.1",45210)) as local:
        send(local)
        monkeypatch.setenv("NEXUS_RESOURCE_FEED_SECRET",key)
        send(client)
        send(local,now=int(time.time())-301)
        send(local,**{"X-Nexus-Signature":"0"*64})
        send(local,**{"X-Real-IP":"192.0.2.1"})
        send(local,**{"Origin":"http://testserver"})
        send(local,**{"Cookie":"example=1"})
        send(local,**{"X-Nexus":"0"})
        send(local,b'{"items":[],"items":[]}',status=400)
        send(local,b'{"items":[{"visibility":"team"}]}',status=400)
        send(local,b'{"items":[{"revision":1}]}',status=400)
        assert send(local,status=200)=={"created":2,"unchanged":0}
        assert send(local,status=200)=={"created":0,"unchanged":2}
        assert local.get("/api/resources",headers=push.headers(body,key)).status_code==401
        assert local.get("/api/state",headers=push.headers(body,key)).status_code==401
        login(client,"sales")
        assert not any(x["source"].startswith(radar.FEED_PREFIX) for x in listing(client))
        login(client,"ops")
        items=[x for x in listing(client) if x["source"].startswith(radar.FEED_PREFIX)]
        assert len(items)==2 and all(r["visibility"]=="managers" for r in items)
        r=items[0]
        post(client,"resources/"+r["id"]+"/status",{"action":"share","revision":r["revision"]})
        assert send(local,status=200)=={"created":0,"unchanged":2}
        data=json.loads(body)
        data["items"][0]["title"]="不能覆盖旧资料"
        send(local,json.dumps(data).encode(),status=409)
        assert not any(r["title"]=="不能覆盖旧资料" for r in listing(client))


@pytest.mark.parametrize("invalid",[
    b"[]",b"{}",b'{"items":[]}',b'{"items":[],"items":[]}',b"1"*1048577,
    json.dumps({"items":[dict(ITEM,visibility="team")]}).encode(),
    json.dumps({"items":[dict(ITEM,url="https://test.invalid/x?query=1")]}).encode(),
    json.dumps({"items":[dict(ITEM,revision=1)]}).encode(),
    json.dumps({"items":[ITEM,ITEM]}).encode(),
])
def test_local_push_file_validation(invalid):
    with pytest.raises(ValueError):
        push.normalize(invalid)


def test_concurrent_reviewers_see_a_conflict_instead_of_lost_update(client):
    login(client)
    one=read(client)
    stamp=get_row(client,"customers",CID)["updated_at"]
    modified=REVISIT.replace("频繁".encode(),"反复".encode())
    with TestClient(client.app,headers={"X-Nexus":"1"}) as reviewer:
        login(reviewer,"ops")
        two=read(reviewer,modified)
        success=confirm(client,one,updated_at=stamp)
        confirm(reviewer,two,modified,updated_at=stamp,replace=["issue"],status=409)
        fresh=state(reviewer)
        assert fresh["profiles"][CID]["sources"]["issue"]==success["version_id"]
        assert not any(x["sha256"]==two["sha256"] for x in fresh["surveys"])


def test_word_index_matches_direct_evidence_with_no_cross_role_cache(client):
    clients=[dict(id="one",kind="customer",industry="牧草经销",archived=0),
             dict(id="two",kind="customer",industry="煤化工",archived=0)]
    profiles={"one":{"values":{"funding":"流动资金周转","needs":"良种扩繁","tags":"饲草"}},
              "two":{"values":{"issue":"不涉及结垢，优先回收余热","needs":"循环水换热器优化","tags":"甲醇"}}}
    fields=dict(radar.candidates(clients,profiles))
    match=radar.by_term(fields)
    for kind in radar.KINDS:
        for keys in (["牧草","良种扩繁"],["流动资金"],["结垢","余热回收","换热器"],["技术改造","甲醇"],["换热器","牧草"]):
            item=radar.validate(dict(ITEM,kind=kind,keywords=keys,title="内部材料",description=""))
            groups=radar.match_words(item)
            evidence=match(item,groups)
            for cid,entries in fields.items():
                assert evidence.get(cid,[])==radar.explain(item,entries,groups)
    assert set(radar.by_term({"one":fields["one"]})(item,groups)).issubset({"one"})


def test_turning_model_off_skips_survey_and_followup_queue(client,monkeypatch):
    from dataclasses import replace
    login(client)
    # Enable the option after startup so there is no worker competing for a pending row.
    client.app.state.cfg=replace(client.app.state.cfg,ai_enabled=True)
    monkeypatch.setattr(survey_reader,"local_complete",lambda *a:pytest.fail("Analysis disabled"))
    raw="企业名称：河西试验\n调研日期：2026年3月6日".encode()
    v=client.post("/api/surveys/read",files={"file":("走访.txt",raw)},data={"use_model":"false"}).json()
    result=confirm(client,v,raw)
    with transaction(client.app.state.cfg.db,write=False) as db:
        assert db.execute("SELECT pending FROM annotations WHERE version_id=?",(result["version_id"],)).fetchone()[0]==0


def test_sales_access_is_rechecked_on_match_and_original_after_revoke(client):
    login(client)
    r=fetch(client,"ZC-025")
    cid="c-yuanbei"
    preview=next(s for s in state(client)["surveys"] if s["customer_id"]==cid)
    post(client,"customers/"+cid+"/grants",{"user_ids":["sales"]})
    with TestClient(client.app,headers={"X-Nexus":"1"}) as sales:
        login(sales,"sales")
        assert cid in str(listing(sales))
        before=get_row(sales,"customers",cid)
        post(client,"customers/"+cid+"/grants",{"user_ids":[]})
        post(sales,"resources/"+r["id"]+"/decision",dict(action="lead",revision=r["revision"],
                customer_id=cid,customer_revision=before["updated_at"]),404)
        assert sales.get("/api/versions/"+preview["version_id"]+"/download").status_code==404
        assert cid not in str(listing(sales)) and cid not in str(state(sales)["radar"])
