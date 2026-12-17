import {useMemo,useState,type ReactNode} from 'react'
import {ArrowUpRight, BadgeCheck, Banknote, Calendar, ChevronRight, FileSignature, FileText, Files, FolderKanban, GitCompareArrows, Info, Landmark, MailCheck, MessageSquareText, Network, ReceiptText, ScrollText, Target, UsersRound, Waypoints, type LucideIcon} from 'lucide-react'
import type {Desk} from './App'
import type {Version,Page} from './types'
import {Badge, Button, Empty, PageTitle,fullTime,shortDate,money,type Tone} from './ui'
import {FileStamp,RowHead} from './FileBits'
import {fileIndex,example,type FileRecord} from './core'
import {active} from './business/model'
import {entryLabels,contractLabels,stageLabels,projectLabels,deliveryLabels} from './business/labels'
import './graph.css'
import {associations,strength,relationType} from './affinity'

type NodeId='customer'|'opportunity'|'history'|'contract'|'original'|'project'|'files'|'invoice'|'payment'|'delivery'
type Point={key:NodeId;label:string;main:string;meta:string;icon:LucideIcon;tone:Tone;col:number;row:number;open:()=>void}
type Event={name:string;sub:string;time:string;icon:LucideIcon;tone:Tone;open:()=>void;file?:Version;kind:NodeId}
const price=(x:number)=>money(x,Number.isInteger(x)?0:2)
export default function Relations(p:Desk) {
  const {state:s,go,openFile}=p,map=useMemo(()=>fileIndex(s),[s]),{ix}=map
  const projects=s.projects.filter(x=>ix.projectOpen(x.id))
  const pref=useMemo(()=>example(s)?.projectIds[0],[s])
  const [chosen,setChosen]=useState(p.id||pref||'')
  const [kind,setKind]=useState<NodeId>(),[year,setYear]=useState(''),[more,setMore]=useState(false)
  const project=projects.find(x=>x.id===(chosen||p.id))||projects[0]
  if(!project)return <>
    <PageTitle title="关系图谱" subtitle="以一个已签约项目为中心，追溯相关业务和原件。"/>
    <section className="panel"><Empty title="还没有可追溯的项目" icon={Network} description="合同经审批并实际签约后，项目将自动生成。" action={<Button icon={FileSignature} onClick={()=>go('contracts')}>查看合同</Button>}/></section>
  </>
  const projectId=project.id,customer=ix.customer(project.customer_id)!,opp=ix.opportunity(project.opportunity_id)!,contract=ix.contract(project.contract_id)!
  const contractVersion=ix.version(contract.version_id)
  const follow=ix.followups(customer.id).filter(f=>!f.archived&&f.opportunity_id===opp.id)
  const followIds=new Set(follow.flatMap(x=>x.version_ids))
  const bills=ix.entries(projectId).filter(active),bill=ix.bill(project)
  const deliveries=ix.deliveries(projectId).filter(active)
  const ledger=deliveries.filter(d=>d.status==='sent')
  const docs=map.records.filter(r=>!r.doc.archived&&r.doc.customer_id===customer.id&&(r.projectIds.includes(projectId)||
    r.versions.some(v=>followIds.has(v.id))||(!r.projectIds.length&&r.opportunityIds.includes(opp.id))))
  const years=new Set<string>()
  const timeline:Event[]=[]
  function add(e:Event){if(e.time){timeline.push(e);years.add(shortDate(e.time).slice(0,4))}}
  const nameTo=(page:Page,id:string)=>()=>go(page,id)
  add({name:'商机建档',sub:opp.title,time:opp.created_at,icon:Target,tone:'purple',open:nameTo('opportunities',opp.id),kind:'opportunity'})
  follow.forEach(f=>add({name:ix.userName(f.user_id)+' 记录跟进',sub:f.body,time:f.created_at,icon:MessageSquareText,tone:'purple',open:nameTo('opportunities',opp.id),kind:'history'}))
  if(contract.reviewed_at)add({name:ix.userName(contract.reviewer_id)+' 审批通过',sub:contract.number+' · '+(contract.review_comment||contract.title),time:contract.reviewed_at,icon:BadgeCheck,tone:'green',open:nameTo('contracts',contract.id),file:contractVersion,kind:'contract'})
  add({name:'实际签约并建立项目',sub:contract.number+' · '+price(contract.amount),time:contract.signed_date,icon:FolderKanban,tone:'green',open:nameTo('projects',projectId),file:contractVersion,kind:'contract'})
  for(const a of ix.reviews(projectId))add({name:{accepted:'验收通过',returned:'退回补件',reopened:'重新开启'}[a.outcome],
    sub:[a.contact,ix.userName(a.user_id)+' 登记',a.note].filter(Boolean).join(' · '),time:a.date,icon:BadgeCheck,
    tone:a.outcome==='accepted'?'green':'amber',open:nameTo('projects',projectId),file:ix.version(a.version_id),kind:'project'})
  for(const t of ix.workByProject(projectId))if(t.status==='done')add({name:t.kind==='supplement'?'提交补件':'完成项目任务',
    sub:[ix.userName(t.closed_by),t.title,t.note].join(' · '),time:t.closed_at,icon:FileText,tone:'blue',
    open:nameTo('projects',projectId),file:ix.version(t.version_ids[0]),kind:'project'})
  bills.forEach(b=>add({name:entryLabels[b.kind]+' '+price(b.amount),sub:[b.number,b.note].filter(Boolean).join(' · ')||project.title,time:b.date,icon:b.kind==='invoice'?ReceiptText:Banknote,tone:b.kind==='refund'?'amber':'green',open:nameTo('entries',b.id),file:ix.version(b.version_ids[0]),kind:b.kind==='invoice'?'invoice':'payment'}))
  deliveries.forEach(d=>add({name:(d.status==='sent'&&d.mode==='local'?'本地发件留档':deliveryLabels[d.status])+' · '+d.title,sub:d.to_email+' · '+d.version_ids.length+' 份附件',time:d.sent_at||d.created_at,icon:MailCheck,tone:d.status==='sent'?'green':'amber',open:nameTo('deliveries',d.id),file:ix.version(d.version_ids[0]),kind:'delivery'}))
  for(const r of docs)for(const v of r.versions)add({name:v.name+' · V'+v.version,sub:ix.userName(v.user_id)+' 保存 · '+(v.note||'查看原件'),icon:FileText,time:v.created_at,tone:'blue',open:()=>openFile(v.id),kind:'files'})
  timeline.sort((a,b)=>b.time.localeCompare(a.time))
  const list=timeline.filter(e=>(!year||shortDate(e.time).startsWith(year))&&(!kind||kind==='customer'||kind==='project'||e.kind===kind||kind==='original'&&e.file?.id===contract.version_id))
  const focus=(k:NodeId)=>{setKind(old=>old===k?undefined:k);setMore(false)}
  const fileRows=docs.filter(d=>!year||d.years.includes(year))
  const nodes:Point[]=[
    {key:'customer',label:'客户',main:customer.name,meta:ix.userName(customer.owner_id)+' 负责',icon:UsersRound,tone:'blue',col:1,row:1,open:nameTo('customers',customer.id)},
    {key:'opportunity',label:'商机',main:opp.title,meta:stageLabels[opp.stage]+' · '+ix.contracts(opp.id).filter(active).length+' 份合同',icon:Target,tone:'purple',col:1,row:2,open:nameTo('opportunities',opp.id)},
    {key:'history',label:'沟通',main:follow.length+' 条跟进',meta:followIds.size+' 个附件版本',icon:MessageSquareText,tone:'gray',col:1,row:3,open:nameTo('opportunities',opp.id)},
    {key:'contract',label:'合同',main:price(contract.amount),meta:contract.number,icon:FileSignature,tone:'green',col:2,row:2,open:nameTo('contracts',contract.id)},
    {key:'original',label:'签约原件',main:contractVersion?.name||'暂未关联',meta:contractVersion?'V'+contractVersion.version+' · '+contract.signed_date:'查看合同',icon:ScrollText,tone:'amber',col:2,row:3,open:()=>contractVersion?openFile(contractVersion.id,'preview'):go('contracts',contract.id)},
    {key:'project',label:'项目',main:project.title,meta:projectLabels[project.status],icon:FolderKanban,tone:'purple',col:3,row:2,open:nameTo('projects',projectId)},
    {key:'files',label:'项目及沟通原件',main:docs.length+' 份文件',meta:docs.reduce((n,r)=>n+r.versions.length,0)+' 个历史版本',icon:Files,tone:'blue',col:3,row:1,open:()=>go('files',projectId)},
    {key:'invoice',label:'已开票',main:price(bill.invoice),meta:bills.filter(e=>e.kind==='invoice').length+' 笔开票',icon:ReceiptText,tone:'green',col:4,row:1,open:()=>go('projects',projectId)},
    {key:'payment',label:'净回款',main:price(bill.net),meta:bill.outstanding>=0?'待收 '+price(bill.outstanding):'多收 '+price(-bill.outstanding),icon:Banknote,tone:'green',col:4,row:2,open:()=>go('projects',projectId)},
    {key:'delivery',label:'交付',main:ledger.length+' / '+deliveries.length+' 批已发',meta:ledger.length?ledger.reduce((n,d)=>n+d.version_ids.length,0)+' 份发件附件':'待登记或发送',icon:MailCheck,tone:'amber',col:4,row:3,open:()=>go('projects',projectId)},
  ]
  const selected=nodes.find(n=>n.key===kind)
  const muted=()=>setKind(undefined)
  const switchProject=(id:string)=>{setChosen(id);muted();setYear('');setMore(false)}
  return <div className="nx-graph">
    <PageTitle title="关系图谱" subtitle="选中节点查看对应的业务凭据，点击箭头进入详情。">
      <select aria-label="选择项目" className="control nx-graph-project" value={projectId} onChange={e=>switchProject(e.target.value)}>
        {projects.map(a=><option key={a.id} value={a.id}>{a.title}</option>)}
      </select>
      <Button variant="primary" icon={ArrowUpRight} onClick={()=>go('projects',projectId)}>项目详情</Button>
    </PageTitle>
    <div className="nx-stack">
      <section className="panel nx-graph-stage">
        <div className="nx-graph-head nx-between nx-wrap">
          <div className="nx-row"><span className="nx-graph-badge"><Waypoints size={18}/></span><h2>{project.title}</h2><Badge tone="green" dot>{projectLabels[project.status]}</Badge></div>
          <span className="nx-small">签约于 {contract.signed_date} · {contract.number}</span>
        </div>
        <div className="nx-graph-pad"><div className="nx-graph-grid">
          <svg className="nx-graph-paths" preserveAspectRatio="none" viewBox="0 0 1000 360" fill="none" aria-hidden="true">
            <g strokeWidth="1.9" stroke="#b9c1db" vectorEffect="non-scaling-stroke"><path d="M102 52V310M102 180H898M368 180V310M632 180V52M765 180V70Q765 50 785 50H898M765 180V290Q765 310 785 310H898"/></g>
            <path d="M102 180H898" stroke="#8f92e4" strokeWidth="2.1"/>
            <g fill="#989be7" stroke="#fff" strokeWidth="2"><circle cx="234" cy="180" r="5"/><circle cx="500" cy="180" r="5"/><circle cx="765" cy="180" r="6"/></g>
          </svg>
          {nodes.map(n=><div key={n.key} className={'nx-node '+(n.key==='project'?'origin ':'')+(kind===n.key?'current':'')} style={{gridColumn:n.col,gridRow:n.row}}>
            <button className="nx-node-main" onClick={()=>focus(n.key)} title={n.main+' · 仅看此节点的凭据'} aria-pressed={kind===n.key}>
              <div className="nx-row"><span className={'nx-node-icon nx-'+n.tone}><n.icon size={15}/></span>{n.label}</div>
              <b className="nx-ell">{n.main}</b><div className="nx-small nx-ell">{n.meta}</div>
            </button>
            <button className="nx-node-open" title={'打开'+n.label} aria-label={'打开'+n.label} onClick={n.open}><ArrowUpRight size={15}/></button>
          </div>)}
          <div className="nx-graph-mini" style={{gridColumn:2,gridRow:1}}><span>业务关系</span><span>凭据关联</span></div>
        </div></div>
        <div className="nx-graph-foot"><span><Info size={15}/>按登记的业务关系汇总全周期金额，净回款已扣除退款。</span><button className="nx-link" onClick={()=>{setKind(undefined);setYear('')}}>清除筛选</button></div>
      </section>
      <div className="nx-graph-more">
        <section className="panel">
          <RowHead title={<>{selected?selected.label+'凭据':'项目时间线'} <Badge>{list.length}</Badge></>}>
            <select className="control" aria-label="时间线年度" value={year} onChange={e=>{setYear(e.target.value);setMore(false)}}>
              <option value="">跨年度</option>{Array.from(years).sort().reverse().map(y=><option value={y} key={y}>{y} 年</option>)}
            </select>
          </RowHead>
          {list.length>0?<div className="nx-chronicle">
            {list.slice(0,more?Infinity:8).map((e,i)=><div key={i} className="nx-history-row">
              <span className={'nx-event-icon nx-'+e.tone}><e.icon size={15}/></span><div className="nx-grow">
                <button onClick={e.open} title={e.sub}><b className="nx-ell">{e.name}</b><div className="nx-small nx-ell">{e.sub}</div></button>
                <div className="nx-wrap"><time>{fullTime(e.time)}</time>
                {e.file&&<button className="nx-link" onClick={()=>openFile(e.file!.id)}><FileText size={13}/>查看 V{e.file.version} 依据</button>}</div>
              </div><Button variant="ghost" size="sm" icon={ChevronRight} onClick={e.open} title="查看详情"/></div>)}
            {list.length>8&&<button className="nx-show-all" onClick={()=>setMore(x=>!x)}>{more?'收起':'展开全部记录'}</button>}
          </div>:<Empty title="未找到该范围的凭据" action={<Button variant="soft" onClick={()=>{muted();setYear('')}}>查看完整时间线</Button>}/>}
        </section>
        <section className="panel">
          <RowHead title="项目与沟通文件" more="项目文件库" onMore={()=>go('files',projectId)}/>
          <div className="nx-graph-docs">{fileRows.map(r=>{
            const sent=r.sent.find(d=>d.item.project_id===projectId&&(!year||shortDate(d.item.sent_at).startsWith(year)))
            const main=sent?.version||r.versions.find(v=>!year||shortDate(v.created_at).startsWith(year))||r.latest
            const link=associations(map,r,main).find(a=>a.project.id===projectId)
            return <div key={r.doc.id} className="nx-graph-doc">
              <FileStamp name={main.name} size={35}/><div className="nx-grow"><button className="nx-ell" onClick={()=>openFile(main.id)}>{main.name}</button>
                <div className="nx-wrap"><span>当前查看 V{main.version} / 共 {r.versions.length} 版</span>{link&&<button className="nx-link" title={link.why} onClick={()=>openFile(main.id,'projects')}>{strength(link)} · {relationType(link)}</button>}{sent&&<Badge tone="green">发件留档</Badge>}</div></div>
              {r.versions.length>1&&<Button icon={GitCompareArrows} size="sm" variant="soft" onClick={()=>openFile(r.latest.id,'diff',sent?.version.id)}>对比</Button>}
            </div>
          })}</div>
          {!fileRows.length&&<Empty title="该年度暂无关联文件"/>}
        </section>
      </div>
    </div>
  </div>
}
