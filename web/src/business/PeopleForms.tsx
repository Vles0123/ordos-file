import {useState} from 'react'
import {submissionId} from './workflow'
import {Archive, ArchiveRestore, ArrowRight, ClipboardList, ShieldCheck, UserRoundPlus} from 'lucide-react'
import type {Contact, Customer, Followup, Opportunity} from '../types'
import {Avatar, Button, Empty, Modal} from '../ui'
import {Attachments} from './Attachments'
import {dateCN, today} from './common'
import {Amount, Area, Form, Input, Pair, Select, options} from './Form'
import {roleLabels, stageLabels} from './labels'
import {active, byLatest, byName, type Biz, type Edit, type Route} from './model'
import {Cell} from './Records'
import {Notice} from './Views'

type Props = {p:Biz;close:()=>void}
export function Prerequisite({p,close,title,description,action,to}:Props&{
  title:string;description:string;action:string;to:Route
}) {
  return <Modal onClose={close} title={title} width={450}>
    <Empty title={description} icon={ClipboardList} action={<Button variant="primary" icon={ArrowRight} onClick={()=>{close();p.go(...to)}}>{action}</Button>}/>
  </Modal>
}

export function CustomerForm({p,close,customer:c,kind:initial}:Props&{customer?:Customer;kind?:Customer['kind']}) {
  const [kind,setKind]=useState<Customer['kind']>(c?.kind||initial||'customer')
  const [owner,setOwner]=useState(c?.owner_id||p.state.user.id)
  const ownerEnabled=p.ix.isBoss||(!c&&p.ix.manage)
  const competitor=kind==='competitor'
  const name=competitor?'竞争对手':'客户'
  return <Form title={(c?'编辑':'新建')+name} close={close} width={628} icon={c?undefined:UserRoundPlus}
    label={c?'保存修改':'创建'+name} submit={async(data)=>{
      const payload:Record<string,string>={...data}
      if(c)payload.updated_at=c.updated_at
      if(!c)payload.kind=kind
      if(ownerEnabled||!c)payload.owner_id=owner
      const {id}=await p.post(c?'/customers/'+c.id:'/customers',payload)
      p.done(c?name+'档案已更新':name+'档案已创建',c?undefined:['customers',id])
    }}>
    <Pair>
      <Select label="档案类型" value={kind} set={setKind} disabled={!!c} required
        options={[['customer','客户'],['competitor','竞争对手']]}/>
      <Select label="负责人" value={owner} set={setOwner} disabled={!ownerEnabled} required
        options={p.state.users.map(u=>[u.id,u.name+' · '+roleLabels[u.role]])}/>
    </Pair>
    <Input name="name" label={name+'名称'} initial={c?.name} required autoFocus placeholder="请输入单位全称"/>
    <Pair>
      <Input name="industry" label="所属行业" initial={c?.industry} placeholder="如畜牧养殖"/>
      <Input name="phone" label="联系电话" initial={c?.phone} type="tel"/>
    </Pair>
    <Input name="address" label="联系地址" initial={c?.address}/>
    <Pair>
      <Area name="preference" label={competitor?'经营特点':'合作偏好'} initial={c?.preference}
        placeholder={competitor?'优势品种、常用渠道、竞标策略':'常用品种、采购周期、交付习惯'} rows={3}/>
      <Area name="recent_deal" label="最近成交" initial={c?.recent_deal} placeholder="成交时间、品种、规模等" rows={3}/>
    </Pair>
    <Area name="notes" label="备注" initial={c?.notes} rows={2}/>
    {!!c&&owner!==c.owner_id&&<Notice tone="amber">原负责人名下的未办任务和有效回款计划将交给新负责人。已办记录保留。原负责人若无其他授权，将失去访问权限。</Notice>}
  </Form>
}

export function AccessForm({p,close,customer:c}:Props&{customer:Customer}) {
  const candidates=p.state.users.filter(u=>u.role==='sales'&&u.id!==c.owner_id)
  const [ids,setIds]=useState(c.grant_ids.filter(id=>candidates.some(u=>u.id===id)))
  const removed=c.grant_ids.filter(id=>!ids.includes(id)).map(id=>p.ix.userName(id))
  return <Form title="客户授权" subtitle={c.name} close={close} label="保存授权" icon={ShieldCheck} disabled={!candidates.length&&!c.grant_ids.length}
    submit={async()=>{
      await p.post('/customers/'+c.id+'/grants',{user_ids:ids,updated_at:c.updated_at})
      p.done('授权已更新')
    }}>
    <Notice tone="blue">负责人 {p.ix.userName(c.owner_id)}、老板及综合管理默认可访问。可在这里额外授权销售查看和维护档案、跟进及合同，查看关联项目、票款与交付。</Notice>
    {candidates.length?
      <div className="biz-select-users">{candidates.map(u=>
        <label key={u.id}>
          <Cell title={u.name} subtitle={'销售 · '+u.username} icon={<Avatar name={u.name}/>}/>
          <input type="checkbox" checked={ids.includes(u.id)}
            onChange={e=>setIds(e.target.checked?[...ids,u.id]:ids.filter(id=>id!==u.id))}/>
        </label>)}</div>:
      <p className="biz-small">当前没有其他可授权的销售账号。</p>}
    {!!removed.length&&<Notice tone="amber">保存后将取消 {removed.join('、')} 的额外授权。</Notice>}
  </Form>
}

export function ContactForm({p,close,customerId,contact:c}:Props&{customerId:string;contact?:Contact}) {
  return <Form title={c?'编辑联系人':'新增联系人'} subtitle={p.ix.customerName(customerId)}
    close={close} label={c?'保存修改':'添加联系人'} submit={async data=>{
      await p.post(c?'/contacts/'+c.id:'/contacts',c?data:{...data,customer_id:customerId})
      p.done(c?'联系人已更新':'联系人已添加')
    }}>
    <Pair>
      <Input name="name" label="姓名" initial={c?.name} autoFocus required/>
      <Input name="position" label="职务" initial={c?.position}/>
    </Pair>
    <Pair>
      <Input name="phone" label="电话" initial={c?.phone} type="tel"/>
      <Input name="email" label="电子邮箱" initial={c?.email} type="email"/>
    </Pair>
    <Area name="notes" label="备注" initial={c?.notes} rows={2} placeholder="沟通偏好、负责事项等"/>
  </Form>
}

export function OpportunityForm({p,close,customerId,opportunity:o}:Props&{customerId?:string;opportunity?:Opportunity}) {
  const [token]=useState(submissionId)
  const customers=p.state.customers.filter(c=>active(c)&&c.kind==='customer').sort(byName)
  const [customer,setCustomer]=useState(o?.customer_id||customerId||'')
  const [stage,setStage]=useState<Opportunity['stage']>(o?.stage||'lead')
  if(!customers.length)return <Prerequisite p={p} close={close} title="新建商机" description="先在客户档案中创建一位客户" action="创建客户" to={['customers','','new']}/>
  return <Form title={o?'编辑商机':'新建商机'} close={close} label={o?'保存修改':'创建商机'}
    submit={async data=>{
      const payload={...data,stage,amount:Number(data.amount||0),updated_at:o?.updated_at,request_id:token}
      const {id}=await p.post(o?'/opportunities/'+o.id:'/opportunities',o?payload:{...payload,customer_id:customer})
      p.done(o?'商机已更新':'商机已创建',o?undefined:['opportunities',id])
    }}>
    <Select label="关联客户" value={customer} set={setCustomer} placeholder="请选择客户" required disabled={!!o||!!customerId}
      options={customers.map(c=>[c.id,c.name])}/>
    <Input name="title" label="商机名称" placeholder="如冬储羊草采购" initial={o?.title} autoFocus={!!customer} required/>
    <Pair>
      <Select label="商机阶段" value={stage} set={setStage} required disabled={o?.stage==='won'}
        options={options(stageLabels).filter(([v])=>(v!=='won'||o?.stage==='won')&&(v!=='lead'||!o||!p.ix.leadPath(o.id)?.qualified_at))}/>
      <Amount label="预计金额（元）" initial={o?.amount||undefined} allowZero/>
    </Pair>
    <Input type="date" name="next_date" label="下次跟进" initial={o?.next_date}/>
    <Area label="需求与备注" name="notes" initial={o?.notes}/>
    <Notice tone={stage==='lost'?'amber':'blue'}>
      {stage==='lost'?'失单期间暂停新建、审批与签约。重新推进时可在这里调整阶段。':'首份合同确认签约后，商机自动计为已转化。后续签约不会重复计数。'}
    </Notice>
  </Form>
}

export function FollowupForm({p,close,customerId,opportunityId,followup:f}:Props&{
  customerId:string;opportunityId?:string;followup?:Followup
}) {
  const [opportunity,setOpportunity]=useState(f?.opportunity_id||opportunityId||'')
  const [ids,set]=useState<string[]>(f?.version_ids||[])
  const opportunities=p.ix.opportunities(customerId).filter(active).sort(byLatest)
  const competitor=p.ix.customer(customerId)?.kind==='competitor'
  // Keep the attribution visible in the original record and in text searches.
  const prior=competitor&&f?.body.match(/^【(待核实|已核实|销售判断)】(\d{4}-\d\d-\d\d)　来源　([^\n]*)\n([\s\S]*)$/)
  const [confidence,setConfidence]=useState<string>(prior?prior[1]:'待核实')
  const saved=competitor?'记录动态':'记录跟进'
  const [reschedule,setReschedule]=useState(false)
  const [origin]=useState(()=>f?.opportunity_id?p.ix.opportunity(f.opportunity_id):undefined)
  const canReschedule=origin&&f?.next_date&&origin.next_date===f.next_date&&origin.stage!=='won'&&origin.stage!=='lost'
  return <Form title={competitor?(f?'更正竞争对手动态':'记录竞争对手动态'):(f?'更正跟进记录':'写跟进')}
    subtitle={p.ix.customerName(customerId)} close={close} width={646} label={f?'保存更正':saved}
    submit={async data=>{
      if(!data.body)throw new Error('请填写本次记录的内容')
      const {source,source_date,body,next_date}=data
      if(competitor&&confidence==='已核实'&&!source)throw new Error('请为已核实的信息补充来源')
      const record=competitor?'【'+confidence+'】'+source_date+'　来源　'+(source||'未填写')+'\n'+body:body
      const payload={body:record,next_date,version_ids:ids,updated_at:f?.updated_at,
        reschedule:!!canReschedule&&reschedule,opportunity_updated_at:origin?.updated_at}
      await p.post(f?'/followups/'+f.id:'/followups',f?payload:{...payload,customer_id:customerId,opportunity_id:opportunity})
      p.done(f?'记录已更正':competitor?'动态已记录':'跟进已记录')
    }}>
    {!!opportunities.length&&<Select label="关联商机" value={opportunity} set={setOpportunity} disabled={!!f||!!opportunityId}
      placeholder="只记录在客户档案" options={opportunities.map(o=>[o.id,o.title])}/>}
    {competitor&&<>
      <Pair>
        <Select label="信息性质" value={confidence} set={setConfidence} options={[
          ['待核实','待核实'],['已核实','已核实（人工记录）'],['销售判断','销售判断'],
        ]}/>
        <Input type="date" name="source_date" label="信息日期" initial={prior?prior[2]:dateCN(f?.created_at)||today()} required/>
      </Pair>
      <Input name="source" label="信息来源" required={confidence==='已核实'}
        initial={prior&&prior[3]!=='未填写'?prior[3]:''} placeholder="公开公告、招标材料或沟通对象等"/>
    </>}
    <Area name="body" label={competitor?'动态内容':'跟进内容'} required initial={prior?prior[4]:f?.body} rows={4}
      placeholder={competitor?'记录成交规模、价格动向，以及仍待证实的情况':'记录沟通结论、待确认的问题和后续安排'}/>
    <Input type="date" name="next_date" label="下次跟进" initial={f?.next_date} hint={opportunity?(f?'默认只更正历史记录。已指派的任务请在任务中改期。':'填写日期后将同步更新商机的跟进计划。'):undefined}/>
    {canReschedule&&<label className="biz-check"><input type="checkbox" checked={reschedule} onChange={e=>setReschedule(e.target.checked)}/>
      同时调整商机的下次跟进日期（当前为 {origin.next_date}）</label>}
    <Attachments p={p} target={{customer_id:customerId,opportunity_id:opportunity||undefined}} ids={ids} set={set}/>
  </Form>
}

export function ArchiveForm({p,close,entity,item,title}:Props&Extract<Edit,{type:'archive'}>) {
  const restore=item.archived
  const verb=restore?'恢复':'归档'
  const message=entity==='entries'?'票款汇总会随之重新计算。':
    entity==='contracts'?'历史签约及转化记录会保留。':
    entity==='deliveries'?'留档邮件及其附件版本会保留。':''
  return <Form title={verb+'记录'} close={close} label={'确认'+verb} icon={restore?ArchiveRestore:Archive} danger={!restore} width={466}
    submit={async data=>{
      if(!data.reason)throw new Error('请说明操作原因')
      await p.post('/archive',{entity,id:item.id,archived:!restore,reason:data.reason})
      p.done('记录已'+verb)
    }}>
    <p className="biz-pre">确定要{verb}「{title}」吗？</p>
    <Notice tone={restore?'blue':'amber'}>{restore?'恢复后重新显示在在用列表。':'归档后记录为只读，可在已归档列表中恢复。'}{message}</Notice>
    <Area label={verb+'原因'} required name="reason" rows={2} placeholder="将写入审计记录"/>
  </Form>
}
