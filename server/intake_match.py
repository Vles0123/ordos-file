"""Evidence-based, access-scoped suggestions. Never writes business data."""
from __future__ import annotations

import re
import unicodedata
from decimal import Decimal, InvalidOperation

from .library import visible_customers
from .store import DB, Row, User, columns, get

KIND = {"invoice": "发票", "delivery": "交付照片", "other": "其他资料"}
SOURCES = {"upload": "本机收件", "demo_dm": "飞书私聊演示", "demo_group": "飞书群演示",
           "feishu_dm": "飞书私聊", "feishu_group": "飞书项目群"}
AMT = r"(\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?|\d{1,13}(?:\.\d{1,2})?)(?![\d,\.])"


def norm(value: str) -> str:
    return unicodedata.normalize("NFKC", value).upper().replace("—", "-").replace("–", "-").replace("−", "-")


def compact(value: str) -> str:
    return re.sub(r"\s+", "", norm(value))


def fen(value: str) -> int | None:
    try:
        number = Decimal(value.replace(",", ""))
        if not number.is_finite() or not 0 < number < 10**13:
            return None
        return int(number * 100)
    except (ValueError, InvalidOperation):
        return None


def extract_facts(body: str, caption: str, name: str) -> Row:
    """Read invoice values from the actual attachment only, never its filename/caption."""
    b = norm(body)
    report = compact(b)
    hint = compact(caption + "\n" + name)
    invoice = r"发票|开票单|专票|普票|INVOICE"
    delivery = r"交[付货]|现场[照片图]|到货|运抵|收货|签收|送[达货]|装[车卸]|卸车|磅单|回单|发车|出库|提货|送草|备货"
    detects = [kind for kind, pat in (("invoice", invoice), ("delivery", delivery)) if re.search(pat, report+hint)]
    if re.search(invoice, report):
        kind = "invoice"
    elif re.search(delivery, report):
        kind = "delivery"
    else:
        kind = detects[0] if len(detects) == 1 else "other"
    invoice_ids = list(dict.fromkeys(re.findall(
        r"(?:发票号码?|票号|发票编号|INVOICE(?:NO\.?|NUMBER))\s*[:#]?\s*([A-Z\d][A-Z\d\-]{3,39})(?![A-Z\d-])", b)))
    sums = {fen(x) for x in re.findall(
        r"(?:价税合计(?:\(大写\))?|小写金额|含税总额|合计金额|\(小写\)|合计\(含税\))\s*[:：]?\s*(?:\(小写\))?\s*[¥￥]?\s*"+AMT, b)}
    sums.discard(None)
    batches = list(dict.fromkeys(re.findall(r"第[一二三四五六七八九十百0-9]{1,5}批", compact(body + " " + caption))))
    return dict(kind=kind, invoice=invoice_ids[0] if len(invoice_ids) == 1 else "",
                cents=next(iter(sums)) if len(sums) == 1 else None, batch=batches[0] if len(batches) == 1 else "",
                multiple=len(sums) > 1 or len(invoice_ids) > 1, mixed=len(detects) > 1)


def catalog(db: DB, user: User) -> Row:
    customers = {c["id"]: c for c in visible_customers(db, user) if not c["archived"] and c["kind"] == "customer"}
    projects = {}
    for r in db.execute("""
      SELECT p.id,p.title,p.customer_id,p.status,k.number FROM projects p
      JOIN contracts k ON p.contract_id=k.id JOIN opportunities o ON o.id=p.opportunity_id
      WHERE p.archived=0 AND k.archived=0 AND k.status='signed' AND o.archived=0 ORDER BY p.updated_at DESC
    """):
        p = dict(r)
        if p["customer_id"] in customers:
            p["customer"] = customers[p["customer_id"]]["name"]
            projects[p["id"]] = p
    return {"customers": customers, "projects": projects}


def _codes_in(s: str, projects: dict) -> set[str]:
    result = set()
    for pid, p in projects.items():
        code = norm(p["number"]).strip()
        if len(code) >= 4 and re.search(r"(?<![A-Z0-9-])" + re.escape(code) + r"(?![A-Z0-9-])", norm(s)):
            result.add(pid)
    return result


def _customers_in(s: str, customers: dict) -> set[str]:
    value = compact(s)
    hits = {cid: compact(c["name"]) for cid, c in customers.items()
            if len(compact(c["name"])) >= 2 and compact(c["name"]) in value}
    # A short name embedded in a longer, exact company name is not a separate mention.
    return {k for k, name in hits.items() if name in
            re.sub("|".join(map(re.escape, (l for l in hits.values() if name in l and l != name))) or "(?!)", "", value)}


def _evidence(db: DB, item: Row, project_id: str) -> Row | None:
    """Use existing immutable links. Never infer delivery or payment from a match."""
    for vid in item["version_ids"]:
        r = db.execute("""
          SELECT v.id,v.version,v.name,d.latest_version_id,d.project_id,d.archived,a.text
          FROM versions v JOIN documents d ON d.id=v.document_id
          JOIN annotations a ON a.version_id=v.id WHERE v.id=?""", (vid,)).fetchone()
        if not r or r["archived"] or r["project_id"] != project_id or r["latest_version_id"] == vid:
            continue
        last = db.execute("""SELECT v.id,v.version,a.text FROM versions v
               JOIN annotations a ON a.version_id=v.id WHERE v.id=?""", (r["latest_version_id"],)).fetchone()
        if not last:
            continue
        def total(txt: str) -> Row | None:
            if not all(m in txt for m in ("交付清单", "净重", "吨", "金额", "元")):
                return None
            parts = re.findall(r"(?m)^合计[ \t]+(\d+(?:\.\d{1,3})?)[ \t]+"+AMT+r"[ \t]*$", norm(txt))
            if len(parts) == 1 and fen(parts[0][1]) is not None:
                return dict(tons=parts[0][0], cents=fen(parts[0][1]))
            return None
        before, after = total(r["text"]), total(last["text"])
        if not before or not after or after == before:
            continue
        return dict(name=r["name"], linked=dict(id=vid, version=r["version"], **before),
                    latest=dict(id=last["id"], version=last["version"], **after),
                    delta_cents=after["cents"]-before["cents"],
                    delta_tons=str(Decimal(after["tons"]) - Decimal(before["tons"])))
    return None


def suggest(db: DB, user: User, item: Row, index: Row | None = None) -> Row:
    idx = index or catalog(db, user)
    customers, projects = idx["customers"], idx["projects"]
    caption = item["message_text"] + "\n" + item["notes"]
    body, name = item["content"], item["name"]
    facts = extract_facts(body, caption, name)
    locked = item["locked_project_id"]
    reasons, warnings = [], []
    codes, companies = set(), set()
    for src, s in (("补充说明", caption), ("原件文字" if item["engine"] != "ocr" else "图片识别", body), ("文件名", name)):
        if not s:
            continue
        matches = _customers_in(s, customers)
        ids = _codes_in(s, projects)
        if matches:
            reasons.append(src + "提到" + "、".join(customers[c]["name"] for c in sorted(matches)[:3]))
        if ids:
            reasons.append(src + "含合同号 " + "、".join(projects[k]["number"] for k in sorted(ids)[:3]))
        companies |= matches
        codes |= ids
        # An explicit unmatched contract must not silently fall back to a company's only project.
        headings = {m for m in re.findall(r"(?:合同编号|合同号|合同编码)\s*[:#]?\s*([A-Z0-9][A-Z0-9_-]{3,48})", norm(s))}
        standard = set(re.findall(r"(?<![A-Z0-9-])(YC-\d{4}-\d{3,8})(?![A-Z0-9-])", norm(s)))
        if (headings | standard) - {norm(p["number"]) for p in projects.values()}:
            warnings.append("有合同号无法在可见项目中核对。")
    if locked:
        if locked in projects:
            reasons.insert(0, "已授权项目群绑定" + projects[locked]["title"])
        else:
            warnings.append("群绑定的项目暂不可用。")
        codes.add(locked)
    companies |= {projects[k]["customer_id"] for k in codes if k in projects}
    conflict = len(companies) > 1 or len(codes) > 1
    if conflict:
        warnings.append("客户、合同或群归属不一致，请先核对原件。")
    if re.search(r"不是|发错|别归|不要归|勿归|暂缓|待定|作废|撤回|冲红|未确认", caption):
        warnings.append("说明中含有否定或待确认的表述。")
    if facts["multiple"]:
        warnings.append("原件包含多个票号或金额，请逐份核对。")
    if facts["mixed"]:
        warnings.append("同时提到发票和交付，请核实资料类型。")
    cid = next(iter(companies)) if len(companies) == 1 else ""
    candidates = [k for k, p in projects.items() if p["customer_id"] == cid]
    pid = next(iter(codes)) if len(codes) == 1 and not conflict else ""
    if cid and not codes and len(candidates) == 1 and not warnings:
        pid = candidates[0]
        reasons.append("该客户当前只有一个可选项目")
    if pid not in projects:
        pid = ""
    if not pid and not conflict:
        if cid and len(candidates) > 1:
            warnings.append("同一客户有多个项目，请指定合同号。")
        elif cid and not candidates:
            warnings.append("该客户还没有可选的签约项目。")
        else:
            warnings.append("请补充公司全称或合同编号。")
    if pid and projects[pid]["status"] != "active":
        warnings.append("项目已暂停或已结项，请核实归属。")
    entry, difference, same = None, None, None
    if pid:
        same_doc = db.execute("""SELECT v.id,v.name,v.version FROM versions v
           JOIN documents d ON d.id=v.document_id WHERE d.project_id=? AND v.sha256=? AND d.archived=0
           ORDER BY v.created_at DESC LIMIT 1""", (pid, item["sha256"])).fetchone()
        same = dict(same_doc) if same_doc else None
    if pid and facts["kind"] == "invoice" and facts["invoice"]:
        records = [r for r in db.execute("SELECT * FROM entries WHERE project_id=? AND archived=0 AND kind='invoice'", (pid,))
                   if norm(r["number"]) == facts["invoice"]]
        if len(records) == 1:
            r = records[0]
            entry = dict(id=r["id"], number=r["number"], cents=r["amount"], date=r["date"], updated_at=r["updated_at"],
                         match=facts["cents"] == r["amount"])
            if not entry["match"]:
                warnings.append("票号已登记，原件金额与台账不一致或未能识别。")
            difference = _evidence(db, columns(r), pid)
        elif len(records) > 1:
            warnings.append("同一票号对应多笔记录，请先核对台账。")
    if facts["kind"] == "other":
        warnings.append("资料类型不明确，请手动选择。")
    if facts["kind"] == "invoice" and (not facts["invoice"] or not facts["cents"]):
        warnings.append("未识别完整的票号和金额，请核对原件。")
    if facts["kind"] == "delivery" and not re.search(r"交付|装车|到货|送货|签收|收货|卸车|现场", caption):
        warnings.append("请核对照片或交付资料所属批次。")
    if conflict or any("合同号无法" in s for s in warnings):
        pid = ""
        entry = difference = same = None
    return dict(**facts, project_id=pid, customer_id=cid, contract=projects[pid]["number"] if pid else "",
                reasons=list(dict.fromkeys(reasons)), warnings=list(dict.fromkeys(warnings)), conflict=conflict,
                entry=entry, difference=difference, same=same)
