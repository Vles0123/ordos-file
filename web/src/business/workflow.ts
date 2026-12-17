import type {Entry,Followup,Opportunity,PaymentPlan,WorkTask} from '../types'
import {shortDate} from '../ui'

// getRandomValues also works on intranet sites without TLS. Never identify an action by amount alone.
export const submissionId=()=>Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join('')

const fen=(amount:number)=>Math.round(amount*100)
function ascending(a:{due_date:string;created_at:string;id:string},b:typeof a){
  return a.due_date.localeCompare(b.due_date)||a.created_at.localeCompare(b.created_at)||a.id.localeCompare(b.id)
}
export const openTasks=(rows:WorkTask[])=>rows.filter(t=>t.status==='open').sort(ascending)

// Writing a note can leave an old reminder on a deal. A deliberately scheduled
// appointment for that same day is still valid. Explicit tasks close only by action.
export function appointment(o:Opportunity,last?:Followup){
  if(o.stage==='won'||o.stage==='lost'||!o.next_date)return ''
  return last&&shortDate(last.created_at)>=o.next_date&&last.next_date!==o.next_date?'':o.next_date
}

// Reserve named receipts first. Only the remaining pool is allocated by due date.
export function collectionSchedule(plans:PaymentPlan[],entries:Entry[],amount:number,asOf:string){
  const current=plans.filter(p=>!p.cancelled).sort(ascending)
  const buckets=new Map(current.map(p=>[p.id,0]))
  let net=0,credit=0,scheduled=0,late=0,open=0
  for(const e of entries){
    if(e.archived||e.date>asOf||!e.date||e.kind==='invoice')continue
    const value=(e.kind==='payment'?1:-1)*fen(e.amount)
    net+=value
    if(e.plan_id&&buckets.has(e.plan_id))buckets.set(e.plan_id,buckets.get(e.plan_id)!+value)
    else credit+=value
  }
  credit=Math.max(0,credit)
  const rows=current.map(plan=>{
    const due=fen(plan.amount),designated=buckets.get(plan.id)||0
    const automatic=Math.min(credit,due-designated),applied=designated+automatic,left=due-applied
    credit-=automatic
    scheduled+=due
    open+=left
    const status=left===0?'settled':plan.due_date<asOf?'overdue':plan.due_date===asOf?'today':'later'
    if(status==='overdue')late+=left
    return {plan,status,applied:applied/100,designated:designated/100,automatic:automatic/100,left:left/100}
  })
  return {rows,scheduled:scheduled/100,unplanned:Math.max(0,fen(amount)-scheduled)/100,
    overdue:late/100,open:open/100,net:net/100,unplannedBalance:Math.max(0,fen(amount)-net-open)/100}
}
