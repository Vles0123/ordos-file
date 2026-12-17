import type {FileIndex,FileRecord} from './core'
import type {Project,Version} from './types'
import {deliveryLabels,entryLabels} from './business/labels'

// Evidence only within the ACL-filtered state. Suggestions never enter projectIds,
// change a ledger or grant access. A reference to another version stays on that version.
type Proof={ref:string;version:Version;label:string;archived:boolean}
export type Association={
 project:Project; number:string; direct:boolean; assigned:boolean; level:1|2|3
 why:string; other:string; facts:Proof[]; usable:boolean
}
const clean=(value:string)=>value.normalize('NFKC').toUpperCase().trim()
const boundary=(v:string)=>!/[A-Z0-9_-]/.test(v)
function hasNumber(text:string,needle:string){
 if(needle.length<5||!/[0-9]/.test(needle))return false
 for(let at=text.indexOf(needle);at>=0;at=text.indexOf(needle,at+1)){
   if(boundary(text.charAt(at-1))&&boundary(text.charAt(at+needle.length)))return true
 }
 return false
}
export function associations(map:FileIndex,r:FileRecord,v:Version):Association[]{
 const {ix}=map,cid=r.doc.customer_id
 if(v.document_id!==r.doc.id||!r.versions.some(x=>x.id===v.id)||!ix.customer(cid))return []
 const facts=new Map<string,Proof[]>()
 const activity=new Set<string>()
 for(const version of r.versions){
   function add(x:{id:string;customer_id:string;project_id:string;archived?:boolean},label:string){
     if(!x.project_id||x.customer_id!==cid)return
     const list=facts.get(x.project_id)||[]
     list.push({version,ref:x.id,label,archived:!!x.archived})
     facts.set(x.project_id,list)
   }
   for(const c of map.contracts(version.id))add(c,'合同原件 '+(c.number||c.title))
   for(const d of map.deliveries(version.id))add(d,(d.status==='sent'?(d.mode==='local'?'演示发件':'发件留档'):'交付'+deliveryLabels[d.status])+' · '+d.title)
   for(const e of map.entries(version.id))add(e,entryLabels[e.kind]+'凭证 '+(e.number||e.date))
   for(const a of map.reviews(version.id))add(a,(a.outcome==='returned'?'退回凭证 ':'验收凭证 ')+a.date+' · '+a.contact)
   for(const t of map.taskProofs(version.id))add(t,(t.kind==='supplement'?'补件凭证 ':'任务凭证 ')+t.title)
   for(const f of map.followups(version.id))if(f.customer_id===cid&&!f.archived&&f.opportunity_id)activity.add(f.opportunity_id)
 }
 // Don't promote machine-written summaries or bare customer names to business evidence.
 const fields=[['文件名',clean(v.name)],['版本说明',clean(v.note||'')]]
 if(!/ollama|cloud|llm/i.test(v.engine))fields.push([v.engine.startsWith('ocr')?'识别摘录':'原文摘录',clean(v.summary||'')])
 const out:Association[]=[]
 for(const project of ix.projects(cid)){
   if(project.customer_id!==cid)continue
   const assigned=r.doc.project_id===project.id
   const list=facts.get(project.id)||[],here=list.filter(x=>x.version.id===v.id)
   const direct=assigned||list.length>0,usable=ix.projectOpen(project.id)
   if(!direct&&!usable)continue
   const c=ix.contract(project.contract_id),number=c&&c.customer_id===cid&&c.project_id===project.id?c.number:''
   let level:1|2|3=3,why=''
   const focus=[...new Set(here.map(f=>f.label.split(' ')[0]))]
   if(here.length)why='V'+v.version+' · '+focus.join('、')
   else if(assigned)why='文件已归入该项目'
   else if(list.length){level=2;why='仅其他版本有业务引用'}
   else {
     const code=clean(number),title=clean(project.title)
     const codeHit=fields.find(([,value])=>hasNumber(value,code))
     const nameHit=title.length>=5&&title!==clean(ix.customer(cid)?.name||'')&&fields.find(([,value])=>value.includes(title))
     if(codeHit||nameHit){
       level=2;why=(codeHit||nameHit||[])[0]+(codeHit?'含合同号 '+number:'含完整项目名')
     }else if(project.opportunity_id&&(activity.has(project.opportunity_id)||(!r.projectIds.length&&r.opportunityIds.includes(project.opportunity_id)))){
       const opp=ix.opportunity(project.opportunity_id)
       if(!opp||opp.customer_id!==cid||opp.archived)continue
       level=1;why=(activity.has(project.opportunity_id)?'同一商机的跟进记录':'同一商机')+' · '+opp.title
     }else continue
   }
   const other=[...new Set(list.filter(x=>x.version.id!==v.id).map(x=>'V'+x.version.version))].join('、')
   out.push({project,number,direct,assigned,level,why,other,facts:list,usable})
 }
 return out.sort((a,b)=>Number(b.direct)-Number(a.direct)||b.level-a.level||Number(b.assigned)-Number(a.assigned)||a.project.title.localeCompare(b.project.title,'zh-CN'))
}
export const strength=(a:Association)=>['','弱关联','中关联','强关联'][a.level]
export const relationType=(a:Association)=>!a.direct?'待核对':a.assigned?'已归属':'凭证引用'
