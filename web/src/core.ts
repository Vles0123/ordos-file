import {markingIndex,inferredLine,type Facet} from './research/taxonomy'
import type {Doc,State,Version,Page} from './types'
import {active,indexState,group} from './business/model'
import {appointment} from './business/workflow'
import {shortDate,fullTime} from './ui'

export const pageLabels:Record<Page,string>={
  survey:'导入调研表',radar:'机会匹配',timeline:'业务时间轴',home:'工作台',customers:'客户档案',opportunities:'商机跟进',contracts:'合同审批',projects:'项目管理',entries:'票款台账',
  deliveries:'交付记录',files:'文件库',search:'搜索结果',graph:'关系图谱',shares:'内部传阅',audit:'审计日志',settings:'设置与备份',archive:'归档箱'
}
export const today=()=>shortDate(new Date().toISOString())
export const byTime=<T extends {created_at:string}>(a:T,b:T)=>b.created_at.localeCompare(a.created_at)
export function smartTime(value:string){
  const t=fullTime(value)
  if(t.startsWith(today()))return '今天 '+t.slice(11)
  if(t.slice(0,4)===today().slice(0,4))return t.slice(5)
  return t.slice(0,10)
}
export type FileRecord=ReturnType<typeof fileIndex>['records'][number]
const unique=(a:(string|undefined)[])=>[...new Set(a.filter((x):x is string=>Boolean(x)))]
function versionMap<T extends {version_ids:string[]}>(rows:T[]){
  const by=new Map<string,T[]>()
  for(const item of rows)for(const id of item.version_ids){
    const l=by.get(id)??[];l.push(item);by.set(id,l)
  }
  return (v:string)=>by.get(v)||[]
}
export function fileIndex(s:State) {
  const ix=indexState(s),contracts=group(s.contracts,c=>c.version_id)
  const deliveries=versionMap(s.deliveries),entries=versionMap(s.entries),followups=versionMap(s.followups)
  const reviews=group((s.acceptance_events||[]).filter(a=>a.version_id),a=>a.version_id)
  const taskProofs=versionMap((s.work_tasks||[]).filter(t=>t.project_id&&t.status==='done'))
  const readBy=group(s.shares,x=>x.version_id)
  const meta=markingIndex(s)
  const records=s.documents.flatMap(d=>{
    const versions=ix.versions(d.id),latest=ix.version(d.latest_version_id)
    if(!latest)return []
    const sent=versions.flatMap(v=>deliveries(v.id).filter(x=>x.status==='sent').map(item=>({item,version:v})))
       .sort((a,b)=>b.item.sent_at.localeCompare(a.item.sent_at))
    const contractsHere=versions.flatMap(v=>contracts(v.id))
    const projectIds=unique([d.project_id,...contractsHere.map(c=>c.project_id),...versions.flatMap(v=>[...deliveries(v.id),...entries(v.id)].map(x=>x.project_id))])
    const opportunityIds=unique([d.opportunity_id,...contractsHere.map(x=>x.opportunity_id),...projectIds.map(id=>ix.project(id)?.opportunity_id),
      ...versions.flatMap(v=>followups(v.id).map(x=>x.opportunity_id))])
    const dates=unique([d.created_at,...versions.flatMap(v=>[v.created_at,...entries(v.id).map(e=>e.date),...followups(v.id).map(f=>f.created_at)]),
      ...sent.map(x=>x.item.sent_at),...contractsHere.map(c=>c.signed_date)])
    const facets=new Map<string,Facet>()
    for(const v of versions){
      const mark=meta.byVersion.get(v.id),visit=meta.visits.get(v.id)
      const signed=contracts(v.id).filter(active),dispatch=deliveries(v.id).filter(x=>!x.archived&&x.status==='sent')
      const ledger=entries(v.id).filter(active)
      const projects=unique([d.project_id,...signed.map(x=>x.project_id),...dispatch.map(x=>x.project_id),...ledger.map(x=>x.project_id)])
      const parent=projects.length===1?projects[0]:''
      const implied=parent?meta.projectLines.get(parent):''
      const material=mark?.material||(reviews(v.id).length?'合同与凭证':dispatch.length?'交付成果':signed.length||ledger.length?'合同与凭证':'过程资料')
      const line=mark?.line||implied||(visit?'企业调研':inferredLine([v.name,ix.opportunity(d.opportunity_id)?.title].join(' ')))
      const date=mark?.occurred_on||visit?.visited_on||shortDate(v.created_at)
      const linked=unique([date,visit?.visited_on,shortDate(v.created_at),...ledger.map(e=>e.date),...dispatch.map(x=>shortDate(x.sent_at)),
        ...reviews(v.id).map(x=>x.date),...taskProofs(v.id).map(t=>shortDate(t.closed_at)),
        ...signed.map(x=>x.signed_date),...followups(v.id).filter(active).map(x=>shortDate(x.created_at))])
      facets.set(v.id,{date,dates:linked,line,material,manual:!!(mark?.line||mark?.material),
        inherited:!!(!mark?.line&&meta.byProject.get(parent)?.line),projects})
      dates.push(...linked)
    }
    const years=unique(dates.map(t=>shortDate(t).slice(0,4)))
    const customer=ix.customer(d.customer_id)
    const context=[customer?.name,...projectIds.map(id=>ix.project(id)?.title),
      ...opportunityIds.map(id=>ix.opportunity(id)?.title),...contractsHere.flatMap(c=>[c.number,c.title]),
      ...projectIds.map(id=>ix.contract(ix.project(id)?.contract_id||'')?.number),...years].join(' ')
    return [{doc:d,latest,versions,facets,sent,projectIds,opportunityIds,years,context,customer,contracts:contractsHere}]
  }).sort((a,b)=>byTime(a.latest,b.latest))
  const byDoc=new Map(records.map(x=>[x.doc.id,x]))
  return {ix,meta,records,byDoc,deliveries,entries,followups,contracts,readBy,reviews,taskProofs}
}
export type FileIndex=ReturnType<typeof fileIndex>
export const isVisible=(r:FileRecord)=>!r.doc.archived&&r.customer&&!r.customer.archived
export function canEditDoc(s:State,doc:Doc){
  const ix=indexState(s)
  return !doc.archived&&ix.customerOpen(doc.customer_id)&&(!doc.project_id||ix.projectOpen(doc.project_id))&&(!doc.opportunity_id||ix.opportunityOpen(doc.opportunity_id))
}
export const isAI=(v:Version)=>v.engine?.startsWith('ollama')
export const isOCR=(v:Version)=>v.engine?.startsWith('ocr')
export function summaryLabel(v:Version){return isAI(v)?'本地 AI 参考':isOCR(v)?'识别参考 · 待校对':'原文摘录'}
export function example(state:State) {
  const rows=fileIndex(state).records.filter(isVisible)
  return rows.find(r=>r.context.includes('北牧')&&r.sent.length&&r.sent[0].version.id!==r.latest.id)
    ||rows.find(r=>r.sent.length&&r.sent[0].version.id!==r.latest.id)||rows.find(r=>r.sent.length)
}
export const formatFileType=(name:string)=>{const s=name.includes('.')?name.split('.').at(-1)||'':'';return s.length<=7?s.toUpperCase():''}
export function tasks(s:State){
  const ix=indexState(s),projects=s.projects.filter(x=>ix.projectOpen(x.id))
  const assigned=(s.work_tasks||[]).filter(t=>t.status==='open'&&ix.customerOpen(t.customer_id)&&
    (!t.project_id||ix.projectOpen(t.project_id))&&(!t.opportunity_id||ix.opportunityOpen(t.opportunity_id)))
  const commitments=assigned.filter(t=>s.user.role==='boss'||t.owner_id===s.user.id).sort((a,b)=>a.due_date.localeCompare(b.due_date))
  const logs=group(s.followups.filter(f=>!f.archived&&f.opportunity_id).sort(byTime),f=>f.opportunity_id)
  const follow=s.opportunities.filter(x=>ix.opportunityOpen(x.id)&&appointment(x,logs(x.id)[0])&&
      !assigned.some(t=>t.opportunity_id===x.id&&t.due_date===x.next_date))
    .sort((a,b)=>a.next_date.localeCompare(b.next_date))
  const standalone=s.followups.filter(f=>!f.archived&&!f.opportunity_id&&ix.customerOpen(f.customer_id)).sort(byTime)
    .filter((f,i,a)=>a.findIndex(x=>x.customer_id===f.customer_id)===i&&f.next_date&&
      !assigned.some(t=>!t.opportunity_id&&!t.project_id&&t.customer_id===f.customer_id&&t.due_date===f.next_date))
  const review=s.contracts.filter(c=>ix.contractOpen(c)&&c.status==='pending').sort(byTime)
  const sign=s.contracts.filter(c=>ix.contractOpen(c)&&c.status==='approved').sort(byTime)
  const payments=projects.map(project=>({project,bill:ix.bill(project)})).filter(x=>x.bill.outstanding>0).sort((a,b)=>b.bill.outstanding-a.bill.outstanding)
  const delivery=s.deliveries.filter(d=>!d.archived&&ix.projectOpen(d.project_id)&&d.status!=='sent')
    .sort((a,b)=>(a.due_date||'9999').localeCompare(b.due_date||'9999'))
  const activeProjects=projects.filter(p=>p.status==='active')
  const unplanned=activeProjects.filter(p=>!ix.deliveries(p.id).filter(active).length)
  return {ix,projects,activeProjects,review,sign,follow,standalone,payments,delivery,unplanned,commitments}
}
