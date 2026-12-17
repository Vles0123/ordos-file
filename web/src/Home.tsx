import {useMemo,useState,type ReactNode} from 'react'
import {
 Radar, ScanText, CalendarRange, ArrowUpRight, BadgeCheck, Box, CalendarClock, Check, ChevronRight, CircleDollarSign, Clock3, FilePlus2, FileSearch, FileSignature, FolderKanban, History,
 Layers3, MailCheck, Plus, ReceiptText, ScanLine, Search, Send, ShieldCheck, UploadCloud, UsersRound, Wallet, type LucideIcon
} from 'lucide-react'
import type {Desk} from './App'
import {Badge,Button,Empty,PageTitle,money,shortDate,type Tone} from './ui'
import {FileStamp,FileDrop,RowHead} from './FileBits'
import {fileIndex,isVisible,smartTime,tasks,today} from './core'
import {total} from './business/model'
import './home.css'

type Task={title:string;context:string;tag:string;tone:Tone;icon:LucideIcon;doIt:()=>void;cta:string;date?:string}
function due(date:string){
  if(!date)return {tag:'未排期',tone:'gray' as Tone}
  const day=Math.round((Date.parse(date)-Date.parse(today()))/86400000)
  if(day<0)return {tag:'逾期 '+-day+' 天',tone:'red' as Tone}
  if(day===0)return {tag:'今天',tone:'amber' as Tone}
  if(day===1)return {tag:'明天',tone:'blue' as Tone}
  return {tag:date.slice(5).replace('-','/')+' 到期',tone:'gray' as Tone}
}
function amount(x:number){
  return x>=10000?<>{(x/10000).toLocaleString('zh-CN',{maximumFractionDigits:2})}<small>万元</small></>:<>{x.toLocaleString('zh-CN',{maximumFractionDigits:2})}<small>元</small></>
}
const invoiceText=(x:number)=>money(x,Number.isInteger(x)?0:2)
export default function Home(p:Desk & {management?:ReactNode}){
  const {state:s,go}=p
  const [selected,setSelected]=useState(0),[all,setAll]=useState(false)
  const t=useMemo(()=>tasks(s),[s]), {ix}=t
  const records=useMemo(()=>fileIndex(s).records.filter(isVisible),[s])
  const contacts=s.customers.filter(c=>c.kind==='customer'&&!c.archived)
  const openBalance=total(t.payments,x=>x.bill.outstanding)
  const queue:Task[][]=[
   [...t.review.map(c=>({title:c.title,context:ix.customerName(c.customer_id)+' · '+c.number+' · '+invoiceText(c.amount),tag:'待审批',tone:'amber' as Tone,icon:FileSignature,
      doIt:()=>go('contracts',c.id,ix.isBoss?'review':''),cta:ix.isBoss?'审批':'查看'})),
    ...t.sign.map(c=>({title:c.title,context:ix.customerName(c.customer_id)+' · '+c.number+' · '+invoiceText(c.amount),tag:'待签约',tone:'blue' as Tone,icon:BadgeCheck,doIt:()=>go('contracts',c.id,'sign'),cta:'签约'}))],
   [...t.commitments.map(x=>({title:x.title,context:ix.customerName(x.customer_id)+' · '+ix.userName(x.owner_id)+' · '+x.due_date,
      ...due(x.due_date),icon:CalendarClock,doIt:()=>x.project_id?go('projects',x.project_id):x.opportunity_id?go('opportunities',x.opportunity_id):go('customers',x.customer_id),
      cta:'办理',date:x.due_date})),
    ...t.follow.map(o=>({title:o.title,context:ix.customerName(o.customer_id)+' · '+o.next_date+' 跟进',...due(o.next_date),icon:CalendarClock,doIt:()=>go('opportunities',o.id,'followup'),cta:'跟进',date:o.next_date})),
    ...t.standalone.map(f=>({title:ix.customerName(f.customer_id),context:f.body,...due(f.next_date),icon:CalendarClock,doIt:()=>go('customers',f.customer_id),cta:'查看',date:f.next_date}))].sort((a,b)=>a.date.localeCompare(b.date)),
   t.payments.map(({project:a,bill})=>({title:a.title,context:'净回款 '+invoiceText(bill.net)+' · 合同 '+invoiceText(bill.amount),tag:'待收 '+invoiceText(bill.outstanding),tone:'amber',icon:CircleDollarSign,doIt:()=>go('projects',a.id,ix.manage?'payment':''),cta:ix.manage?'登记':'查看'})),
   [...t.delivery.map(d=>({title:d.title,context:ix.project(d.project_id)?.title+' · '+(d.to_email||'未填收件人'),...(d.status==='failed'?{tag:'发送失败',tone:'red' as Tone}:due(d.due_date)),icon:MailCheck,doIt:()=>go('deliveries',d.id),cta:'查看'})),
    ...t.unplanned.map(a=>({title:a.title,context:ix.customerName(a.customer_id)+' · 暂无交付记录',tag:'待安排',tone:'gray' as Tone,icon:Box,doIt:()=>go('projects',a.id,ix.manage?'delivery':''),cta:ix.manage?'安排':'查看'}))],
  ]
  const tabNames=['审批与签约','待跟进','待回款','待交付']
  const choose=(key:number)=>{setSelected(key);setAll(false)}
  const day=new Date(),fmt=new Intl.DateTimeFormat('zh-CN',{month:'long',day:'numeric',weekday:'long',timeZone:'Asia/Shanghai'})
  const sample=records.find(r=>r.sent.length&&r.sent[0].version.id!==r.latest.id)
  const unread=s.shares.filter(x=>x.user_id===s.user.id&&!x.read_at)
  const metrics=[
    {label:'客户总数',n:<>{contacts.length}<small>家</small></>,icon:UsersRound,tone:'purple',meta:s.user.role==='sales'?'本人及授权客户':'不含竞争对手',action:()=>go('customers')},
    {label:'在办项目',n:<>{t.activeProjects.length}<small>个</small></>,icon:FolderKanban,tone:'blue',meta:t.projects.length+' 个项目已建档',action:()=>go('projects')},
    {label:'待回款金额',n:amount(openBalance),icon:Wallet,tone:'green',meta:t.payments.length+' 个项目有待收款',title:money(openBalance),action:()=>choose(2)},
    {label:'待交付',n:<>{t.delivery.length}<small>批</small></>,icon:Box,tone:'amber',meta:t.unplanned.length?t.unplanned.length+' 个项目未建批次':'按待发送批次统计',action:()=>choose(3)}
  ]
  const metricsTitle=<div className="nx-home-sub"><span>{fmt.format(day)}</span><i/> {s.user.name}，{queue.flat().length?'有 '+queue.flat().length+' 项业务待处理':'当前业务已处理完毕'}</div>
  const recents=[...s.followups.filter(f=>!f.archived&&ix.customerOpen(f.customer_id)).map(f=>({id:f.id,dt:f.created_at,title:ix.userName(f.user_id)+' 跟进了 '+ix.customerName(f.customer_id),copy:f.body,icon:CalendarClock,color:'purple',open:()=>go(f.opportunity_id?'opportunities':'customers',f.opportunity_id||f.customer_id)})),
    ...s.entries.filter(e=>!e.archived&&ix.projectOpen(e.project_id)).map(e=>({id:e.id,dt:e.created_at,title:ix.customerName(e.customer_id)+' · '+({payment:'回款',refund:'退款',invoice:'开票'})[e.kind]+' '+invoiceText(e.amount),copy:e.note||e.number||ix.project(e.project_id)?.title,icon:ReceiptText,color:'green',open:()=>go('entries',e.id)})),
    ...s.deliveries.filter(d=>!d.archived&&ix.projectOpen(d.project_id)).map(d=>({id:d.id,dt:d.sent_at||d.created_at,title:ix.userName(d.user_id)+(d.status==='sent'?' 留档了交付邮件':' 创建了交付草稿'),copy:d.title,icon:Send,color:'blue',open:()=>go('deliveries',d.id)})),
    ...s.contracts.filter(c=>ix.contractOpen(c)&&c.reviewed_at).map(c=>({id:c.id,dt:c.reviewed_at,title:ix.userName(c.reviewer_id)+' 审批了合同 '+c.number,copy:c.title,icon:BadgeCheck,color:'amber',open:()=>go('contracts',c.id)})),
    ...s.shares.filter(x=>x.user_id===s.user.id).map(x=>({id:x.id,dt:x.created_at,title:ix.userName(x.sender_id)+' 发来 '+(ix.version(x.version_id)?.name||'一份文件'),copy:x.message||'查看内部传阅',icon:Send,color:'blue',open:()=>go('shares',x.id)}))
  ].sort((a,b)=>b.dt.localeCompare(a.dt))
  return <div className="nx-home">
    {p.management}
    {p.management?<div className="mg-tools rs-insights panel">
      <button onClick={()=>go('radar')}><span className="rs-inline-icon"><Radar size={20}/></span>
        <div><b>机会匹配</b><span>{s.radar.pending?s.radar.pending+' 条客户匹配待核对':'查看标讯、政策和科研成果'}</span></div>
        <ChevronRight size={16}/></button>
      <button onClick={()=>go('survey')}><ScanText size={19}/>导入调研表</button>
      <button onClick={()=>go('customers','','new')}><Plus size={19}/>新建客户</button>
      <button onClick={()=>p.add()}><UploadCloud size={19}/>上传文件</button>
    </div>:<>
    <PageTitle title="工作台" subtitle={metricsTitle}>
      <Button icon={ScanText} onClick={()=>go('survey')}>导入调研表</Button>
      <Button icon={Plus} onClick={()=>go('customers','','new')}>新建客户</Button>
      <Button icon={UploadCloud} variant="primary" onClick={()=>p.add()}>上传文件</Button>
    </PageTitle>
    <div className="nx-metrics">{metrics.map(({icon:Icon,...m})=><button key={m.label} className="panel nx-metric" onClick={m.action} title={m.title||m.label}>
      <div className="nx-metric-top"><span className={'nx-tile nx-'+m.tone}><Icon size={20}/></span>{m.label}<ArrowUpRight size={16}/></div>
      <strong>{m.n}</strong><div className="nx-small">{m.meta}</div>
    </button>)}</div>
    <section className="panel rs-insights">
      <button onClick={()=>go('radar')}><span className="rs-inline-icon"><Radar size={21}/></span>
        <div><b>{s.radar.pending?s.radar.pending+' 条客户匹配待核对':'查看机会匹配'}</b>
          <span>{s.radar.resources?s.radar.resources+' 份资料涉及 '+Object.keys(s.radar.customers).length+' 家客户':'从客户需求查找标讯、政策和科研成果'}</span></div>
        <ChevronRight size={17}/></button>
      <button onClick={()=>go('opportunities')}><div className="rs-funnel">{(['lead','contact','won'] as const).map((stage,i)=><div key={stage}><b>{s.opportunities.filter(o=>!o.archived&&ix.customerOpen(o.customer_id)&&(stage==='contact'?['contact','proposal','negotiation'].includes(o.stage):o.stage===stage)).length}</b><span>{['初步线索','在谈商机','已签约商机'][i]}</span></div>)}</div><ChevronRight size={17}/></button>
      <button onClick={()=>go('timeline')}><CalendarRange size={20}/><div><b>业务时间轴</b><span>按月回看项目与交付</span></div><ChevronRight size={17}/></button>
    </section>
    </>}
    <div className="nx-home-cols"><div className="nx-home-left">
      <section className="panel nx-tasks">
        <RowHead title="业务待办"><button className="nx-link" onClick={()=>go((['contracts','opportunities','entries','deliveries'] as const)[selected])}>进入{['合同','商机','台账','交付'][selected]}<ChevronRight size={15}/></button></RowHead>
        <div className="nx-home-tabs">{tabNames.map((name,i)=>
          <button className={selected===i?'chosen':''} key={name} onClick={()=>choose(i)}>{name}<em>{queue[i].length}</em></button>)}</div>
        {queue[selected].length===0?<Empty icon={Check} title={'暂无'+tabNames[selected]+'事项'} description="业务进展会自动更新到这里"/>:<div className="nx-home-list">
          {queue[selected].slice(0,all?Infinity:4).map(({icon:Icon,...it},i)=><button key={i} className="nx-task" onClick={it.doIt}>
            <span className={'nx-task-icon nx-'+(['purple','blue','green','amber'][selected])}><Icon size={17}/></span>
            <div className="nx-grow"><div className="nx-ell"><b>{it.title}</b></div><p className="nx-ell">{it.context}</p></div>
            <Badge tone={it.tone}>{it.tag}</Badge>
            <span className="nx-task-do">{it.cta}<ChevronRight size={14}/></span>
          </button>)}
          {queue[selected].length>4&&<button className="nx-show-all" onClick={()=>setAll(v=>!v)}>{all?'收起':'展开全部 '+queue[selected].length+' 项'}</button>}
        </div>}
      </section>
      <section className="panel nx-latest">
        <RowHead title="最近更新的文件" onMore={()=>go('files')}/>
        {records.length?<div className="nx-home-list">{records.slice(0,5).map(({doc,latest:v,customer})=><button key={doc.id} className="nx-task" onClick={()=>p.openFile(v.id)}>
          <FileStamp name={v.name} size={35}/><div className="nx-grow"><div className="nx-ell"><b>{v.name}</b></div>
            <p className="nx-ell">{customer?.name} · {ix.userName(v.user_id)}</p></div>
          <Badge tone="gray">V{v.version}</Badge><time>{smartTime(v.created_at)}</time>
        </button>)}</div>:<Empty title="还没有业务文件" action={<Button variant="soft" icon={FilePlus2} onClick={()=>p.add()}>上传第一份</Button>}/>}
      </section>
    </div>
    <div className="nx-home-right">
      <section className="nx-check-hero">
        <div className="nx-home-art" aria-hidden="true">
          <svg width="155" height="130" viewBox="0 0 155 130" fill="none">
            <defs><linearGradient id="paper" x1="40" y1="19" x2="103" y2="98" gradientUnits="userSpaceOnUse"><stop stopColor="white"/><stop offset="1" stopColor="#dcddff"/></linearGradient><linearGradient id="seal" x1="104" y1="49" x2="124" y2="104" gradientUnits="userSpaceOnUse"><stop stopColor="#90f0e5"/><stop offset="1" stopColor="#2cb7aa"/></linearGradient></defs>
            <g transform="rotate(-12,77,62)">
              <rect x="36" y="20" width="64" height="83" rx="10" stroke="white" strokeOpacity=".55" fill="#aaa9ff"/>
              <rect x="46" y="13" width="64" height="83" rx="10" fill="url(#paper)" stroke="#fff" strokeWidth="1.6"/>
              <path d="M59 31H75" stroke="#6766d7" strokeWidth="5.5" strokeLinecap="round"/>
              <path d="M59 46H94M59 56H88M59 66H77" stroke="#b4b7e8" strokeWidth="4" strokeLinecap="round"/>
            </g>
            <path d="M105 56c6 5 11 8 21 9v15c0 14-7 22-21 29-14-7-21-15-21-29V65c10-1 15-4 21-9Z" fill="url(#seal)" stroke="white" strokeWidth="2.5" strokeLinejoin="round"/>
            <path d="m96 81 6 6 12-13" stroke="white" strokeWidth="4" strokeLinecap="round" strokeLinejoin="round"/>
            <path d="M18 22v14m-7-7h14m106-10v10m-5-5h10M38 108v9m-4.5-4.5h9" stroke="#fff" strokeWidth="2" strokeLinecap="round" opacity=".82"/>
          </svg>
        </div>
        <div className="nx-kicker"><ShieldCheck size={17}/> 版本追溯</div>
        <h2>核验手里的文件</h2>
        <p>查出它是哪一版，曾发给谁。</p>
        <FileDrop className="nx-home-drop" pick={files=>p.check(files[0])} aria="选择待核验文件">
          <ScanLine size={20}/><span>拖入文件或点击核验</span><ArrowUpRight size={16}/>
        </FileDrop>
        <div className="nx-home-local"><Check size={13}/> 浏览器本地计算指纹，原件不上传</div>
      </section>
      {sample&&<section className="nx-trace-box panel">
        <div className="nx-row"><FileStamp name={sample.latest.name} size={36}/><div className="nx-grow"><div className="nx-ell"><b>{sample.latest.name}</b></div><div className="nx-small nx-ell">{sample.customer?.name} · {shortDate(sample.sent[0].item.sent_at)}</div></div>
          <Badge tone="amber">版本有差异</Badge>
        </div>
        <div className="nx-trace-status"><span><MailCheck size={15}/> 留档 <b>V{sample.sent[0].version.version}</b></span><i/><span><Layers3 size={15}/> 最新 <b>V{sample.latest.version}</b></span>
          <button className="nx-link" onClick={()=>p.openFile(sample.latest.id,'diff',sample.sent[0].version.id)}>对比 <ChevronRight size={14}/></button></div>
      </section>}
      <section className="panel nx-events">
        <RowHead title="业务动态">{unread.length>0?<button className="nx-link" onClick={()=>go('shares')}>{unread.length} 份未读<ChevronRight size={14}/></button>:<History size={18} color="#8992ab"/>}</RowHead>
        <div className="nx-activities">{recents.slice(0,5).map(({icon:Icon,...a})=><button onClick={a.open} key={a.id}>
          <span className={'nx-event-icon nx-'+a.color}><Icon size={14}/></span>
          <div className="nx-grow"><div className="nx-ell"><b>{a.title}</b></div><div className="nx-ell">{a.copy}</div><time>{smartTime(a.dt)}</time></div>
        </button>)}</div>
        {!recents.length&&<Empty title="暂无新动态"/>}
      </section>
    </div>
    </div>
  </div>
}
