import {useState,type ReactNode} from 'react'
import {ChevronRight} from 'lucide-react'
import {Badge,Button,Drawer,Empty,money,shortDate} from '../ui'
import type {Desk} from '../App'
import type {Contract,Entry,Opportunity} from '../types'
import {stageLabels,projectLabels,deliveryLabels} from '../business/labels'
import {evaluate,lastMonths,ranges,type Portfolio,type Result,type Work,type Reminder} from './operating'
import {urgencyLabel,windowText,rate} from './format'

export type Focus=
  | {kind:'cohort'|'lateCash'}
  | {kind:'created'|'conversion'|'signed'|'cash'|'rules'|'approvals'|'signing'|'projects'|'active'|'unpaid'|'deliveries'|'alerts'|'stages'}
  | {kind:'follow';filter?:'near'|'late'|'today'|'plan'}
  | {kind:'month'|'segment'|'project'|'reminder';id:string}
type Props={p:Desk;focus:Focus;data:Portfolio;period:ReturnType<typeof ranges>;rows:Result;prev?:Result;select:(k:Focus)=>void;close:()=>void}
type Line={id:string;title:string;meta:string;value:string;open:()=>void;owner?:string}
function List({lines,byOwner=false}:{lines:Line[];byOwner?:boolean}){
  const [q,search]=useState(''),[owner,set]=useState(''),[limit,more]=useState(40)
  const people=[...new Set(lines.map(x=>x.owner).filter(Boolean))]
  const selected=people.includes(owner)?owner:''
  const result=lines.filter(x=>(!selected||selected===x.owner)&&[x.title,x.meta,x.value].some(f=>f.toLowerCase().includes(q.trim().toLowerCase())))
  return <>
    {(lines.length>6||q||byOwner&&people.length>1)&&<div className="mg-find">
      <input type="search" className="control" placeholder="搜索名称、负责人或编号" aria-label="搜索经营明细" value={q} onChange={e=>{search(e.target.value);more(40)}}/>
      {byOwner&&people.length>1&&<select className="control" aria-label="按客户负责人筛选" value={selected} onChange={e=>{set(e.target.value);more(40)}}>
        <option value="">全部负责人</option>{people.map(u=><option key={u}>{u}</option>)}</select>}
    </div>}
    {(q||selected)&&<div className="mg-muted">找到 {result.length} 条 <button className="nx-link" onClick={()=>{search('');set('')}}>清除筛选</button></div>}
    {result.slice(0,limit).map(x=><button key={x.id} className="mg-detail-line" onClick={x.open}>
      <span><b>{x.title}</b><small>{x.meta}</small></span><b>{x.value}</b><ChevronRight size={15}/></button>)}
    {result.length>limit&&<button className="mg-tail" onClick={()=>more(limit+40)}>继续查看 · 还有 {result.length-limit} 条</button>}
    {!result.length&&<Empty title={q||selected?'没有符合筛选条件的记录':'暂无相关记录'}/>}
  </>
}
function Rules(){
  const defs=[
    ['经营统计时段','按北京时间的自然日统计。近 30 天含今天，对比再往前的 30 天。本月与今年对比上月、上年同期，日期超出时取该月最后一天。差值均为本期减对照期。'],
    ['综合签约率','统计本期新建线索与商机中截至今天已签约的占比，含已失单。同一商机签多份合同只计一次。'],
    ['线索转化','单独跟踪从线索开始的同一批业务。转为商机的比例以这批线索为分母，签约比例以其中已转为商机的数量为分母。来源不详的历史商机不补算。'],
    ['分期逾期','先计算指定分期的净额，未指定部分从最早到期的一期起估算。约定日期早于今天、仍未覆盖的差额计入逾期。'],
    ['签约与净回款','签约金额按合同签约日统计，净回款按台账业务日，回款减退款，不含发票。待回款逐项目计算正余额，超收不抵扣其他项目。没有付款期限的数据不判作逾期。'],
    ['当前进展','项目、客户跟进、审批和商机分布显示当前在用数据，不受上方统计时段影响。归档的记录和失效上级不参与统计。近六个月图按自然月汇总。'],
    ['异常项目','项目或任务逾期、暂停、交付逾期或发送失败、退回待补件、分期逾期都会提示。多个问题只计一个项目。已验收项目仍会提示过期未收的分期。'],
    ['逾期跟进','未签约且未失单的商机，约定日期已过且自约定日起无新增跟进记录时列为逾期。已记录但没有新日期的商机列为待排期。独立客户跟进取该客户最新一条独立记录的计划。'],
    ['负责人','独立任务按指定执行人和截止日判断，直到办理或取消。普通跟进按客户负责人提醒。新写一条沟通记录不会消除独立任务。']
  ]
  return <div className="mg-defs">{defs.map(([h,c])=><section key={h}><h3>{h}</h3><p>{c}</p></section>)}</div>
}
export function Details({p,focus:f,data,period,rows,prev,select,close}:Props){
  const {ix}=data
  const jump:Desk['go']=(...args)=>{close();p.go(...args)}
  function panel(title:string,subtitle:string,body:ReactNode,footer?:ReactNode){
    const key=f.kind+('id' in f?f.id:'')
    return <Drawer key={key} title={title} subtitle={subtitle} width={600} className="mg-drawer" onClose={close} footer={footer}>{body}</Drawer>
  }
  const missing=()=>panel('记录已更新','',<Empty title="当前记录已不在此列表" action={<Button onClick={close}>返回经营总览</Button>}/>)
  const summary=(value:string,explain:string)=> <div className="mg-note"><b>{value}</b><p>{explain}</p></div>
  const owner=(cid:string)=>ix.user(ix.customer(cid)?.owner_id||'')?.name||'未分配'
  const deal=(o:Opportunity):Line=>({id:o.id,title:o.title,owner:owner(o.customer_id),
    meta:ix.customerName(o.customer_id)+' · '+owner(o.customer_id)+' · '+shortDate(o.created_at)+' 创建',value:stageLabels[o.stage],
    open:()=>jump('opportunities',o.id)})
  const contract=(c:Contract):Line=>({id:c.id,title:c.title,owner:owner(c.customer_id),
    meta:c.number+' · '+owner(c.customer_id)+' · '+(c.signed_date||ix.customerName(c.customer_id)),value:money(c.amount),
    open:()=>jump('contracts',c.id,c.status==='pending'?'review':'')})
  const payment=(e:Entry):Line=>({id:e.id,title:ix.project(e.project_id)?.title||ix.customerName(e.customer_id),
    meta:e.date+' · '+(e.kind==='refund'?'退款':'回款')+' · '+(e.number||e.note||'未填单号'),value:(e.kind==='refund'?'−':'')+money(e.amount),
    open:()=>jump('entries',e.id)})
  const work=(w:Work):Line=>({id:w.project.id,title:w.project.title,owner:w.owner,
    meta:w.owner+' · '+w.customer+' · '+(w.batches.length?'已发 '+w.sent+'/'+w.batches.length+' 批':'未建批次')+' · '+projectLabels[w.project.status],
    value:f.kind==='unpaid'?money(w.bill.outstanding):w.notice,open:()=>select({kind:'project',id:w.project.id})})
  const task=(r:Reminder):Line=>({id:r.id,title:r.title,owner:r.owner,meta:r.owner+' · '+(r.last?'最近记录 '+r.lastDay:'暂无跟进记录')+(r.due&&!r.stale?' · 原定 '+r.due:''),
    value:urgencyLabel(r,data.asOf),open:()=>select({kind:'reminder',id:r.id})})
  const all=(lines:Line[],byOwner=true)=><List lines={lines} byOwner={byOwner}/>
  const toDeals=<Button onClick={()=>jump('opportunities')}>打开商机跟进</Button>
  const toProjects=<Button onClick={()=>jump('projects')}>打开项目管理</Button>
  const phrase=(stat:Result)=>f.kind==='conversion'?rate(stat.conversion)+' · '+stat.wins.length+'/'+stat.deals.length+' 签约':
    f.kind==='created'?stat.deals.length+' 个新建商机':f.kind==='signed'?money(stat.turnover)+' · '+stat.signed.length+' 份合同':
    money(stat.net)+' · '+stat.cash.length+' 笔流水'
  const compare=prev&&period.prior?<div className="mg-versus">{period.label} · {windowText(period.prior)}<b>{phrase(prev)}</b></div>:null
  switch(f.kind){
    case 'rules':return panel('统计口径','当前账号可见且在用的业务记录',<Rules/>)
    case 'cohort':return panel('从线索到签约',windowText(period.now),<>
      {summary(rows.leads.length+' 条线索 → '+rows.qualified.length+' 个商机 → '+rows.qualifiedWins.length+' 个签约',
        '线索转商机 '+rate(rows.qualificationRate)+'，这些商机中签约 '+rate(rows.qualifiedWinRate)+'。仅跟踪从线索开始的同一批业务。')}
      {all(rows.leads.map(o=>({...deal(o),meta:ix.customerName(o.customer_id)+' · '+owner(o.customer_id)+' · '+
        (data.paths.get(o.id)?.qualified_at?shortDate(data.paths.get(o.id)!.qualified_at)+' 转商机':'未转商机')})))}
    </>,toDeals)
    case 'created':
    case 'conversion':return panel(f.kind==='created'?'新增线索与商机':'综合签约明细',windowText(period.now),<>
      {summary(phrase(rows),f.kind==='created'?'按商机创建日统计，含各阶段。':'本期新建、截至今天已签约的商机数 ÷ 本期新建商机总数。含线索与已失单，按商机去重。两期的跟进时长不同。')}
      {compare}{all([...rows.deals].sort((a,b)=>Number(b.stage==='won')-Number(a.stage==='won')).map(deal))}
    </>,toDeals)
    case 'signed':return panel('签约金额',windowText(period.now),<>
      {summary(phrase(rows),'按签约日汇总已签约合同，同一商机的多份合同分别计算。')}{compare}{all(rows.signed.map(contract))}
    </>,<Button onClick={()=>jump('contracts')}>打开合同审批</Button>)
    case 'cash':return panel('净回款',windowText(period.now),<>
      {summary(phrase(rows),'回款 '+money(rows.paid)+' − 退款 '+money(rows.refunds)+'。按台账业务日汇总，不含发票。')}{compare}{all(rows.cash.map(payment),false)}
    </>,<Button onClick={()=>jump('entries')}>打开票款台账</Button>)
    case 'approvals':
    case 'signing':return panel(f.kind==='approvals'?'待审批合同':'待签约合同','查看合同原文和审批进度',all((f.kind==='approvals'?data.approvals:data.signing).map(contract)))
    case 'lateCash':return panel('逾期回款','截至 '+data.asOf,<>
      {summary(money(data.lateCash),'优先采用指定分期，未指定的净回款按到期顺序估算。未排期部分不计逾期。')}
      {all(data.projects.flatMap(w=>w.schedule.rows.filter(row=>row.status==='overdue').map(({plan,left})=>({
        id:plan.id,title:w.project.title+' · '+plan.title,owner:ix.userName(plan.owner_id),
        meta:ix.userName(plan.owner_id)+' · '+plan.due_date+' 到期',value:money(left),open:()=>jump('projects',w.project.id,'entries')
      }))))}
    </>,toProjects)
    case 'unpaid':return panel('待回款项目','截至 '+data.asOf,<>
      {summary(money(data.unpaid),'逐项目计算合同金额减净回款，只合计正余额。未收齐的金额不一定逾期。')}{all(data.due.map(work))}
    </>,toProjects)
    case 'projects':
    case 'alerts':
    case 'active':return panel(f.kind==='active'?'在办项目':f.kind==='alerts'?'异常项目':'全部项目','按异常和计划日排序 · 点击项目查看依据',
      all((f.kind==='active'?data.projects.filter(w=>w.project.status==='active'):f.kind==='alerts'?data.alerts:data.projects).map(work)),toProjects)
    case 'deliveries':return panel('待交付批次','未发出且未归档的批次',all(data.projects.flatMap(w=>w.pending.map(d=>({
      id:d.id,title:d.title,meta:w.project.title+' · '+w.owner+' · '+(d.due_date||'未排期'),owner:w.owner,
      value:deliveryLabels[d.status],open:()=>jump('deliveries',d.id)
    })))),<Button onClick={()=>jump('deliveries')}>打开交付记录</Button>)
    case 'follow':{
      const filter=f.filter||'near'
      const list=data.reminders.filter(r=>filter==='near'||r.status===({late:'overdue',today:'today',plan:'unscheduled'} as const)[filter])
      return panel(({near:'跟进提醒',late:'逾期跟进',today:'今天跟进',plan:'待排期'})[filter],
        '已指派任务显示执行人，普通跟进显示客户负责人。',all(list.map(task)),toDeals)
    }
    case 'segment':
    case 'stages':{
      const match=f.kind==='segment'?data.segments.find(s=>s.key===f.id):undefined
      return panel(match?.label||'当前商机分布','按商机当前阶段统计，含所有创建时段。',all((match?.rows||data.opportunities).map(deal)),toDeals)
    }
    case 'month':{
      const periodMonth=lastMonths(data).find(m=>m.start===f.id)
      if(!periodMonth)return missing()
      const month=evaluate(data,periodMonth)
      return panel(f.id.slice(0,7)+' 签约与回款','合同和流水分开统计',<>
        {summary('签约 '+money(month.turnover),month.signed.length+' 份已签约合同')}{all(month.signed.map(contract))}
        {summary('净回款 '+money(month.net),'回款 '+money(month.paid)+' · 退款 '+money(month.refunds))}{all(month.cash.map(payment),false)}
      </>)
    }
    case 'project':{
      const w=data.projects.find(x=>x.project.id===f.id)
      if(!w)return missing()
      const {project:a,bill,batches}=w
      return panel(a.title,w.customer+' · 客户负责人 '+w.owner,<>
        {summary(w.reasons.length?'需关注 '+w.reasons.length+' 项':projectLabels[a.status],'计划完成 '+(a.due_date||'未设置')+' · '+(a.notes||'未填写项目说明'))}
        {w.reasons.map(r=><div key={r.kind} className="mg-problem"><Badge tone="red">{r.label}</Badge>
          <span>{[r.owner,r.title||r.batch?.title,r.date&&'原定 '+r.date].filter(Boolean).join(' · ')}</span></div>)}
        <div className="mg-balance">
          <span>合同金额<b>{money(bill.amount)}</b></span><span>净回款<b>{money(bill.net)}</b></span>
          <span>{bill.outstanding<0?'超收金额':'待回款'}<b>{money(Math.abs(bill.outstanding))}</b></span>
        </div>
        {w.schedule.overdue>0&&<Button onClick={()=>jump('projects',a.id,'entries')}>查看分期 · 逾期 {money(w.schedule.overdue)}</Button>}
        {w.review&&<section className="mg-log"><h3>{{accepted:'验收通过',returned:'验收退回',reopened:'重新开启'}[w.review.outcome]} · {w.review.date}</h3>
          <p>{w.review.contact} {w.review.note}</p>
          {w.review.version_id&&<Button onClick={()=>{close();p.openFile(w.review!.version_id)}}>查看凭证原件</Button>}</section>}
        {!!w.tasks.length&&all(w.tasks.map(t=>({id:t.id,title:t.title,meta:ix.userName(t.owner_id)+' 负责',value:t.due_date,open:()=>jump('projects',a.id)})),false)}
        <h3>交付记录 · 已发 {w.sent} / {batches.length} 批</h3>
        <p className="mg-muted">已发以系统发件记录为准，签收另行核对。{batches.some(b=>b.status==='sent'&&b.mode==='local')?'包含本地模拟发件。':''}</p>
        {all(batches.map(d=>({id:d.id,title:d.title,meta:d.status==='sent'?'发出 '+shortDate(d.sent_at):'原定 '+(d.due_date||'未排期'),
          value:deliveryLabels[d.status],open:()=>jump('deliveries',d.id)})),false)}
      </>,<><Button onClick={()=>jump('timeline',a.id)}>业务时间轴</Button>
        <Button variant="primary" onClick={()=>jump('projects',a.id)}>查看项目</Button></>)
    }
    case 'reminder':{
      const r=data.reminders.find(x=>x.id===f.id)
      if(!r)return missing()
      if(r.task){
        const task=r.task
        return panel(task.title,ix.customerName(r.customerId)+' · 执行人 '+r.owner,<>
          {summary(urgencyLabel(r,data.asOf),task.due_date+' 到期 · 由 '+ix.userName(task.created_by)+' 指派，尚未办理。')}
          <p>客户负责人 · {owner(r.customerId)}</p>
          {task.project_id&&<p>项目 · {ix.project(task.project_id)?.title}</p>}
          {r.opportunity&&<p>商机 · {r.opportunity.title}</p>}
        </>,<Button variant="primary" onClick={()=>task.project_id?jump('projects',task.project_id):
          task.opportunity_id?jump('opportunities',task.opportunity_id):jump('customers',task.customer_id)}>查看任务</Button>)
      }
      return panel(r.title,ix.customerName(r.customerId)+' · 客户负责人 '+r.owner,<>
        {summary(urgencyLabel(r,data.asOf),r.stale?'原定 '+r.due+'，此后已有跟进记录，尚未更新下次跟进日。':
          r.status==='overdue'?'原定 '+r.due+' 跟进，从约定日到今天暂无新增跟进记录。':r.due?'原定 '+r.due+' 跟进。':'未设置下一次跟进日期。')}
        <section className="mg-log"><h3>最近一次登记</h3>{r.last?<><p>{r.lastDay} · {r.lastBy}</p><div>{r.last.body}</div></>:<p>暂无跟进记录</p>}</section>
        {r.opportunity&&<p className="mg-muted">当前阶段 · {stageLabels[r.opportunity.stage]}　预计金额 · {money(r.opportunity.amount)}</p>}
      </>,<><Button onClick={()=>jump('customers',r.customerId)}>客户档案</Button>
        {r.opportunity&&<Button variant="primary" onClick={()=>jump('opportunities',r.opportunity!.id)}>查看商机</Button>}</>)
    }
  }
}
