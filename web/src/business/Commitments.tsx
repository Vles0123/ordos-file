import {useState} from 'react'
import {Check,ClipboardCheck,Plus} from 'lucide-react'
import type {WorkTask,Project,PaymentPlan} from '../types'
import {Badge,Button,money} from '../ui'
import {Attachments} from './Attachments'
import {today,when} from './common'
import {Amount,Area,Form,Input,Pair,Select,requireAttachments} from './Form'
import {roleLabels} from './labels'
import type {Biz} from './model'
import {Due,NoData,Notice,Section,VersionReference} from './Views'
import {collectionSchedule,openTasks,submissionId} from './workflow'
import './commitments.css'

type Scope={p:Biz;cid:string;oid?:string;pid?:string;editable:boolean}
type ModalProps={close:()=>void}

function Owner({p,cid,value,set}:{p:Biz;cid:string;value:string;set:(id:string)=>void}){
  const c=p.ix.customer(cid)
  const users=p.state.users.filter(u=>u.role!=='sales'||c?.owner_id===u.id||c?.grant_ids.includes(u.id))
  return <Select label="执行人" value={users.some(u=>u.id===value)?value:''} set={set} required
    placeholder="选择有客户权限的成员" options={users.map(u=>[u.id,u.name+' · '+roleLabels[u.role]])}/>
}

type Action={action:'new'}|{action:'change'|'done'|'cancel';task:WorkTask}

function TaskEditor({p,close,cid,pid,oid,intent}:Scope&ModalProps&{intent:Action}){
  const task='task' in intent?intent.task:undefined
  const [owner,setOwner]=useState(task?.owner_id||p.state.user.id)
  const [ids,setIds]=useState<string[]>([])
  const [token]=useState(submissionId)
  const action=intent.action
  const [source]=useState(()=>oid&&!task?p.ix.opportunity(oid):undefined)
  const planned=source&&source.stage!=='won'&&source.stage!=='lost'?source.next_date:''
  const heading=pid?'项目任务':'跟进任务'
  const title={new:'新建'+heading,change:'调整任务',done:'完成任务',cancel:'取消任务'}[action]
  const label={new:'安排任务',change:'保存调整',done:'确认完成',cancel:'确认取消'}[action]
  const supplement=task?.kind==='supplement'
  return <Form title={title} subtitle={task?.title||p.ix.project(pid||'')?.title||p.ix.opportunity(oid||'')?.title||p.ix.customerName(cid)}
    label={label} close={close} width={610} danger={action==='cancel'} submit={async data=>{
      if(supplement&&action==='done')requireAttachments(ids)
      const {adopt,...fields}=data
      const payload={...fields,request_id:token}
      if(task)await p.post('/tasks/'+task.id,{...payload,action,updated_at:task.updated_at,owner_id:owner,version_ids:ids})
      else await p.post('/tasks',{...payload,customer_id:cid,project_id:pid,opportunity_id:oid,owner_id:owner,
        adopt_appointment:!!adopt,opportunity_updated_at:source?.updated_at})
      close()
      p.toast(({new:'任务已安排',change:'任务已调整',done:pid?'任务已完成':'任务已完成，跟进记录已同步',cancel:'任务已取消'})[action])
    }}>
    {action==='new'&&<Input label="任务名称" name="title" required maxLength={300} placeholder={pid?'如 提交技术报告初稿':'如 与采购负责人确认预算'} autoFocus/>}
    {(action==='new'||action==='change')?<><Pair>
      <Owner p={p} cid={cid} value={owner} set={setOwner}/>
      <Input label="截止日期" name="due_date" type="date" required initial={task?.due_date||planned}/>
    </Pair>
    {planned&&<label className="biz-check"><input type="checkbox" name="adopt" defaultChecked/>
      将 {planned} 的跟进计划转为本任务，此后按任务日期提醒。取消勾选可保留原计划。</label>}
    {action==='change'&&<Area name="reason" label="调整原因" required rows={2} maxLength={1000}/>}
    </>:<>
      <Area name="note" label={action==='done'?'办理结果':'取消原因'} rows={3} required maxLength={4000}/>
      {action==='done'&&<>
        {!pid&&<Notice tone="blue">完成后会新增一条跟进记录，保留办理人和原始附件。</Notice>}
        <Attachments p={p} target={{customer_id:cid,project_id:pid,opportunity_id:oid}}
          projectOnly={!!pid} required={supplement} label={supplement?'补件版本':'完成依据'} ids={ids} set={setIds}/>
      </>}
    </>}
  </Form>
}

export function Commitments(scope:Scope){
  const {p,cid,pid,oid,editable}=scope
  const [intent,set]=useState<Action>()
  const {ix}=p
  const items=pid?ix.workByProject(pid):oid?ix.workByDeal(oid):ix.workByCustomer(cid)
  const pending=openTasks(items)
  const closed=items.filter(t=>t.status!=='open').sort((a,b)=>b.closed_at.localeCompare(a.closed_at))
  const manage=editable&&(!pid||ix.manage)
  const row=(t:WorkTask)=>{
    const open=t.status==='open'
    const canHandle=open&&editable&&(ix.manage||t.owner_id===p.state.user.id)
    return <article className="wf-item" key={t.id} data-task={t.id}>
      <div className="biz-between"><strong>{t.title}</strong>
        {open?<Due date={t.due_date}/>:<Badge tone={t.status==='done'?'green':'gray'}>{t.status==='done'?'已完成':'已取消'}</Badge>}
      </div>
      <div className="biz-small">{ix.userName(t.owner_id)} 负责 · {t.due_date} 到期{!open&&' · '+ix.userName(t.closed_by)+' 于 '+when(t.closed_at)+' 办理'}</div>
      {t.note&&<p className="biz-pre">{t.note}</p>}
      {t.version_ids.map(v=><VersionReference key={v} p={p} id={v} compact/>)}
      {canHandle&&<div className="biz-actions">
        <Button size="sm" variant="soft" icon={Check} onClick={()=>set({action:'done',task:t})}>{t.kind==='supplement'?'提交补件':'完成任务'}</Button>
        {manage&&<Button size="sm" variant="ghost" onClick={()=>set({action:'change',task:t})}>改期或转交</Button>}
        {manage&&t.kind!=='supplement'&&<Button variant="ghost" size="sm" onClick={()=>set({action:'cancel',task:t})}>取消任务</Button>}
      </div>}
    </article>
  }
  return <Section title={(pid?'项目任务':'跟进任务')+' · '+pending.length+' 项待办'}
    extra={manage&&<Button variant="soft" size="sm" icon={Plus} onClick={()=>set({action:'new'})}>{pid?'新建项目任务':'新建跟进任务'}</Button>}>
    {!pending.length&&!closed.length&&<NoData>{pid?'暂无里程碑或补件任务。':'暂无指派任务。'}</NoData>}
    {pending.map(row)}
    {!!closed.length&&<details className="wf-fold"><summary>已处理 {closed.length} 项</summary>{closed.map(row)}</details>}
    {intent&&<TaskEditor {...scope} intent={intent} close={()=>set(undefined)}/>}
  </Section>
}

type Panel={p:Biz;project:Project;editable:boolean}
type PlanIntent={plan?:PaymentPlan;cancel?:boolean}
function PlanEditor({p,project,close,plan,cancel}:Panel&PlanIntent&ModalProps){
  const cid=project.customer_id
  const [owner,setOwner]=useState(plan?.owner_id||p.ix.customer(cid)?.owner_id||p.state.user.id)
  const [token]=useState(submissionId)
  const limit=p.ix.bill(project).amount
  const available=collectionSchedule(p.ix.plans(project.id).filter(x=>x.id!==plan?.id),[],limit,today()).unplanned
  return <Form title={cancel?'取消分期':plan?'调整回款计划':'新增回款计划'} subtitle={project.title} close={close}
    label={cancel?'确认取消':'保存计划'} danger={cancel} submit={async data=>{
      await p.post('/payment-plans'+(plan?'/'+plan.id:''),{...data,request_id:token,action:cancel?'cancel':'save',
        updated_at:plan?.updated_at,owner_id:owner,project_id:project.id})
      close()
      p.toast(cancel?'计划已取消，原有流水保留':'回款计划已保存')
    }}>
    {cancel?<Notice tone="amber">{plan?.title} · {money(plan?.amount||0)} · {plan?.due_date} 到期</Notice>:<>
      <Input label="分期名称" name="title" required initial={plan?.title} placeholder="如 首付款、验收款、质保金" maxLength={300}/>
      <Pair>
        <Amount label="本期应收（元）" initial={plan?.amount}/>
        <Input label="约定回款日" type="date" name="due_date" required initial={plan?.due_date}/>
      </Pair>
      <Owner p={p} cid={cid} value={owner} set={setOwner}/>
      <Notice tone="blue">按合同总额排期，含已到账部分。本期可安排 {money(available)}。计划本身不会增加实收。</Notice>
    </>}
    {plan&&<Area name="reason" label={cancel?'取消原因':'调整原因'} rows={2} required maxLength={1000}/>}
  </Form>
}

export function Schedules(props:Panel){
  const {p,project,editable}=props
  const [intent,set]=useState<PlanIntent>()
  const plans=p.ix.plans(project.id)
  const cancelled=plans.filter(t=>t.cancelled)
  const calc=collectionSchedule(plans,p.ix.entries(project.id),p.ix.bill(project).amount,today())
  const manage=editable&&p.ix.manage
  return <Section title="回款计划" extra={manage&&<Button variant="soft" size="sm" icon={Plus} disabled={!calc.unplanned}
    onClick={()=>set({})}>新增分期</Button>}>
    {calc.rows.length?<div className="wf-caption">
      <span>已排期 {money(calc.scheduled)}</span>
      {!!calc.unplanned&&<span>未排期 {money(calc.unplanned)}</span>}
      {!!calc.overdue&&<Badge tone="red">逾期 {money(calc.overdue)}</Badge>}
    </div>:<NoData>尚未约定分期，未收余额不计逾期。</NoData>}
    {calc.rows.map(({plan,status,applied,left,designated,automatic})=><article key={plan.id} className="wf-item" data-plan={plan.id}>
      <div className="biz-between"><strong>{plan.title} · {money(plan.amount)}</strong>
        <Badge tone={left===0?'green':status==='overdue'?'red':status==='today'?'amber':'blue'}>
          {left===0?'已覆盖':(status==='overdue'?'逾期 ':status==='today'?'今天到期 ':'待收 ')+money(left)}</Badge></div>
      <div className="biz-small">{p.ix.userName(plan.owner_id)} 负责 · {plan.due_date} 到期 · 已覆盖 {money(applied)}</div>
      {(designated>0||automatic>0)&&<div className="biz-small">指定净额 {money(designated)} · 自动分配 {money(automatic)}</div>}
      {p.ix.entries(project.id).filter(e=>!e.archived&&e.plan_id===plan.id).map(e=>
        <button type="button" key={e.id} className="biz-text-link" onClick={()=>p.go('entries',e.id)}>
          {e.date} · {e.kind==='refund'?'退款':'回款'} · {e.number||'无单号'} · {money(e.amount)}
        </button>)}
      {plan.reason&&<div className="biz-small">调整原因 · {plan.reason}</div>}
      {manage&&<div className="biz-actions">
        <Button size="sm" variant="ghost" onClick={()=>set({plan})}>调整计划</Button>
        <Button size="sm" variant="ghost" onClick={()=>set({plan,cancel:true})}>取消分期</Button>
      </div>}
    </article>)}
    {!!calc.rows.length&&<div className="biz-small">先计算指定分期的净回款。未指定的部分按到期先后估算，退款和更正后重算。</div>}
    {!!cancelled.length&&<details className="wf-fold"><summary>已取消 {cancelled.length} 期</summary>
      {cancelled.map(x=><p key={x.id}>{x.title} · {money(x.amount)} · {x.reason}</p>)}</details>}
    {intent&&<PlanEditor {...props} {...intent} close={()=>set(undefined)}/>}
  </Section>
}

function AcceptanceForm({p,project,close,returned}:Panel&ModalProps&{returned:boolean}){
  const cid=project.customer_id
  const [owner,setOwner]=useState(p.ix.customer(cid)?.owner_id||p.state.user.id)
  const [ids,setIds]=useState<string[]>([])
  const [token]=useState(submissionId)
  const [stamp]=useState(project.updated_at)
  return <Form title={returned?'退回补件':'登记项目验收'} subtitle={project.title}
    label={returned?'创建补件任务':'验收通过并完成项目'} width={635} close={close} submit={async data=>{
      if(!returned)requireAttachments(ids)
      await p.post('/projects/'+project.id+'/acceptance',{...data,outcome:returned?'returned':'accepted',
        request_id:token,updated_at:stamp,owner_id:owner,version_id:ids[0]})
      close()
      p.toast(returned?'已退回，补件任务已安排':'项目已验收，未收款项继续跟踪')
    }}>
    <Pair>
      <Input label={returned?'退回人或单位':'验收人或单位'} name="contact" required maxLength={240}/>
      <Input label={returned?'退回日期':'验收日期'} name="date" type="date" initial={today()}
        min={p.ix.contract(project.contract_id)?.signed_date} max={today()} required/>
    </Pair>
    <Area label={returned?'补件要求':'验收说明'} name="note" required rows={3} maxLength={4000}/>
    {returned?<Pair>
      <Owner p={p} cid={cid} value={owner} set={setOwner}/>
      <Input type="date" label="补件截止日期" name="due_date" required/>
    </Pair>:<Notice tone="blue">请核对验收结论，选择本项目的回执或签字文件。完成项目后，仍可登记回款。</Notice>}
    <Attachments p={p} target={{customer_id:cid,project_id:project.id}} single projectOnly
      required={!returned} label={returned?'退回依据':'验收凭证'} ids={ids} set={setIds}/>
  </Form>
}

export function AcceptancePanel(props:Panel){
  const {p,project,editable}=props
  const [intent,set]=useState<'accept'|'return'>()
  const tasks=openTasks(p.ix.workByProject(project.id))
  const events=p.ix.reviews(project.id)
  const pending=p.ix.deliveries(project.id).filter(d=>!d.archived&&d.status!=='sent')
  const complete=project.status==='completed'
  const fix=tasks.find(t=>t.kind==='supplement')
  return <Section title="项目验收" extra={complete?<Badge tone={events[0]?.outcome==='accepted'?'green':'gray'}>
    {events[0]?.outcome==='accepted'?'已验收':'历史完成'}</Badge>:fix?<Badge tone="amber">待补件</Badge>:<Badge tone="blue">待验收</Badge>}>
    {!complete&&<div className="wf-stack">
      {tasks.length||pending.length?<div className="biz-small">还有 {tasks.length} 项任务待办理，{pending.length} 批交付待发送。办结后可验收。</div>:
        <div className="biz-small">凭客户确认记录验收。线下交付可直接上传签收凭证。</div>}
      {editable&&p.ix.manage&&<div className="biz-actions">
        <Button size="sm" variant="soft" icon={ClipboardCheck} disabled={!!tasks.length||!!pending.length}
          onClick={()=>set('accept')}>登记验收</Button>
        <Button size="sm" disabled={!!fix} onClick={()=>set('return')}>退回补件</Button>
      </div>}
    </div>}
    {complete&&!events.length&&<div className="biz-small">该项目沿用历史完成记录，尚无独立验收凭证。</div>}
    {events.map(e=><article key={e.id} className="wf-item">
      <div className="biz-between"><strong>{{accepted:'验收通过',returned:'退回补件',reopened:'重新开启'}[e.outcome]}</strong>
        <span className="biz-small">{e.date}</span></div>
      <div className="biz-small">{e.contact&&e.contact+' · '}{p.ix.userName(e.user_id)} 登记</div>
      {e.outcome!=='reopened'&&<p className="biz-pre">{e.note}</p>}
      {e.version_id&&<VersionReference p={p} id={e.version_id} compact/>}
    </article>)}
    {intent&&<AcceptanceForm {...props} close={()=>set(undefined)} returned={intent==='return'}/>}
  </Section>
}
