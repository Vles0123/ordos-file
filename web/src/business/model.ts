import type {
  AppProps, Contact, Contract, Customer, Delivery, Doc, Entry, Followup,
  Opportunity, Page, Project, State, Target, Version,
} from '../types'

export type Entity = 'customers' | 'contacts' | 'opportunities' | 'followups' | 'projects' | 'contracts' | 'entries' | 'deliveries'
export type Edit =
  | {type:'customer'; customer?:Customer; kind?:Customer['kind']}
  | {type:'access'; customer:Customer}
  | {type:'contact'; customerId:string; contact?:Contact}
  | {type:'opportunity'; customerId?:string; opportunity?:Opportunity}
  | {type:'followup'; customerId:string; opportunityId?:string; followup?:Followup}
  | {type:'contract'; opportunityId?:string; contract?:Contract}
  | {type:'submit'|'review'|'sign'; contract:Contract}
  | {type:'project'; project:Project}
  | {type:'entry'; entry?:Entry; projectId?:string; kind?:Entry['kind']}
  | {type:'delivery'; delivery?:Delivery; projectId?:string}
  | {type:'send'; delivery:Delivery}
  | {type:'archive'; entity:Entity; item:{id:string; archived:boolean}; title:string}
  | {type:'upload'; target:Target}
export type Route = [page: Page, id?: string, action?:string]
export type Biz = AppProps & {
  ix: ReturnType<typeof indexState>
  edit: (form:Edit | null)=>void
  done: (message:string, to?:Route)=>void
}
export type EditProps = {p:Biz; form:Edit; close:()=>void}
export function active(item:{archived:boolean}) {return !item.archived}
export const byLatest = <T extends {updated_at:string}>(a:T,b:T) => b.updated_at.localeCompare(a.updated_at)
export const byName = <T extends {name:string}>(a:T,b:T) => a.name.localeCompare(b.name,'zh-CN')
export function group<T>(rows:T[], key:(item:T)=>string) {
  const out = new Map<string,T[]>()
  for(const row of rows) {
    const id = key(row)
    const list = out.get(id)
    if (list) list.push(row)
    else out.set(id, [row])
  }
  return (id:string):T[] => out.get(id) || []
}
const byId = <T extends {id:string}>(rows:T[]) => {
  const out = new Map(rows.map(x=>[x.id,x]))
  return (id:string) => out.get(id)
}
export function indexState(s:State) {
  const user = byId(s.users), customer=byId(s.customers), opportunity=byId(s.opportunities)
  const project=byId(s.projects), contract=byId(s.contracts), doc=byId(s.documents)
  const version=byId(s.versions)
  const tasks=s.work_tasks||[],plans=s.payment_plans||[],reviews=s.acceptance_events||[]
  const workByDeal=group(tasks.filter(t=>!!t.opportunity_id),t=>t.opportunity_id)
  const workByProject=group(tasks.filter(t=>!!t.project_id),t=>t.project_id)
  const workByCustomer=group(tasks.filter(t=>!t.opportunity_id&&!t.project_id),t=>t.customer_id)
  const taskRecord=byId(tasks.filter(t=>t.followup_id).map(t=>({...t,id:t.followup_id})))
  const versions=group(s.versions.slice().sort((a,b)=>b.version-a.version),v=>v.document_id)
  const byCustomer = <T extends {customer_id:string}>(rows:T[]) => group(rows,x=>x.customer_id)
  const meter = group(s.entries.filter(active),e=>e.project_id)
  const bill = (item:Project) => balance(contract(item.contract_id)?.amount || 0,meter(item.id))
  const customerOpen=(id:string)=>customer(id)?.archived===false
  function opportunityOpen(id:string){
    const o=opportunity(id)
    return !!o && !o.archived && customerOpen(o.customer_id)
  }
  const contractOpen=(c:Contract)=>!c.archived && opportunityOpen(c.opportunity_id)
  function projectOpen(id:string){
    const p=project(id)
    if(!p||p.archived) return false
    const c=contract(p.contract_id)
    return c!=null && contractOpen(c)
  }
  const fromDocument = (id:string): Version | undefined => {
    const v=version(id)
    const d=v && doc(v.document_id)
    return d ? version(d.latest_version_id) : undefined
  }
  const isLatest=(id:string)=>fromDocument(id)?.id===id
  const isBoss = s.user.role==='boss'
  const manage = s.user.role!=='sales'
  return {
    isBoss, manage,
    workByDeal,workByProject,workByCustomer,taskRecord,
    plans:group(plans,x=>x.project_id),reviews:group(reviews,x=>x.project_id),leadPath:byId(s.lead_paths||[]),
    customerOpen, opportunityOpen, contractOpen, projectOpen, bill,
    user,customer,opportunity,project,contract,doc,version,versions,isLatest,fromDocument,
    customerName:(id:string)=>customer(id)?.name||'客户不可见',
    userName:(id:string)=>user(id)?.name||'—',
    contacts:byCustomer(s.contacts), opportunities:byCustomer(s.opportunities),
    followups:byCustomer(s.followups), projects:byCustomer(s.projects), documents:byCustomer(s.documents),
    contracts:group(s.contracts,x=>x.opportunity_id),
    entries:group(s.entries,x=>x.project_id), deliveries:group(s.deliveries,x=>x.project_id),
  }
}

// Keep arithmetic in fen even when the transport uses decimal yuan.
export function total<T>(items:T[], amount:(item:T)=>number) {
  return items.reduce((sum,x)=>sum+Math.round(amount(x)*100),0)/100
}
export function balance(amount:number, entries:Entry[]) {
  const sum = (kind:Entry['kind'])=>total(entries.filter(x=>x.kind===kind&&!x.archived),x=>x.amount)
  const invoice=sum('invoice'), paid=sum('payment'), refund=sum('refund')
  const net=Math.round((paid-refund)*100)/100
  const outstanding=Math.round((amount-net)*100)/100
  const unbilled=Math.round((amount-invoice)*100)/100
  return {amount,invoice,paid,refund,net,outstanding,unbilled}
}
export function projectDocuments(p:Biz, project:Project):Doc[] {
  const {ix}=p
  const otherContracts = new Set(ix.contracts(project.opportunity_id)
    .filter(c=>c.id!==project.contract_id).map(c=>ix.version(c.version_id)?.document_id))
  const extra = new Set<string>([
    ix.contract(project.contract_id)?.version_id||'',
    ...ix.followups(project.customer_id).filter(f=>f.opportunity_id===project.opportunity_id).flatMap(f=>f.version_ids)
      .filter(id=>{const doc=ix.doc(ix.version(id)?.document_id||'');return doc&&!doc.project_id&&!otherContracts.has(doc.id)}),
    ...ix.entries(project.id).flatMap(e=>e.version_ids),
    ...ix.deliveries(project.id).flatMap(d=>d.version_ids),
  ].map(id=>ix.version(id)?.document_id||''))
  return ix.documents(project.customer_id)
    .filter(d=> d.project_id===project.id||extra.has(d.id)||(!d.project_id&&d.opportunity_id===project.opportunity_id&&!otherContracts.has(d.id)))
    .filter(active).slice().sort(byLatest)
}
/** Refresh may withdraw a grant while an editor is open. Do not retain its snapshot. */
export function formVisible(form:Edit, state:State, ix:ReturnType<typeof indexState>) {
  switch(form.type) {
    case 'customer':return !form.customer||!!ix.customer(form.customer.id)
    case 'access':return ix.isBoss&&!!ix.customer(form.customer.id)
    case 'contact':
    case 'followup':
    case 'opportunity':{
      const cid=form.customerId||(form.type==='opportunity'?form.opportunity?.customer_id:'')
      return !cid||!!ix.customer(cid)
    }
    case 'contract':return (!form.opportunityId||!!ix.opportunity(form.opportunityId))&&
      (!form.contract||!!ix.contract(form.contract.id))
    case 'submit':
    case 'sign':
    case 'review':return !!ix.contract(form.contract.id)&&(form.type!=='review'||ix.isBoss)
    case 'project':return ix.manage&&!!ix.project(form.project.id)
    case 'entry':
    case 'delivery':{
      const pid=form.projectId||(form.type==='entry'?form.entry?.project_id:form.delivery?.project_id)
      return ix.manage&&(!pid||!!ix.project(pid))
    }
    case 'send':return ix.manage&&!!ix.project(form.delivery.project_id)
    case 'upload':return (!form.target.customer_id||!!ix.customer(form.target.customer_id))&&
      (!form.target.project_id||!!ix.project(form.target.project_id))&&
      (!form.target.opportunity_id||!!ix.opportunity(form.target.opportunity_id))
    case 'archive':return state[form.entity].some(row=>row.id===form.item.id)
  }
}

export function formFor(props:AppProps):Edit|null {
  const {page,action,id,state}=props
  if (action==='new') {
    if(page==='customers') return {type:'customer'}
    if(page==='opportunities') return {type:'opportunity'}
    if(page==='contracts') return {type:'contract'}
    if(state.user.role!=='sales'&&page==='entries') return {type:'entry'}
    if(state.user.role!=='sales'&&page==='deliveries') return {type:'delivery'}
  }
  if(page==='contracts'&&id) {
    const c=state.contracts.find(x=>x.id===id&&!x.archived)
    if (c&&c.status==='pending'&&action==='review'&&state.user.role==='boss') return {type:'review',contract:c}
    if (c&&c.status==='approved'&&action==='sign') return {type:'sign',contract:c}
  }
  if(page==='opportunities'&&id&&action==='followup') {
    const o=state.opportunities.find(x=>x.id===id&&!x.archived)
    if(o) return {type:'followup',customerId:o.customer_id,opportunityId:id}
  }
  if(page==='projects'&&id&&state.user.role!=='sales'&&state.projects.some(x=>x.id===id&&!x.archived)) {
    if (action==='payment'||action==='invoice'||action==='refund') return {type:'entry',projectId:id,kind:action}
    if (action==='delivery') return {type:'delivery',projectId:id}
  }
  return null
}
