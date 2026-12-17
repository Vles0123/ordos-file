"""Fictional, entirely offline demonstration workspace. No mail transport is invoked."""
from __future__ import annotations

import os
from datetime import datetime, timedelta
from pathlib import Path

from .config import Settings
from .library import attach, file_target, inspect_file
from .mail import compose, send_detail
from .objects import object_path, save_bytes
from .store import DB, TZ, audit, get, insert, update


def seed(db: DB, cfg: Settings) -> None:
    today = datetime.now(TZ).replace(microsecond=0, hour=8, minute=0, second=0)

    def ts(days: int = 0, minute: int = 0) -> str:
        return (today + timedelta(days=days, minutes=minute)).isoformat(timespec="milliseconds")

    def date(days: int = 0) -> str:
        return ts(days)[:10]

    def dated(value: str, clock: str = "09:30") -> str:
        return f"{value}T{clock}:00.000+08:00"

    def file(name: str, body: str | bytes, when: str, *, oid: str = "", pid: str = "",
             did: str = "", actor: str = "ops", note: str = "") -> dict:
        if isinstance(body, str):
            body = (body.strip() + "\n\n演示数据 · 所涉客户和业务均属虚构，不能作为实际交易凭证。\n").encode()
        sha = save_bytes(cfg, body)
        user = get(db, "users", actor)
        target = file_target(db, user, project_id=pid, opportunity_id=oid, document_id=did)
        info = inspect_file(object_path(cfg, sha), name)
        return attach(db, cfg, user, target, name, sha, len(body), info, note=note, when=when, seed=True)

    def delivered(pid: str, title: str, vids: list[str], to: str, when: str, body: str) -> str:
        cid = get(db, "projects", pid)["customer_id"]
        key = insert(db, "deliveries", dict(
            customer_id=cid, project_id=pid, title=title, version_ids=vids, user_id="ops",
            body=body, to_email=to, cc_email=cfg.archive_email, due_date=when[:10],
            status="sent", sent_at=when, mode="local",
        ), when)
        row = get(db, "deliveries", key)
        files = [get(db, "versions", v) for v in vids]
        eml, mid = compose(cfg, row, files, when)
        sha = save_bytes(cfg, eml)
        update(db, "deliveries", key, dict(message_id=mid, eml_sha256=sha), when)
        audit(db, "ops", "本地模拟发送", "deliveries", key, send_detail(row, files, mid, sha), when)
        return key

    def line(pid: str, kind: str, amount: int, when: str, number: str, note: str,
             vids: list[str] | None = None) -> str:
        cid = get(db, "projects", pid)["customer_id"]
        eid = insert(db, "entries", dict(project_id=pid, customer_id=cid, kind=kind, amount=amount,
                     date=when[:10], number=number, note=note, version_ids=vids or []), when)
        label = {"invoice": "开票", "payment": "回款", "refund": "退款"}[kind]
        audit(db, "ops", "新增票款", "entries", eid, f"{label} {amount:.2f} 元 · {number}", when)
        return eid

    customers = (
        # Short names are intentional. These customers and contacts are fictional.
        ("beimu", "北牧牧业", "鄂托克旗 · 苏米图", "奶牛养殖", "ops", "乌兰",
         "按批次收货，交付清单需附装车净重。邮件发给采购，留档一份给综合管理。",
         "冬储羊草 400 吨，合同金额 43.2 万元。第二批复磅待核对。"),
        ("qinghe", "青禾牧场", "达拉特旗 · 白泥井", "奶牛养殖", "sales", "周平",
         "希望每周二确认到货计划，接受分期开票。", "冬储补库 260 吨"),
        ("xingye", "星野饲草合作社", "杭锦旗 · 锡尼", "饲草经销", "ops", "阿茹娜",
         "每批分价目表和质检记录两份文件。", "天然草捆 180 吨"),
        ("yunshan", "云杉农牧", "伊金霍洛旗 · 乌兰木伦", "肉羊养殖", "sales", "许茜",
         "质检报告需在发车前传给饲养主管。", "秋季储备羊草 320 吨"),
        ("hequ", "河曲乳业", "准格尔旗 · 沙圪堵", "乳品加工", "boss", "高川",
         "按月汇总开票，单独核对运输费用。", "泌乳期牧草供应 500 吨"),
        ("qishan", "栖山联合牧场", "乌审旗 · 嘎鲁图", "肉牛养殖", "sales", "李琴",
         "首次合作，拟先试单一个批次。", "报价洽谈中"),
        ("huize", "汇泽饲料", "鄂托克前旗 · 敖勒召其", "饲料加工", "sales", "巴图",
         "按含水率分级计价，须保留检测记录。", "春季框架采购待审批"),
        ("muyuan", "牧原谷仓", "东胜区 · 罕台", "仓储物流", "ops", "那仁",
         "预留夜间卸车时间，按仓位核对数量。", "年度补库方案待确认"),
        ("luyuan", "绿原草业", "达拉特旗 · 树林召", "饲草经销", "boss", "苏明",
         "重点关注区域报价和交付半径。", "对外报价按打捆规格区分"),
        ("yingshan", "映山农垦", "康巴什区 · 北区", "天然牧草", "sales", "安晴",
         "关注压捆密度和冬储损耗。", "近期参与两场冬储采购询价"),
    )
    for i, (slug, name, loc, industry, owner, person, pref, recent) in enumerate(customers):
        cid = f"c-{slug}"
        created = dated("2025-10-18") if i == 0 else ts(-160 + i)
        insert(db, "customers", dict(
            id=cid, name=name, owner_id=owner, grant_ids=["sales"] if slug == "xingye" else [],
            industry=industry, address=loc, kind="competitor" if i >= 8 else "customer",
            preference=pref, recent_deal=recent, notes="虚构档案，用于演示文件关联与业务跟进。",
            updated_at=ts(-i),
        ), created)
        insert(db, "contacts", dict(customer_id=cid, name=person, position="采购负责人" if i < 8 else "市场负责人",
               email=f"{slug}@example.test", notes="业务邮件联系人"), created)
    insert(db, "contacts", dict(customer_id="c-beimu", name="赵静", position="财务经理",
           email="beimu.accounts@example.test", notes="核对开票和回款"), dated("2025-11-03"))
    # 97 additional customer records give a realistic list size without overloading the active inbox.
    areas = ("乌审", "达旗", "杭锦", "准旗", "东胜", "伊旗", "鄂前旗", "鄂旗", "康巴什", "沿河")
    brands = ("青穗", "金涧", "丰实", "星禾", "岩泉", "远林", "晴湖", "秋野", "东岭", "长青")
    sectors = (("家庭牧场", "肉牛养殖"), ("草业合作社", "饲草经销"), ("饲料加工厂", "饲料加工"),
               ("农牧联合社", "奶牛养殖"), ("肉羊繁育场", "肉羊养殖"))
    for i in range(97):
        sector, industry = sectors[i % len(sectors)]
        insert(db, "customers", dict(
            id=f"c-demo-{i:03}", name=f"{areas[i//10]}{brands[i%10]}{sector}",
            kind="customer", owner_id=("sales", "sales", "ops", "boss")[i % 4],
            industry=industry, address=f"鄂尔多斯 · {areas[i//10]}",
            notes="区域客户名录 · 虚构演示数据", archived=1 if i in (82, 91) else 0,
        ), ts(-200-i))
    cid, oid, pid = "c-beimu", "o-beimu", "p-beimu"
    insert(db, "opportunities", dict(id=oid, customer_id=cid, title="北牧冬储羊草采购",
           amount=432000, stage="won", notes="分批交付，逐批附带装车记录。"), dated("2025-10-20"))
    initial = file("北牧冬储报价单.txt", """
北牧牧业 | 2025–2026 冬储采购报价
天然羊草 400 吨，单价 1,080 元/吨。
含税总额 432,000.00 元
按批次汇总车辆装车记录，实际数量以双方确认文件为准。""", dated("2025-11-01"), oid=oid, actor="ops")
    first_contract = file("北牧冬储羊草供货合同.txt", """
北牧牧业冬储羊草供货合同
合同编号 YC-2025-018
客户名 北牧牧业
供货数量 400 吨 | 单价 1,080 元/吨
含税总额 432,000.00 元
付款安排 首付款 129,600 元，余款按批次结算。
交付时间 2025 年 12 月起分批安排，复磅差异由双方另行确认。""", dated("2025-11-06"),
                          oid=oid, actor="ops", note="确认付款安排")
    insert(db, "followups", dict(customer_id=cid, opportunity_id=oid, user_id="ops",
           body="采购确认先按 400 吨备货，要求每批保留装车记录与邮件凭证。", version_ids=[
               initial["version_id"], first_contract["version_id"]]), dated("2025-11-07"))
    contract = insert(db, "contracts", dict(
        id="k-beimu", customer_id=cid, opportunity_id=oid, title="北牧牧业冬储羊草", number="YC-2025-018",
        amount=432000, version_id=first_contract["version_id"], status="signed", reviewer_id="boss",
        review_comment="按合同分批结算，留存每批交付文件。", reviewed_at=dated("2025-11-10"),
        signed_date="2025-11-11",
    ), dated("2025-11-08"))
    audit(db, "boss", "批准合同", "contracts", contract, "YC-2025-018 · 供货 400 吨", dated("2025-11-10"))
    insert(db, "projects", dict(
        id=pid, title="北牧牧业冬储羊草", customer_id=cid, opportunity_id=oid, contract_id=contract,
        status="active", due_date=date(5), notes="第二批已发 V2，复磅修订版 V3 仍在内部核对。",
    ), dated("2025-11-11"))
    update(db, "contracts", contract, dict(project_id=pid), dated("2025-11-11"))
    audit(db, "ops", "签约建项", "projects", pid, "北牧牧业冬储羊草 · YC-2025-018", dated("2025-11-11"))
    line(pid, "payment", 129600, dated("2025-11-12"), "HK-1120", "合同首款")
    first = file("第一批交付清单.txt", """
北牧牧业冬储羊草 · 第一批交付清单
合同编号 YC-2025-018
交付时间 2025-12-08
天然羊草 120 吨，3 车，每车 40 吨。
合计 129,600.00 元""", dated("2025-12-07"), pid=pid)
    delivered(pid, "北牧牧业 · 第一批交付清单", [first["version_id"]], "beimu@example.test",
              dated("2025-12-08"), "乌兰，您好！第一批天然羊草共 120 吨，装车明细见附件，请核对。")
    line(pid, "invoice", 129600, dated("2025-12-10"), "FP-0108", "首批开票")
    batch = {}
    for n, day, note in (
        (1, "2025-12-25", "备货预估 115 吨，等待装车复核"),
        (2, "2025-12-28", "交付版 · 120 吨，合计 129,600 元"),
        (3, "2026-01-03", "内部修订 · 第三车复磅后总量 118.5 吨，尚未对外发送"),
    ):
        body = (Path(__file__).with_name("samples") / f"bm-delivery-v{n}.pdf").read_bytes()
        batch = file("第二批交付清单.pdf", body, dated(day), pid=pid, did=batch.get("id", ""), note=note)
        if n in (2, 3) and cfg.ai_enabled and os.getenv("NEXUS_DEMO_ANALYZE") == "1":
            # The packaged demo opts in only after local model discovery.
            db.execute("UPDATE annotations SET pending=1 WHERE version_id=?", (batch["version_id"],))
        if n == 2:
            sent = batch["version_id"]
            delivered(pid, "北牧牧业 · 第二批交付清单", [sent], "beimu@example.test",
                      dated(day, "14:35"), "乌兰，您好！第二批天然羊草装车 3 车，共 120 吨，合计 129,600 元。"
                      "随信附上本次交付清单，请核对各车净重。")
            line(pid, "invoice", 129600, dated("2025-12-29"), "FP-0128", "第二批开票", [sent])
            line(pid, "payment", 129600, dated("2025-12-30"), "HK-1230", "第二批货款")
    insert(db, "followups", dict(
        customer_id=cid, opportunity_id=oid, user_id="ops", next_date=date(1),
        body="第三车复磅净重差 1.5 吨。客户持有 12 月 28 日发送的 V2，内部 V3 需对方确认后再结算。",
        version_ids=[sent, batch["version_id"]],
    ), ts(-1))
    insert(db, "shares", dict(sender_id="ops", user_id="boss", version_id=batch["version_id"],
           message="第二批复磅有差异，请对照已发 V2 核对内部修订。"), ts(-1, 30))
    audit(db, "ops", "内网发送", "versions", batch["version_id"], "第二批交付清单.pdf · V3 → 苏和", ts(-1, 30))

    deals = (
        ("qinghe", "青禾牧场冬储补库", 260, 1050, "signed", 35),
        ("xingye", "星野天然草捆供应", 180, 1030, "signed", 30),
        ("yunshan", "云杉秋季储备羊草", 320, 1060, "signed", 26),
        ("hequ", "河曲乳业年度供应", 500, 1090, "signed", 20),
        ("qishan", "栖山首批试单", 60, 1120, "pending", 8),
        ("huize", "汇泽春季框架采购", 380, 1060, "pending", 7),
        ("muyuan", "牧原谷仓年度补库", 210, 1030, "approved", 6),
        ("qinghe", "青禾加购草捆", 80, 1050, "draft", 5),
        ("xingye", "星野补充采购", 60, 1000, "rejected", 4),
    )
    for i, (slug, title, tons, price, status, ago) in enumerate(deals):
        cid = f"c-{slug}"
        c = get(db, "customers", cid)
        actor = c["owner_id"]
        amount = tons * price
        code = f"YC-{today.year}-{41+i:03}"
        oid = f"o-{slug}" if i < 7 else f"o-{slug}-2"
        insert(db, "opportunities", dict(
            id=oid, customer_id=cid, title=title, amount=amount,
            stage="won" if status == "signed" else "negotiation" if i != 7 else "proposal",
            next_date="" if status == "signed" else date(i-6), notes=c["preference"],
        ), ts(-ago-5, 20))
        contract_file = file(f"{title}供货合同.txt", f"""
{title}供货合同
合同编号 {code}
客户名 {c['name']}
天然羊草 {tons} 吨，单价 {price:,} 元/吨。
含税总额 {amount:,}.00 元
付款安排 签约后付 30%，余款按批次交付结算。
备注 {c['preference']}""", ts(-ago-4, 90), oid=oid, actor=actor)
        insert(db, "followups", dict(customer_id=cid, opportunity_id=oid, user_id=actor,
               body=c["preference"], version_ids=[contract_file["version_id"]],
               next_date="" if status == "signed" else date(i-6)), ts(-ago-3, 180))
        reviewed = status in ("signed", "approved", "rejected")
        kid = insert(db, "contracts", dict(
            customer_id=cid, opportunity_id=oid, title=title, number=code,
            amount=amount, version_id=contract_file["version_id"], status=status,
            reviewer_id="boss" if reviewed else "", reviewed_at=ts(-ago-1, 100) if reviewed else "",
            review_comment=("请补充到货复核期限" if status == "rejected" else "按约定执行") if reviewed else "",
            signed_date=date(-ago) if status == "signed" else "",
        ), ts(-ago-2, 30))
        if status == "pending":
            audit(db, actor, "提交审批", "contracts", kid, f"{code} · {title}", ts(-ago-1))
        if status != "signed":
            continue
        pid = insert(db, "projects", dict(
            id=f"p-{slug}", title=title, contract_id=kid, customer_id=cid, opportunity_id=oid,
            status="active", due_date=date(4+i*5), notes=c["preference"],
        ), ts(-ago))
        update(db, "contracts", kid, dict(project_id=pid), ts(-ago))
        audit(db, actor, "签约建项", "projects", pid, f"{title} · {code}", ts(-ago))
        line(pid, "invoice", amount//2, ts(-ago+1), f"FP-{301+i}", "首批开票")
        line(pid, "payment", amount*3//10, ts(-ago+2), f"HK-{501+i}", "首付款 30%")
        if i == 0:
            line(pid, "payment", 10000, ts(-ago+3), "HK-501B", "补付备货款")
            line(pid, "refund", 1500, ts(-ago+4), "TK-001", "退回重复支付的装卸费")
        detail = file(f"{title}装运计划.txt", f"""
{title} | 第一批装运计划
合同编号 {code}
客户名 {c['name']}
交付时间 {date(i-1)}
本批计划 {tons//2} 吨，每车以现场装车记录为准。
备注 {c['preference']}""", ts(-ago+6, 180), pid=pid)
        insert(db, "deliveries", dict(
            customer_id=cid, project_id=pid, title=f"{c['name']} · 首批装运计划",
            to_email=f"{slug}@example.test", cc_email=cfg.archive_email,
            body="您好，附件为本批装运计划，请核对计划日期和装运数量。",
            version_ids=[detail["version_id"]], due_date=date(i-1), status="draft", user_id="ops", mode="local",
        ), ts(-ago+8, 60))

        if i == 0:
            insert(db, "shares", dict(sender_id="ops", user_id="sales", version_id=detail["version_id"],
                   message="请与青禾核对计划日期及装运数量，确认后再安排发车。"), ts(-1, 40))
            audit(db, "ops", "内网发送", "versions", detail["version_id"], f"{title}装运计划 · V1 → 李娜", ts(-1, 40))

    # One completed advisory job, alongside the five original active demonstration projects.
    from . import radar, research
    from .survey_reader import read_survey
    cid,oid,pid,kid="c-chengchuan","o-chengchuan","p-chengchuan","k-chengchuan"
    ops=get(db,"users","ops")
    insert(db,"customers",dict(id=cid,name="澄川化工",kind="customer",owner_id="ops",industry="煤化工",
           address="鄂尔多斯 · 示范园区",notes="虚构的技术咨询客户，用于演示跨月走访。"),dated("2026-04-02"))
    insert(db,"opportunities",dict(id=oid,customer_id=cid,title="生产线能效诊断",stage="won",amount=65000,
           notes="先定量梳理能耗，再评估技术对接条件。"),dated("2026-04-03"))
    doc=file("能效诊断服务合同.txt","澄川化工 · 技术咨询服务\n合同编号 ZX-2026-004\n分两阶段调研，交付能耗诊断报告。",dated("2026-04-05"),oid=oid)
    insert(db,"contracts",dict(id=kid,customer_id=cid,opportunity_id=oid,title="能效诊断服务",number="ZX-2026-004",
           amount=65000,version_id=doc["version_id"],status="signed",reviewer_id="boss",
           reviewed_at=dated("2026-04-07"),signed_date="2026-04-08"),dated("2026-04-06"))
    insert(db,"projects",dict(id=pid,customer_id=cid,opportunity_id=oid,title="澄川化工能效诊断",contract_id=kid,
           status="completed",due_date="2026-11-30",notes="四月现场走访，十一月补齐设备台账。诊断报告已按约交付。"),dated("2026-04-08"))
    update(db,"contracts",kid,dict(project_id=pid),dated("2026-04-08"))
    audit(db,"ops","签约建项","projects",pid,"澄川化工能效诊断 · ZX-2026-004",dated("2026-04-08"))
    research.classify(db,ops,"projects",pid,dict(line="技术咨询",material="",occurred_on=""),when=dated("2026-04-08"))

    def visit(client,body,when,project=""):
        name=get(db,"customers",client)["name"]+" · 走访调研表.txt"
        sha=save_bytes(cfg,(body.strip()+"\n\n虚构企业 · 内部演示专用\n").encode())
        path=object_path(cfg,sha)
        reading=read_survey(path,name,False)
        out=attach(db,cfg,ops,file_target(db,ops,customer_id=client,project_id=project),name,sha,path.stat().st_size,
                   reading["info"],note="企业调研",when=when,seed=True)
        values=dict(reading["fields"])
        day=values.pop("visited_on")
        research.record_survey(db,ops,client,out,values,day,reading,when=when)
        research.classify(db,ops,"versions",out["version_id"],
            dict(line="企业调研" if not project else "",material="过程资料",occurred_on=day),when=when)
        return out["version_id"]

    visit_id=visit(cid,"""企业名称：澄川化工
调研日期：2026-04-10
所属行业：煤化工
企业地址：鄂尔多斯 · 示范园区
联系人：林工
职务：生产主管
经营范围：甲醇生产与精馏
年用电量：4.6 亿度
实际需求：先核对用电基线，评估余热回收和节能改造空间
企业标签：甲醇、节能、余热回收""",dated("2026-04-10"),pid)
    insert(db,"followups",dict(customer_id=cid,opportunity_id=oid,user_id="ops",body="现场核对甲醇生产线用电，待设备检修后补录运行数据。",
           version_ids=[visit_id]),dated("2026-04-12"))
    draft=file("能效诊断方案.txt","澄川化工能效诊断方案\n一期重点核实生产线额定能耗。",dated("2026-05-11"),pid=pid,actor="ops")
    file("能效诊断方案.txt","澄川化工能效诊断方案\n一期核实生产线的实际能耗，二期补充停机记录。",dated("2026-07-14"),
         pid=pid,actor="boss",did=draft["id"],note="补充检修期间的计量口径")
    extra=file("设备运行台账 · 十一月补件.txt","编号 ZX-2026-004\n补录循环水系统与生产线运行时数，供诊断报告复核。",dated("2026-11-03"),pid=pid)
    insert(db,"followups",dict(customer_id=cid,opportunity_id=oid,user_id="ops",body="已将十一月补件归入四月的技术咨询项目。",
           version_ids=[extra["version_id"]]),dated("2026-11-04"))
    result=file("能效诊断报告 · 交付稿.txt","澄川化工能效诊断\n优先复核余热利用与循环水能耗，按月追踪变化。",dated("2026-11-18"),pid=pid)
    delivered(pid,"能效诊断报告 · 第一阶段",[result["version_id"]],"plant@example.test",dated("2026-11-20"),"模拟交付诊断报告。")
    line(pid,"invoice",65000,dated("2026-11-21"),"ZX-FP-004","全额开票")
    line(pid,"payment",65000,dated("2026-11-25"),"ZX-HK-004","按合同收讫")
    insert(db,"customers",dict(id="c-yuanbei",name="原北循环材料",industry="再生资源",kind="customer",
           owner_id="ops",address="鄂尔多斯 · 虚构示范区"),dated("2026-06-07"))
    visit("c-yuanbei","""企业名称：原北循环材料
调研日期：2026-06-11
经营范围：工业固废处置、粉煤灰资源化
技术难题：分选工序能耗偏高
实际需求：固废综合利用项目申报
企业标签：固废、循环利用、粉煤灰""",dated("2026-06-11"))
    visit("c-qinghe","""企业名称：青禾牧场
调研日期：2026-09-03
经营范围：奶牛养殖、牧草种植、良种扩繁
实际需求：寻找牧草良种扩繁合作订单
融资需求：季节性流动资金周转
企业标签：牧草、良种扩繁""",dated("2026-09-03"))
    examples=[
        ("research","KJ-014","循环水换热器超声波在线除垢技术","面向换热器频繁结垢场景。在安排试点前需核实设备材质、管径与清洗周期。",["换热器","超声波","在线除垢"],0),
        ("tender","ZB-072","牧草良种扩繁与种源示范服务采购","公开征集具备牧草种植和良种扩繁经验的服务单位，需核实场地、种源和履约资质。",["牧草","良种扩繁"],10),
        ("policy","ZC-025","工业固废资源化示范项目征集","关注粉煤灰等固体废物的循环利用，需核实项目所在地区、环保手续与投入比例。",["固废","资源化","粉煤灰"],18),
        ("research","KJ-012","低温余热回收与节能改造工艺","面向甲醇精馏等连续生产工艺的热能回收。对接前需核实温度和流量。",["余热回收","节能","甲醇"],0),
        ("finance","JR-003","季节性流动资金需求征询","仅用于登记意向和安排回访，实际条件由相关机构另行核实。",["流动资金"],28),
    ]
    for i,(kind,code,title,body,keys,days) in enumerate(examples):
        radar.put(db,ops,radar.validate(dict(kind=kind,source="模拟资料库",external_id=code,title=title,
            description=body+" 本条为虚构样例。",keywords=keys,region="鄂尔多斯",published_on=date(-i-1),
            deadline=date(days) if days else "",visibility="team")),when=ts(-i-1,25))

    # Opt in at first creation only. Never inject a demonstration transaction into an existing workspace.
    if os.getenv("NEXUS_DEMO_WORKFLOW") == "1" and cfg.demo:
        cid, oid, pid = "c-energy", "o-energy", "p-energy"
        title = "星河牧场节能诊断"
        insert(db, "customers", dict(id=cid, name="星河牧场", owner_id="sales", kind="customer",
               industry="奶牛养殖", address="达拉特旗 · 虚构示范区", notes="演示客户，业务与金额均属虚构。"), ts(-22))
        insert(db, "opportunities", dict(id=oid, customer_id=cid, title=title, amount=100000,
               stage="won", notes="核对冷库和挤奶设备的用电数据。"), ts(-19))
        insert(db, "lead_paths", dict(id=oid, customer_id=cid, origin="manual", created_at=ts(-19),
               qualified_at=ts(-16), qualified_by="sales"))
        audit(db, "sales", "线索转为商机", "opportunities", oid, "确认诊断范围和预算", ts(-16))
        insert(db, "followups", dict(customer_id=cid, opportunity_id=oid, user_id="sales",
               body="张工确认报价，要求每台设备列出编号、功率、运行时长。"), ts(-14))
        vid = file("星河牧场节能诊断合同.txt", "双方约定含税总价 100,000 元。首款 30,000 元，"
                   f"于 {date(-2)} 前结清。尾款 70,000 元，约定 {date(20)} 到账。", ts(-13), oid=oid)["version_id"]
        kid = insert(db, "contracts", dict(id="k-energy", customer_id=cid, opportunity_id=oid, title=title,
                     number="DEMO-XH-01", amount=100000, version_id=vid, status="signed", reviewer_id="boss",
                     review_comment="按两期收款，验收需附设备明细。", reviewed_at=ts(-12),
                     signed_date=date(-10)), ts(-13, 5))
        audit(db, "boss", "批准合同", "contracts", kid, "DEMO-XH-01", ts(-12))
        insert(db, "projects", dict(id=pid, customer_id=cid, opportunity_id=oid, contract_id=kid,
               title=title, status="active", due_date=date(5), notes="已交付首版。待补齐设备明细并复验。"), ts(-10))
        update(db, "contracts", kid, {"project_id": pid}, ts(-10))
        audit(db, "ops", "签约建项", "projects", pid, title, ts(-10))
        for key, label, amount, due in (("first", "首付款", 30000, -2), ("last", "尾款", 70000, 20)):
            plan_id = insert(db, "payment_plans", dict(id="term-energy-" + key, title=label, amount=amount,
                             project_id=pid, customer_id=cid, created_by="ops", owner_id="sales",
                             due_date=date(due)), ts(-10, 10))
            audit(db, "ops", "登记回款计划", "payment_plans", plan_id, f"{label} · {amount} 元 · {date(due)}", ts(-10, 10))
        eid = line(pid, "payment", 20000, ts(-4), "DEMO-HK-XH-01", "首付款部分到账")
        insert(db, "entry_allocations", dict(id=eid, plan_id="term-energy-first"))
        audit(db, "ops", "变更流水分期", "entries", eid, "指定首付款", ts(-4))
        report = file("节能诊断报告.txt", "已确认冷库存在同时启停现象，建议错峰运行。设备明细待补。", ts(-3), pid=pid)
        delivered(pid, "星河牧场 · 节能诊断报告", [report["version_id"]], "energy@example.test",
                  ts(-3, 5), "张工，您好。请查收本次诊断报告。")
        note = "缺少设备台账，请补充编号、功率和运行时长"
        reply = file("张工的验收反馈.txt", note, ts(-1), pid=pid)
        task = insert(db, "work_tasks", dict(customer_id=cid, project_id=pid, kind="supplement",
                      title="验收补件 · " + note, created_by="ops", owner_id="sales", due_date=date(1)), ts(-1, 10))
        audit(db, "ops", "安排任务", "work_tasks", task, note + " · 李娜", ts(-1, 10))
        insert(db, "acceptance_events", dict(project_id=pid, customer_id=cid, outcome="returned",
               user_id="ops", contact="张工", note=note, date=date(-1), task_id=task,
               version_id=reply["version_id"], created_at=ts(-1, 10)))
        update(db, "projects", pid, {}, ts(-1, 10))
        audit(db, "ops", "验收退回补件", "projects", pid, note + " · " + task, ts(-1, 10))
