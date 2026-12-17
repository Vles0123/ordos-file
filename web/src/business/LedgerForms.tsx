import {useState} from 'react'
import {Banknote, Mail, MailCheck, Send} from 'lucide-react'
import type {Delivery, Entry} from '../types'
import {Button, money, sizeText} from '../ui'
import {Attachments} from './Attachments'
import {submissionId} from './workflow'
import {textError,today} from './common'
import {Amount, Area, Form, Input, Pair, Select, options, requireAttachments} from './Form'
import {entryLabels} from './labels'
import {active, byLatest, type Biz} from './model'
import {Prerequisite} from './PeopleForms'
import {Info, Notice, VersionReference} from './Views'

type Props={p:Biz;close:()=>void}
function ProjectSelector({p,value,onChange,locked,delivery}:{
  p:Biz;value:string;onChange:(v:string)=>void;locked:boolean;delivery?:boolean
}) {
  return <Select label="关联项目" value={value} set={onChange} required disabled={locked} placeholder="请选择项目"
    options={p.state.projects.filter(project=>p.ix.projectOpen(project.id)&&(!delivery||project.status!=='completed')).sort(byLatest).map(project=>
      [project.id,project.title+' · '+p.ix.customerName(project.customer_id)])}/>
}
function NoProject({p,close}:Props) {
  return <Prerequisite p={p} close={close} title="暂无可用项目" description="合同完成实际签约登记后自动立项" action="前往合同" to={['contracts']}/>
}

export function EntryForm({p,close,entry:e,projectId,kind:initial}:Props&{entry?:Entry;projectId?:string;kind?:Entry['kind']}) {
  const [token]=useState(submissionId)
  const [project,setProject]=useState(e?.project_id||projectId||'')
  const [kind,setKind]=useState<Entry['kind']>(e?.kind||initial||'payment')
  const [plan,setPlan]=useState(e?.plan_id||'')
  const [duplicate,setDuplicate]=useState('')
  const plans=p.ix.plans(project).filter(x=>!x.cancelled).sort((a,b)=>a.due_date.localeCompare(b.due_date))
  const [ids,setIds]=useState<string[]>(e?.version_ids||[])
  const selected=p.ix.project(project)
  const bill=selected&&p.ix.bill(selected)
  const label=entryLabels[kind]
  if(!p.state.projects.some(project=>p.ix.projectOpen(project.id)))return <NoProject p={p} close={close}/>
  return <Form title={(e?'更正':'登记')+label} close={close} width={630} label={e?'保存更正':'确认登记'} icon={Banknote}
    submit={async data=>{
      const check=JSON.stringify([project,kind,data.date,data.amount,plan])
      const {separate,...fields}=data
      const confirmed=!e&&!data.number&&separate===check
      const payload={...fields,kind,amount:Number(data.amount),version_ids:ids,request_id:token,
        updated_at:e?.updated_at,plan_id:kind==='invoice'?'':plan,confirm_separate:confirmed}
      if(!e&&!data.number&&!confirmed&&p.ix.entries(project).some(row=>!row.archived&&row.kind===kind&&
          row.date===data.date&&row.amount===Number(data.amount)&&!row.number)){
        setDuplicate(check)
        throw new Error('已有同日同金额的无单号记录，请核实流水或勾选下方的独立交易确认。')
      }
      const {id}=await p.post(e?'/entries/'+e.id:'/entries',e?payload:{...payload,project_id:project}).catch(error=>{
        if(textError(error).includes('同日同金额的无单号记录'))setDuplicate(check)
        throw error
      })
      p.done(label+(e?'已更正':'已登记'),!e&&p.page==='entries'?['entries',id]:undefined)
    }}>
    <ProjectSelector p={p} value={project} onChange={v=>{setProject(v);setIds([]);setPlan('')}} locked={!!e||!!projectId}/>
    <Pair>
      <Select label="票款类型" value={kind} set={v=>{setKind(v);setPlan('')}} required options={options(entryLabels)}/>
      <Input type="date" label={label+'日期'} required name="date" initial={e?.date||today()}/>
    </Pair>
    <Pair>
      <Amount label={label+'金额（元）'} initial={e?.amount}/>
      <Input name="number" label={kind==='invoice'?'发票号码':'流水号'} initial={e?.number} hint="同类单号不可重复登记"/>
    </Pair>
    {kind!=='invoice'&&!!plans.length&&<Select label="流水归属" value={plan} set={setPlan}
      placeholder="自动分配 · 优先覆盖较早到期的分期" hint={kind==='refund'?'选择与原回款相同的归属。':'指定某一期时，整笔金额计入该期。跨期到账可选自动分配。'}
      options={plans.map(t=>[t.id,t.title+' · '+t.due_date+' · '+money(t.amount)])}/>}
    {duplicate&&<label className="biz-check"><input key={duplicate} type="checkbox" name="separate" value={duplicate}/>我已核对，这是另一笔独立交易</label>}
    {bill&&<Notice tone={kind==='refund'?'amber':'blue'}>
      {kind==='refund'?'退款按正数登记，冲减回款。当前净回款 '+money(bill.net)+'。':
        kind==='invoice'?'合同金额 '+money(bill.amount)+'，当前已开票 '+money(bill.invoice)+'。':
          '合同金额 '+money(bill.amount)+'，当前净回款 '+money(bill.net)+'。'}
    </Notice>}
    <Attachments key={'entry-'+project} p={p} target={{customer_id:selected?.customer_id,project_id:project}}
      label={kind==='invoice'?'发票附件':'凭证附件'} ids={ids} set={setIds}/>
    <Area label="备注" name="note" initial={e?.note} rows={2} placeholder={kind==='refund'?'退款事由及对应回款':'可注明用途、关联批次或更正原因'}/>
  </Form>
}

export function DeliveryForm({p,close,delivery:d,projectId}:Props&{delivery?:Delivery;projectId?:string}) {
  const [project,setProject]=useState(d?.project_id||projectId||'')
  const [ids,setIds]=useState<string[]>(d?.version_ids||[])
  const [email,setEmail]=useState(d?.to_email||'')
  const selected=p.ix.project(project)
  const contacts=p.ix.contacts(selected?.customer_id||'').filter(c=>active(c)&&c.email)
  const local=p.state.config.mail_mode==='local'
  if(selected?.status==='completed'||!p.state.projects.some(project=>p.ix.projectOpen(project.id)&&project.status!=='completed'))
    return <Prerequisite p={p} close={close} title="暂无可交付项目" description="完成验收后如需补充交付，请先重新开启项目。" action="前往项目" to={['projects']}/>
  return <Form title={d?'编辑交付批次':'新建交付批次'} subtitle="保存草稿后，核对收件人与版本，再确认发送。"
    close={close} width={678} label="保存草稿" icon={Mail} submit={async data=>{
      requireAttachments(ids)
      const payload={...data,to_email:email.trim(),version_ids:ids}
      const {id}=await p.post(d?'/deliveries/'+d.id:'/deliveries',d?{...payload,updated_at:d.updated_at}:{...payload,project_id:project})
      p.done('交付草稿已保存',['deliveries',id])
    }}>
    <ProjectSelector delivery p={p} value={project} onChange={v=>{setProject(v);setIds([]);setEmail('')}} locked={!!d||!!projectId}/>
    <Input name="title" label="批次名称 / 邮件主题" required initial={d?.title} placeholder="如第二批交付 · 检测报告及签收单"/>
    <Pair>
      <label className="nx-field"><span className="nx-field-label">收件邮箱<b> *</b></span>
        <input type="email" className="control" required value={email} onChange={e=>setEmail(e.target.value)} placeholder="请输入收件地址"/>
      </label>
      <Input name="due_date" type="date" label="计划交付日期" initial={d?.due_date}/>
    </Pair>
    {!!contacts.length&&<div className="biz-inline biz-recipients"><span className="biz-small">常用联系人</span>{contacts.map(c=>
      <Button key={c.id} size="sm" variant={c.email===email?'soft':'secondary'} onClick={()=>setEmail(c.email)}>
        {c.name} · {c.email}
      </Button>)}</div>}
    <Area name="body" label="邮件正文" initial={d?.body} rows={3} placeholder="如留空，将发送「请查收随附交付文件。」"/>
    <Attachments key={'delivery-'+project} p={p} label="交付附件" required target={{customer_id:selected?.customer_id,project_id:project}} ids={ids} set={setIds}/>
    <Notice tone={local?'blue':'amber'}>自动抄送留档至 {p.state.config.cc_email}。{local?'当前为本地演示，确认发送后只生成邮件凭证，不对外投递。':'当前使用 SMTP，确认发送后将实际对外投递。'}</Notice>
  </Form>
}

export function SendForm({p,close,delivery:d}:Props&{delivery:Delivery}) {
  const [checked,setChecked]=useState(false)
  const local=p.state.config.mail_mode==='local'
  const size=d.version_ids.reduce((n,id)=>n+(p.ix.version(id)?.size||0),0)
  const changed=d.version_ids.some(id=>!p.ix.isLatest(id))
  const filenames=d.version_ids.map(id=>p.ix.version(id)?.name)
  const duplicates=new Set(filenames).size<filenames.length
  const project=p.ix.project(d.project_id)
  const contract=project&&p.ix.contract(project.contract_id)
  const bound=contract&&p.ix.version(contract.version_id)
  const other=bound&&d.version_ids.find(id=>id!==bound.id&&p.ix.version(id)?.document_id===bound.document_id)
  const current=p.state.deliveries.find(row=>row.id===d.id)
  const stale=current?.updated_at!==d.updated_at||current?.status!=='draft'||
    p.state.config.cc_email!==d.cc_email||p.state.config.mail_mode!==d.mode
  const allowed=!stale&&d.version_ids.every(id=>!!p.ix.version(id))&&d.version_ids.length>0
  return <Form title={local?'确认模拟发送':'确认对外发送'} subtitle={d.title} close={close} width={632}
    label={local?'模拟发送并留档':'发送邮件并留档'} icon={local?MailCheck:Send}
    disabled={!allowed||!checked}
    submit={async()=>{
      if(!checked||!allowed)throw new Error('请确认已核对收件人和全部附件')
      try {
        await p.post('/deliveries/'+d.id+'/send',{version_ids:d.version_ids,updated_at:d.updated_at})
      } catch(err) {
        // A failed SMTP call can already have left a failed/sending record server-side.
        await p.refresh().catch(()=>undefined)
        throw err
      }
      p.done(local?'模拟邮件已留档，未对外投递':'邮件已提交至发件服务器并留档',['deliveries',d.id])
    }}>
    {stale&&<Notice tone="amber">发件状态或配置已变化。请关闭窗口，核对最新记录后再操作。</Notice>}
    <Notice tone={local?'blue':'amber'}>
      {local?'本地演示模式。生成可下载的原始邮件，不会向收件人或抄送地址投递。':'SMTP 模式。邮件将实际发送到以下地址，发件后无法更改附件。'}
    </Notice>
    <Info items={[
      ['项目',p.ix.project(d.project_id)?.title],['收件人',d.to_email],['自动抄送',d.cc_email],
      ['邮件正文',d.body||'请查收随附交付文件。'],
    ]}/>
    <div className="biz-files">
      <strong>固定附件 · {d.version_ids.length} 个 · {sizeText(size)}</strong>
      {d.version_ids.map(id=><VersionReference p={p} id={id} key={id}/>)}
    </div>
    {changed&&<Notice tone="amber">有附件已更新。此批次仍将发送上方列出的指定版本，若要替换，请返回编辑草稿。</Notice>}
    {duplicates&&<Notice tone="amber">所选附件里有同名文件，请确认是否确需同时发出。</Notice>}
    {bound&&other&&<Notice tone="amber">合同附件与获批版本不同。<Button variant="ghost" size="sm" onClick={()=>p.openFile(other,'diff',bound.id)}>对比获批 V{bound.version}</Button></Notice>}
    <label className="biz-check"><input type="checkbox" checked={checked} onChange={e=>setChecked(e.target.checked)}/>我已核对收件人、抄送地址及附件版本</label>
  </Form>
}
