import {fileIndex} from '../core'
import {money,shortDate} from '../ui'
import {inferredLine} from './taxonomy'
import type {Page,State} from '../types'

export type Moment={id:string;date:string;kind:string;title:string;sub:string;cid:string;pids:string[];line:string;
  material:string;files:string[];who?:string;to?:[Page,string];shared?:boolean;doc?:string;previous?:string}
export function collect(s:State){
  const map=fileIndex(s),{ix,meta}=map
  const rows:Moment[]=[]
  const openProjects=s.projects.filter(x=>ix.projectOpen(x.id))
  const viaOpportunity=new Map<string,string[]>()
  for(const x of openProjects){
    const old=viaOpportunity.get(x.opportunity_id)||[]
    viaOpportunity.set(x.opportunity_id,[...old,x.id])
  }
  // Early discussions may precede signing. Don't assign them to one project if that lead split.
  const linked=(ids:string[])=>[...new Set(ids.flatMap(id=>viaOpportunity.get(id)||[]))]
  const projectsFor=(vids:string[])=>[...new Set(vids.flatMap(v=>{
    const doc=ix.version(v)?.document_id
    return doc?map.byDoc.get(doc)?.facets.get(v)?.projects||[]:[]
  }))]
  const lineOf=(ids:string[],title:string)=>ids.length===1?meta.projectLines.get(ids[0])||inferredLine(title):inferredLine(title)
  const visibleFile=(v:string)=>!!v&&!ix.doc(ix.version(v)?.document_id||'')?.archived
  function emit(event:Moment){
    if(!ix.customerOpen(event.cid)||!event.date)return
    event.date=shortDate(event.date)
    event.files=event.files.filter(visibleFile)
    rows.push(event)
  }
  for(const r of map.records){
    if(r.doc.archived||r.customer?.archived)continue
    for(const v of r.versions){
      const facet=r.facets.get(v.id)!
      const visit=meta.visits.get(v.id)
      const exact=facet.projects.filter(ix.projectOpen)
      const pids=facet.projects.length?exact:linked([r.doc.opportunity_id])
      const historical=facet.date!==shortDate(v.created_at)
      emit({id:'v'+v.id,kind:visit?'调研':v.version>1?'修订':'文件',date:facet.date,
        title:v.name+' · V'+v.version,cid:r.doc.customer_id,pids,
        shared:!facet.projects.length&&pids.length>0,
        line:!facet.manual&&pids.length&&!facet.projects.length?lineOf(pids,v.name):facet.line,
        material:facet.material,who:ix.userName(v.user_id),files:[v.id],doc:v.document_id,
        previous:r.versions.find(u=>u.version===v.version-1)?.id,
        sub:[visit?.approved.issue||visit?.approved.needs||v.note,historical?'入库于 '+shortDate(v.created_at):''].filter(Boolean).join(' · ')})
    }
  }
  for(const f of s.followups){
    if(f.archived||f.opportunity_id&&!ix.opportunityOpen(f.opportunity_id))continue
    const direct=projectsFor(f.version_ids).filter(pid=>ix.projectOpen(pid)&&(!f.opportunity_id||ix.project(pid)?.opportunity_id===f.opportunity_id))
    const pids=direct.length?direct:linked([f.opportunity_id])
    emit({id:'f'+f.id,date:f.created_at,kind:'跟进',title:f.body,cid:f.customer_id,pids,shared:!direct.length&&pids.length>0,
      line:lineOf(pids,ix.opportunity(f.opportunity_id)?.title||f.body),material:'过程资料',who:ix.userName(f.user_id),
      files:f.version_ids,sub:f.next_date?'约定跟进 '+f.next_date:'',to:f.opportunity_id?['opportunities',f.opportunity_id]:['customers',f.customer_id]})
  }
  for(const o of s.opportunities){
    if(!ix.opportunityOpen(o.id))continue
    const pids=linked([o.id])
    const path=ix.leadPath(o.id)
    const kind=path||o.stage==='lead'?'线索':'商机'
    emit({id:'o'+o.id,date:o.created_at,kind,title:o.title,cid:o.customer_id,pids,shared:pids.length>0,
      line:lineOf(pids,o.title),material:'过程资料',sub:path?.origin==='radar'?'从机会匹配登记':'登记'+kind,files:[],to:['opportunities',o.id]})
    if(path?.qualified_at)emit({id:'qualified-'+o.id,date:path.qualified_at,kind:'转商机',title:o.title,cid:o.customer_id,
      pids,shared:pids.length>0,line:lineOf(pids,o.title),material:'过程资料',sub:'首次转为商机',who:ix.userName(path.qualified_by),
      files:[],to:['opportunities',o.id]})
  }
  for(const t of s.work_tasks||[]){
    if(t.project_id&&!ix.projectOpen(t.project_id)||t.opportunity_id&&!ix.opportunityOpen(t.opportunity_id))continue
    const pids=t.project_id?[t.project_id]:linked([t.opportunity_id])
    const to:[Page,string]=t.project_id?['projects',t.project_id]:t.opportunity_id?['opportunities',t.opportunity_id]:['customers',t.customer_id]
    const shared={cid:t.customer_id,pids,shared:!t.project_id&&pids.length>0,line:lineOf(pids,t.title),material:'过程资料',title:t.title,to}
    emit({...shared,id:'assigned-'+t.id,date:t.created_at,kind:'任务',who:ix.userName(t.created_by),files:[],
      sub:'指派任务 · 最近安排 '+ix.userName(t.owner_id)+' · '+t.due_date+' 到期'})
    if(t.closed_at&&!t.followup_id)emit({...shared,id:'closed-'+t.id,date:t.closed_at,
      kind:t.status==='cancelled'?'取消':t.kind==='supplement'?'补件':'办结',who:ix.userName(t.closed_by),files:t.version_ids,sub:t.note})
  }
  for(const review of s.acceptance_events||[]){
    if(!ix.projectOpen(review.project_id))continue
    const pids=[review.project_id],title=ix.project(review.project_id)!.title
    const outcome={accepted:'验收通过',returned:'退回补件',reopened:'重新开启'}[review.outcome]
    emit({id:'review-'+review.id,date:review.date,kind:'验收',title:outcome+' · '+title,cid:review.customer_id,pids,
      line:lineOf(pids,title),material:'合同与凭证',sub:[review.contact,review.note].filter(Boolean).join(' · '),
      files:review.version_id?[review.version_id]:[],who:ix.userName(review.user_id),to:['projects',review.project_id]})
  }
  for(const c of s.contracts){
    if(!ix.contractOpen(c))continue
    const pids=c.project_id&&ix.projectOpen(c.project_id)?[c.project_id]:[]
    const base={title:c.title,cid:c.customer_id,pids,line:lineOf(pids,c.title),material:'合同与凭证',
      sub:c.number+' · '+money(c.amount),files:[c.version_id],to:['contracts',c.id] as [Page,string]}
    if(c.reviewed_at)emit({...base,id:'r'+c.id,date:c.reviewed_at,kind:'审批',who:ix.userName(c.reviewer_id)})
    if(c.signed_date)emit({...base,id:'c'+c.id,date:c.signed_date,kind:'签约'})
  }
  for(const project of openProjects){
    emit({id:'p'+project.id,date:project.created_at,kind:'立项',title:project.title,cid:project.customer_id,pids:[project.id],
          line:lineOf([project.id],project.title),material:'过程资料',sub:'关联合同 '+ix.contract(project.contract_id)?.number,
          files:[],to:['projects',project.id]})
  }
  for(const d of s.deliveries){
    if(d.archived||!ix.projectOpen(d.project_id))continue
    const sent=d.status==='sent',local=d.mode==='local'
    emit({id:'d'+d.id,date:d.sent_at||d.created_at,kind:sent?'交付':'待交付',title:d.title,cid:d.customer_id,pids:[d.project_id],
      line:lineOf([d.project_id],d.title),material:sent?'交付成果':'过程资料',who:ix.userName(d.user_id),
      sub:sent?(local?'本地模拟发件':'已发件')+' · '+d.to_email:d.status==='failed'?'发送失败':'尚无发件凭证',
      files:d.version_ids,to:['deliveries',d.id]})
  }
  for(const e of s.entries){
    if(e.archived||!ix.projectOpen(e.project_id))continue
    const kind={invoice:'开票',payment:'回款',refund:'退款'}[e.kind]
    const plan=e.plan_id?ix.plans(e.project_id).find(t=>t.id===e.plan_id):undefined
    emit({id:'e'+e.id,date:e.date,kind,title:kind+' '+money(e.amount),cid:e.customer_id,pids:[e.project_id],line:lineOf([e.project_id],e.note),
      material:'合同与凭证',sub:[e.number,plan&&'指定分期 '+plan.title,e.note].filter(Boolean).join(' · '),files:e.version_ids,to:['entries',e.id]})
  }
  for(const a of s.shares){
    const v=ix.version(a.version_id),d=v&&ix.doc(v.document_id)
    if(!v||!d||d.archived)continue
    const pids=projectsFor([v.id]).filter(ix.projectOpen)
    emit({id:'s'+a.id,date:a.created_at,kind:'传阅',title:v.name+' · V'+v.version,cid:d.customer_id,pids,
      line:lineOf(pids,v.name),material:'过程资料',who:ix.userName(a.sender_id),
      sub:'发给 '+ix.userName(a.user_id)+(a.read_at?' · 已读':' · 未读'),files:[v.id],to:['shares',a.id]})
  }
  return {rows,ix,meta,openProjects}
}
