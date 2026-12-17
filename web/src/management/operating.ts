import type {Contract, Delivery, Entry, Followup, Opportunity, Project, State,WorkTask} from '../types'
import {appointment,collectionSchedule,openTasks} from '../business/workflow'
import {active, balance, group, indexState, total} from '../business/model'
import {shortDate} from '../ui'

export type Period='rolling'|'month'|'year'|'all'
export const periods:Record<Period,string>={rolling:'近30天',month:'本月',year:'今年',all:'全部'}
export type Window={start:string;end:string}
const day=86_400_000
const iso=(millis:number)=>new Date(millis).toISOString().slice(0,10)
const back=(d:string,n:number)=>iso(Date.parse(d)-n*day)
export const daysSince=(d:string,reference:string)=>Math.round((Date.parse(reference)-Date.parse(d))/day)
function cap(year:number,month:number,dd:number){
  const last=new Date(Date.UTC(year,month+1,0)).getUTCDate()
  return iso(Date.UTC(year,month,Math.min(dd,last)))
}
export function ranges(when:string,period:Period):{now:Window;prior?:Window;label:string}{
  const [y,m,d]=when.split('-').map(Number)
  if(period==='all')return {now:{start:'',end:when},label:''}
  if(period==='month')return {
    now:{start:cap(y,m-1,1),end:when},prior:{start:cap(y,m-2,1),end:cap(y,m-2,d)},label:'上月同期',
  }
  if(period==='year')return {
    now:{start:cap(y,0,1),end:when},prior:{start:cap(y-1,0,1),end:cap(y-1,m-1,d)},label:'上年同期',
  }
  return {now:{start:back(when,29),end:when},prior:{start:back(when,59),end:back(when,30)},label:'前30天'}
}
const inPeriod=(date:string,w:Window)=>!!date&&date>=w.start&&date<=w.end
const byDay=(a:{date:string},b:{date:string})=>b.date.localeCompare(a.date)
const earlier=<T extends {due_date:string}>(a:T,b:T)=>(a.due_date||'9999').localeCompare(b.due_date||'9999')
const newest=(a:Followup,b:Followup)=>b.created_at.localeCompare(a.created_at)||b.updated_at.localeCompare(a.updated_at)
const percent=(n:number,d:number)=>d?n*100/d:null
const progress=(o:Opportunity)=>o.stage!=='won'&&o.stage!=='lost'
const amount=(e:Entry)=>e.kind==='refund'?-e.amount:e.amount

export type FollowStatus='overdue'|'today'|'unscheduled'|'later'
export type Reminder={
  id:string;customerId:string;title:string;owner:string;ownerId:string;due:string;status:FollowStatus;
  last?:Followup;lastDay:string;lastBy:string;opportunity?:Opportunity;stale:boolean;task?:WorkTask
}
const urgency:Record<FollowStatus,number>={overdue:0,today:1,unscheduled:2,later:3}
function followList(s:State,ix:ReturnType<typeof indexState>,opportunities:Opportunity[],asOf:string){
  // A customer-level log is not evidence of action on every open opportunity.
  const log=s.followups.filter(f=>active(f)&&ix.customerOpen(f.customer_id)&&shortDate(f.created_at)<=asOf).sort(newest)
  const byDeal=group(log.filter(f=>!!f.opportunity_id),f=>f.opportunity_id)
  const standalone=group(log.filter(f=>!f.opportunity_id),f=>f.customer_id)
  const rows:Reminder[]=[]
  function add(cid:string,due:string,last?:Followup,o?:Opportunity){
    const ownerId=ix.customer(cid)?.owner_id||''
    const lastDay=last?shortDate(last.created_at):''
    // The legacy API retains next_date when the new note omits a next appointment.
    // A note registered at or after that date counts as evidence, not a missed follow-up.
    const stale=!!(o&&due&&!appointment(o,last))
    const status=!due||stale?'unscheduled':due<asOf?'overdue':due===asOf?'today':'later'
    rows.push({id:o?'o-'+o.id:'c-'+cid,customerId:cid,title:o?.title||ix.customerName(cid),
      owner:ix.user(ownerId)?.name||'未分配',ownerId,due,status,last,lastDay,
      lastBy:last?ix.userName(last.user_id):'',opportunity:o,stale})
  }
  const manual=openTasks(s.work_tasks||[]).filter(t=>ix.customerOpen(t.customer_id)&&
    (!t.project_id||ix.projectOpen(t.project_id))&&(!t.opportunity_id||ix.opportunityOpen(t.opportunity_id)))
  const covered=new Set<string>()
  for(const task of manual){
    const {customer_id:cid,owner_id:ownerId,due_date:due}=task
    const opportunity=ix.opportunity(task.opportunity_id)
    const last=task.project_id?undefined:opportunity?byDeal(opportunity.id)[0]:standalone(cid)[0]
    if(!task.project_id)covered.add(opportunity?'o-'+opportunity.id:'c-'+cid)
    rows.push({id:'t-'+task.id,title:task.title,customerId:cid,ownerId,owner:ix.userName(ownerId),due,
      status:due<asOf?'overdue':due===asOf?'today':'later',stale:false,task,opportunity,
      last,lastDay:last?shortDate(last.created_at):'',lastBy:last?ix.userName(last.user_id):''})
  }
  for(const o of opportunities.filter(progress)){
    const last=byDeal(o.id).find(f=>f.customer_id===o.customer_id)
    if(covered.has('o-'+o.id)&&(!appointment(o,last)||manual.some(t=>t.opportunity_id===o.id&&t.due_date===o.next_date)))continue
    add(o.customer_id,o.next_date,last,o)
  }
  for(const c of s.customers){
    if(!active(c)||c.kind!=='customer')continue
    const last=standalone(c.id)[0]
    if(last?.next_date&&!manual.some(t=>!t.project_id&&!t.opportunity_id&&t.customer_id===c.id&&t.due_date===last.next_date))
      add(c.id,last.next_date,last)
  }
  return rows.sort((a,b)=>urgency[a.status]-urgency[b.status]||
    (a.status==='unscheduled'?a.lastDay.localeCompare(b.lastDay):a.due.localeCompare(b.due))||a.id.localeCompare(b.id))
}

export type Reason={kind:'failed'|'paused'|'projectLate'|'deliveryLate'|'collectionLate'|'taskLate'|'supplement';
  label:string;date:string;batch?:Delivery;owner?:string;title?:string}
function track(project:Project,contract:Contract,entries:Entry[],batches:Delivery[],ix:ReturnType<typeof indexState>,asOf:string){
  const pending=batches.filter(d=>d.status!=='sent').sort(earlier)
  const next=pending[0]
  const failed=pending.filter(d=>d.status==='failed')
  const late=pending.filter(d=>d.due_date&&d.due_date<asOf)
  const projectLate=project.status!=='completed'&&project.due_date&&project.due_date<asOf
  const reasons:Reason[]=[]
  const schedule=collectionSchedule(ix.plans(project.id),entries,contract.amount,asOf)
  const tasks=openTasks(ix.workByProject(project.id))
  const returned=tasks.find(t=>t.kind==='supplement')
  const delayed=tasks.filter(t=>t.kind!=='supplement'&&t.due_date<asOf)
  const overduePlan=schedule.rows.find(t=>t.status==='overdue')?.plan
  const review=ix.reviews(project.id)[0]
  if(returned)reasons.push({kind:'supplement',date:returned.due_date,owner:ix.userName(returned.owner_id),
    title:returned.title,label:returned.due_date<asOf?'补件逾期 '+daysSince(returned.due_date,asOf)+' 天':'验收退回待补件'})
  if(delayed.length)reasons.push({kind:'taskLate',date:delayed[0].due_date,owner:ix.userName(delayed[0].owner_id),
    title:delayed[0].title,label:delayed.length+' 项任务逾期'})
  if(overduePlan)reasons.push({kind:'collectionLate',date:overduePlan.due_date,title:overduePlan.title,
    owner:ix.userName(overduePlan.owner_id),label:'回款逾期 '+daysSince(overduePlan.due_date,asOf)+' 天'})
  if(failed.length)reasons.push({kind:'failed',date:failed[0].due_date,label:failed.length+' 批发送失败',batch:failed[0]})
  if(project.status==='paused')reasons.push({kind:'paused',label:'项目已暂停',date:''})
  if(projectLate)reasons.push({kind:'projectLate',label:'项目逾期 '+daysSince(project.due_date,asOf)+' 天',date:project.due_date})
  if(late.length)reasons.push({kind:'deliveryLate',label:'交付逾期 '+daysSince(late[0].due_date,asOf)+' 天',date:late[0].due_date,batch:late[0]})
  const due=[project.status==='completed'?'':project.due_date,next?.due_date,tasks[0]?.due_date,
    schedule.rows.find(r=>r.left)?.plan.due_date].filter(Boolean).sort()[0]||''
  const notice=reasons[0]?.label||
    (project.status==='completed'&&!pending.length?'已完成':next?.due_date===asOf?'今天交付':
     project.due_date===asOf&&project.status!=='completed'?'今天到期':
     next?.due_date?next.due_date.slice(5).replace('-','/')+' 交付':
     pending.length?'交付待排期':review?.outcome==='returned'?'补件后待验收':!batches.length?'未建交付批次':'已发待验收')
  const priority=failed.length?0:project.status==='paused'?1:reasons.length?2:due===asOf?3:
    project.status==='completed'?7:next?.due_date?4:!batches.length?5:6
  const ownerId=ix.customer(project.customer_id)?.owner_id||''
  return {project,contract,ownerId,owner:ix.user(ownerId)?.name||'未分配',
    customer:ix.customerName(project.customer_id),bill:balance(contract.amount,entries),batches,
    pending,sent:batches.length-pending.length,failed,late,reasons,priority,notice,due,tasks,review,schedule}
}
export type Work=ReturnType<typeof track>

// Respect the same active relationships as contract, ledger and project details.
// Apply each date to its own fact. A December payment can belong to an April contract.
export function operating(s:State,asOf:string){
  if(s.user.role!=='boss')throw new Error('仅老板可查看经营总览')
  const ix=indexState(s)
  const customers=s.customers.filter(c=>active(c)&&c.kind==='customer')
  const customerIds=new Set(customers.map(c=>c.id))
  const opportunities=s.opportunities.filter(o=>ix.opportunityOpen(o.id)&&customerIds.has(o.customer_id)&&shortDate(o.created_at)<=asOf)
  const deals=new Set(opportunities.map(o=>o.id))
  const contracts=s.contracts.filter(c=>ix.contractOpen(c)&&deals.has(c.opportunity_id))
  const signed=contracts.filter(c=>c.status==='signed'&&c.signed_date&&c.signed_date<=asOf)
    .sort((a,b)=>b.signed_date.localeCompare(a.signed_date))
  const signedIds=new Set(signed.map(c=>c.id))
  const projectRows=s.projects.filter(p=>ix.projectOpen(p.id)&&signedIds.has(p.contract_id))
  const pids=new Set(projectRows.map(p=>p.id))
  const ledger=s.entries.filter(e=>active(e)&&pids.has(e.project_id)&&!!e.date&&e.date<=asOf).sort(byDay)
  const byProject=group(ledger,e=>e.project_id)
  const cash=ledger.filter(e=>e.kind!=='invoice')
  const projects=projectRows.map(p=>track(p,ix.contract(p.contract_id)!,byProject(p.id),ix.deliveries(p.id).filter(active),ix,asOf))
    .sort((a,b)=>a.priority-b.priority||(a.due||'9999').localeCompare(b.due||'9999')||b.bill.outstanding-a.bill.outstanding)
  const alerts=projects.filter(p=>p.reasons.length)
  const due=projects.filter(p=>p.bill.outstanding>0).sort((a,b)=>b.bill.outstanding-a.bill.outstanding)
  const unpaid=total(due,p=>p.bill.outstanding)
  const lateCash=total(projects,p=>p.schedule.overdue)
  const conflicts=s.entry_conflicts||[]
  const paths=new Map((s.lead_paths||[]).map(l=>[l.id,l]))
  const reminders=followList(s,ix,opportunities,asOf)
  const overdue=reminders.filter(r=>r.status==='overdue')
  const activeCount=projects.filter(x=>x.project.status==='active').length
  const pendingCount=projects.reduce((n,p)=>n+p.pending.length,0)
  const approvals=contracts.filter(c=>c.status==='pending').sort((a,b)=>a.updated_at.localeCompare(b.updated_at))
  const signing=contracts.filter(c=>c.status==='approved')
  const segments=[
    {label:'初步线索',key:'lead',rows:opportunities.filter(o=>o.stage==='lead')},
    {label:'在谈商机',key:'active',rows:opportunities.filter(o=>progress(o)&&o.stage!=='lead')},
    {label:'已签约',key:'won',rows:opportunities.filter(o=>o.stage==='won')},
    {label:'已失单',key:'lost',rows:opportunities.filter(o=>o.stage==='lost')},
  ]
  const result={asOf,ix,customers,opportunities,signed,cash,projects,alerts,due,unpaid,lateCash,conflicts,paths,reminders,overdue,activeCount,
    pendingCount,approvals,signing,segments}
  return result
}
export type Portfolio=ReturnType<typeof operating>
export function evaluate(data:Portfolio,w:Window){
  const deals=data.opportunities.filter(o=>inPeriod(shortDate(o.created_at),w)).sort((a,b)=>b.created_at.localeCompare(a.created_at))
  // Count each deal once, independently of the number of signed contracts.
  const wins=deals.filter(o=>o.stage==='won')
  // Keep new leads and their eventual outcomes in the same cohort. Direct deals
  // and old deals whose origin is unknown must not inflate lead qualification.
  const leads=deals.filter(o=>data.paths.has(o.id)||o.stage==='lead')
  const qualified=leads.filter(o=>!!data.paths.get(o.id)?.qualified_at)
  const qualifiedWins=qualified.filter(o=>o.stage==='won')
  const signed=data.signed.filter(c=>inPeriod(c.signed_date,w))
  const cash=data.cash.filter(e=>inPeriod(e.date,w))
  const paid=total(cash.filter(e=>e.kind==='payment'),e=>e.amount)
  const refunds=total(cash.filter(e=>e.kind==='refund'),e=>e.amount)
  return {deals,wins,conversion:percent(wins.length,deals.length),leads,qualified,qualifiedWins,
    qualificationRate:percent(qualified.length,leads.length),qualifiedWinRate:percent(qualifiedWins.length,qualified.length),signed,cash,
    turnover:total(signed,c=>c.amount),net:total(cash,amount),paid,refunds}
}
export type Result=ReturnType<typeof evaluate>
export function lastMonths(data:Portfolio){
  const [y,m]=data.asOf.split('-').map(Number)
  return Array.from({length:6},(_,i)=>{
    const start=cap(y,m-6+i,1),end=i===5?data.asOf:cap(y,m-6+i,31)
    const w={start,end}
    const signed=data.signed.filter(c=>inPeriod(c.signed_date,w)),cash=data.cash.filter(e=>inPeriod(e.date,w))
    return {start,end,signed,cash,turnover:total(signed,c=>c.amount),net:total(cash,amount)}
  })
}
