import {useState} from 'react'
import {Commitments} from './Commitments'
import {ProfilePanel} from '../research/VisitPanel'
import {tagsOf} from '../research/fields'
import {ScanText,CalendarRange} from 'lucide-react'
import {ChevronRight, CirclePlus, Mail, Pencil, Phone, Plus, ShieldCheck, UserPlus} from 'lucide-react'
import type {Contact, Customer} from '../types'
import {Avatar, Badge, Button, PageTitle, money} from '../ui'
import {dateCN, matches, when} from './common'
import {roleLabels, stageLabels, stageTone, projectLabels, projectTone} from './labels'
import {active, byLatest, byName, type Biz} from './model'
import {Cell, Find, Records, Segments} from './Records'
import {
  ArchiveButton, ArchivedNote, Back, DetailTitle, FileRows, Info, Missing,
  NoData, OnlyArchived, OpenRow, Section, Tabs, Timeline,
} from './Views'

export function Customers({p}:{p:Biz}) {
  const [kind,setKind]=useState<Customer['kind']>('customer')
  const [owner,setOwner]=useState('')
  const [query,setQuery]=useState('')
  const [archived,setArchived]=useState(false)
  if(p.id){
    const c=p.ix.customer(p.id)
    return c?<CustomerDetail p={p} c={c}/>:<Missing p={p} page="customers" label="客户档案"/>
  }
  const {ix}=p
  const all=p.state.customers.filter(c=>c.archived===archived)
  const name=kind==='customer'?'客户':'竞争对手'
  const customers=all.filter(c=>c.kind===kind&&(!owner||owner===c.owner_id))
    .filter(c=>matches(query,c.name,c.industry,c.address,c.phone,c.notes,c.preference,c.recent_deal,ix.userName(c.owner_id),
      ...Object.values(p.state.profiles[c.id]?.values||{}),...ix.contacts(c.id).filter(active).flatMap(u=>[u.name,u.phone,u.email,u.position])))
    .sort(byLatest)
  const owners=p.state.users.filter(u=>p.state.customers.some(c=>c.owner_id===u.id))
  const contact=(c:Customer)=>ix.contacts(c.id).find(active)
  const followup=(c:Customer)=>ix.followups(c.id).filter(active).sort((a,b)=>b.created_at.localeCompare(a.created_at))[0]
  return <>
    <PageTitle title="客户档案" subtitle={ix.manage?'集中查看客户、联系人与竞争对手的业务往来。':'查看本人负责及已获授权的客户和竞争对手。'}
      actions={<>{kind==='customer'&&<Button icon={ScanText} onClick={()=>p.go('survey')}>导入调研表</Button>}<Button icon={Plus} variant="primary" onClick={()=>p.edit({type:'customer',kind})}>新建{name}</Button></>}/>
    <section className="panel biz-list">
      <div className="biz-toolbar">
        <Segments label="档案类型" value={kind} onChange={setKind} options={[
          {value:'customer',label:'客户',count:all.filter(c=>c.kind==='customer').length},
          {value:'competitor',label:'竞争对手',count:all.filter(c=>c.kind==='competitor').length},
        ]}/>
        <div className="biz-filters">
          <Find value={query} setValue={setQuery} label="搜索客户、标签、需求或电话"/>
          {owners.length>1&&<select className="control biz-filter" value={owner} aria-label="负责人" onChange={e=>setOwner(e.target.value)}>
            <option value="">全部负责人</option>
            {owners.map(u=><option key={u.id} value={u.id}>{u.name}</option>)}
          </select>}
          <OnlyArchived value={archived} onChange={setArchived}/>
        </div>
      </div>
      <Records<Customer> rows={customers} onOpen={c=>p.go('customers',c.id)} rowLabel={c=>c.name}
        key={[kind,owner,query,archived].join('-')}
        empty={query||owner?'没有匹配的记录，请调整搜索条件。':archived?'暂无已归档的'+name:'暂无'+name+'，可先新建一条档案。'}
        cols={[
          {title:name+'名称',width:'29%',sort:c=>c.name,cell:c=><Cell title={c.name} subtitle={tagsOf(p.state.profiles[c.id]?.values.tags||'').slice(0,3).join(' · ')||c.industry||c.address||'未填写行业'} icon={<Avatar name={c.name} size={36}/>}/>},
          {title:'联系人',sort:c=>contact(c)?.name||'',cell:c=>{
            const person=contact(c)
            return person?<Cell title={person.name} subtitle={person.phone||person.email||person.position}/>:c.phone||'—'
          }},
          {title:'负责人',sort:c=>ix.userName(c.owner_id),cell:c=>ix.userName(c.owner_id)},
          kind==='customer'?
            {title:'商机 / 项目',sort:c=>ix.opportunities(c.id).filter(active).length,cell:c=>
              <span className="biz-numbers">{ix.opportunities(c.id).filter(active).length}<span> / </span>{ix.projects(c.id).filter(active).length}</span>}:
            {title:'经营特点',cell:c=><span className="biz-ellip" title={c.preference}>{c.preference||'—'}</span>},
          {title:'最近跟进',sort:c=>followup(c)?.created_at||'',cell:c=>{
            const last=followup(c)
            return last?<Cell title={dateCN(last.created_at)} subtitle={last.body}/>:<span className="biz-small">暂无记录</span>
          }},
          {title:'',width:'34px',cell:()=> <ChevronRight size={16} className="biz-chevron"/>},
        ]}/>
    </section>
  </>
}

type CustomerTab='visits'|'profile'|'contacts'|'projects'|'files'
function CustomerDetail({p,c}:{p:Biz;c:Customer}) {
  const [tab,setTab]=useState<CustomerTab>(p.action==='visits'&&c.kind==='customer'?'visits':'profile')
  const {ix}=p
  const competitor=c.kind==='competitor'
  const docs=ix.documents(c.id).filter(active).sort(byLatest)
  const projects=ix.projects(c.id).filter(active).sort(byLatest)
  const opportunities=ix.opportunities(c.id).filter(active).sort(byLatest)
  const contacts=ix.contacts(c.id).filter(active)
  const owner=ix.user(c.owner_id)
  const recent=p.state.contracts.filter(x=>x.customer_id===c.id&&x.status==='signed'&&!x.archived)
    .sort((a,b)=>b.signed_date.localeCompare(a.signed_date))[0]
  const extra=c.grant_ids.map(ix.userName)
  const tabs:Array<[CustomerTab,string,number?]>=[['profile',competitor?'档案与动态':'档案与跟进'],['contacts','联系人',contacts.length]]
  if(!competitor)tabs.splice(1,0,['visits','企业调研',p.state.profiles[c.id]?.count||0])
  if(!competitor)tabs.push(['projects','商机与项目',opportunities.length+projects.length])
  tabs.push(['files','关联文件',docs.length])
  return <>
    <Back p={p} page="customers" title="客户档案"/>
    <DetailTitle title={c.name} status={<Badge tone={competitor?'amber':'blue'}>{competitor?'竞争对手':'客户'}</Badge>}
      subtitle={[c.industry,ix.userName(c.owner_id)+' 负责','建档于 '+dateCN(c.created_at)].filter(Boolean).join(' · ')}
      actions={<>
        <ArchiveButton p={p} entity="customers" item={c} title={c.name} small/>
        {!c.archived&&<>
          {!competitor&&<Button icon={ScanText} onClick={()=>p.go('survey',c.id)}>导入调研表</Button>}
          {ix.isBoss&&<Button icon={ShieldCheck} onClick={()=>p.edit({type:'access',customer:c})}>授权</Button>}
          <Button icon={Pencil} onClick={()=>p.edit({type:'customer',customer:c})}>编辑</Button>
          {!competitor?
            <Button variant="primary" icon={Plus} onClick={()=>p.edit({type:'opportunity',customerId:c.id})}>新建商机</Button>:
            <Button variant="primary" icon={Plus} onClick={()=>p.edit({type:'followup',customerId:c.id})}>记录动态</Button>}
        </>}
      </>}/>
    <ArchivedNote item={c}/>
    <Tabs value={tab} set={setTab} items={tabs}/>
    {tab==='visits'&&<ProfilePanel p={p} c={c}/>}
    {tab==='profile'&&<div className="biz-split">
      <div className="biz-stack">
        {!competitor&&p.state.profiles[c.id]&&<ProfilePanel p={p} c={c} compact more={()=>setTab('visits')}/>}
        <Section title="档案信息" extra={<button className="nx-link" onClick={()=>p.go('timeline',c.id,'customer')}><CalendarRange size={14}/> 业务历程</button>}>
          <Info items={[
            ['负责人',owner?owner.name+' · '+roleLabels[owner.role]:'—'],
            ...(ix.isBoss?[['额外授权',extra.join('、')||'无'] as [string,string]]:[]),
            ['联系电话',c.phone],['联系地址',c.address],[competitor?'经营特点':'合作偏好',c.preference],
            ['最近成交',c.recent_deal],['备注',c.notes],
          ]}/>
        </Section>
        {recent&&<Section title="最近签约">
          <OpenRow title={recent.title} subtitle={recent.signed_date+' · '+money(recent.amount)} onOpen={()=>p.go('contracts',recent.id)}/>
        </Section>}
        <Section title="联系人" extra={<Button size="sm" variant="ghost" onClick={()=>setTab('contacts')}>全部 {contacts.length}<ChevronRight size={14}/></Button>}>
          {contacts.length?contacts.slice(0,3).map(person=>
            <OpenRow key={person.id} title={[person.name,person.position].filter(Boolean).join(' · ')}
              subtitle={person.phone||person.email||'暂无联系方式'} onOpen={()=>setTab('contacts')}/>
          ):!c.archived?<Button icon={UserPlus} size="sm" variant="soft" onClick={()=>p.edit({type:'contact',customerId:c.id})}>新增联系人</Button>:<NoData>暂无联系人</NoData>}
        </Section>
      </div>
      <div className="biz-stack">
        {!competitor&&<Commitments p={p} cid={c.id} editable={!c.archived}/>}
        <Timeline p={p} customerId={c.id} canEdit={!c.archived}/>
      </div>
    </div>}
    {tab==='contacts'&&<ContactList p={p} c={c}/>}
    {tab==='projects'&&<div className="biz-split even">
      <Section title={'商机 · '+opportunities.length} extra={!c.archived&&<Button variant="soft" size="sm" icon={CirclePlus}
        onClick={()=>p.edit({type:'opportunity',customerId:c.id})}>新建商机</Button>}>
        {opportunities.length?opportunities.map(o=><OpenRow key={o.id} title={o.title} subtitle={money(o.amount)+' · '+when(o.updated_at)}
          extra={<Badge tone={stageTone[o.stage]}>{stageLabels[o.stage]}</Badge>} onOpen={()=>p.go('opportunities',o.id)}/>):<NoData>暂无关联商机</NoData>}
      </Section>
      <Section title={'项目 · '+projects.length}>
        {projects.length?projects.map(x=><OpenRow key={x.id} title={x.title} subtitle={ix.contract(x.contract_id)?.number}
          extra={<Badge tone={projectTone[x.status]}>{projectLabels[x.status]}</Badge>} onOpen={()=>p.go('projects',x.id)}/>):<NoData>确认合同签约后，这里将显示对应的项目。</NoData>}
      </Section>
    </div>}
    {tab==='files'&&<FileRows p={p} docs={docs} target={{customer_id:c.id}} canEdit={!c.archived}/>}
  </>
}

function ContactList({p,c}:{p:Biz;c:Customer}) {
  const [archived,setArchived]=useState(false)
  const contacts=p.ix.contacts(c.id).filter(person=>archived===person.archived).sort(byName)
  return <Section title={'联系人 · '+contacts.length} extra={<div className="biz-actions">
    <OnlyArchived value={archived} onChange={setArchived}/>
    {!c.archived&&<Button size="sm" variant="soft" icon={Plus} onClick={()=>p.edit({type:'contact',customerId:c.id})}>新增联系人</Button>}
  </div>}>
    {contacts.length?<div className="biz-contact-grid">{contacts.map((person:Contact)=>
      <article className="biz-contact" key={person.id}>
        <div className="biz-between">
          <Cell icon={<Avatar name={person.name}/>} title={person.name} subtitle={person.position}/>
          {!c.archived&&<div className="biz-actions">
            {!person.archived&&<Button size="sm" variant="ghost" icon={Pencil} onClick={()=>p.edit({type:'contact',customerId:c.id,contact:person})}>编辑</Button>}
            <ArchiveButton small p={p} item={person} title={person.name} entity="contacts"/>
          </div>}
        </div>
        <div className="biz-inline"><Phone size={15}/>{person.phone||'—'}</div>
        <div className="biz-inline"><Mail size={15}/>{person.email||'—'}</div>
        {person.notes&&<p className="biz-pre">{person.notes}</p>}
      </article>
    )}</div>:<NoData>{archived?'没有归档的联系人':'还未记录联系人'}</NoData>}
  </Section>
}
