import {useState} from 'react'
import {ArrowDownLeft, ArrowUpRight, ChevronRight, CreditCard, FileText, Pencil, Plus, ReceiptText, Wallet} from 'lucide-react'
import type {Entry, Project} from '../types'
import {Badge, Button, Money, PageTitle, money} from '../ui'
import {matches, when} from './common'
import {entryLabels, entryTone} from './labels'
import {balance, byLatest, type Biz} from './model'
import {Cell, Find, Records, Segments, type Column} from './Records'
import {
  ArchiveButton, ArchivedNote, Back, DetailTitle, HistoryRows, Info, LinkButton, Missing,
  NoData, Notice, OnlyArchived, Section, Stats, VersionReference, YearFilter,
} from './Views'

type Kind='all'|Entry['kind']
const entryIcons={invoice:ReceiptText,payment:ArrowDownLeft,refund:ArrowUpRight}
const amount=(e:Entry)=>e.kind==='refund'?-e.amount:e.amount

export function Entries({p}:{p:Biz}) {
  if(!p.id)return <EntryList p={p}/>
  const e=p.state.entries.find(x=>x.id===p.id)
  return e?<EntryDetail p={p} e={e}/>:<Missing p={p} page="entries" label="票款记录"/>
}

export function EntryButtons({p,projectId}:{p:Biz;projectId?:string}) {
  if(!p.ix.manage||projectId&&!p.ix.projectOpen(projectId))return null
  return <div className="biz-actions">
    {(['refund','invoice','payment'] as const).map(kind=>
      <Button key={kind} variant={kind==='payment'?'primary':'secondary'} size={projectId?'sm':'md'}
        icon={kind==='payment'?Plus:entryIcons[kind]} onClick={()=>p.edit({type:'entry',projectId,kind})}>登记{entryLabels[kind]}</Button>
    )}
  </div>
}

export function EntryList({p,project}:{p:Biz;project?:Project}) {
  const [query,setQuery]=useState('')
  const [year,setYear]=useState('')
  const [archived,setArchived]=useState(false)
  const [kind,setKind]=useState<Kind>('all')
  const {ix}=p
  const scoped=project?ix.entries(project.id):p.state.entries
  const all=scoped.filter(e=>(e.archived||!project&&!ix.projectOpen(e.project_id))===archived&&e.date.startsWith(year))
  const bill=balance(0,all)
  const conflicts=scoped.filter(e=>p.state.entry_conflicts?.includes(e.id))
  const projectName=(e:Entry)=>ix.project(e.project_id)?.title||'项目不可见'
  const rows=all.filter(e=>(kind==='all'||kind===e.kind)&&matches(query,e.number,e.note,e.amount,
    projectName(e),ix.customerName(e.customer_id),e.date,...e.version_ids.map(id=>ix.version(id)?.name)))
    .sort((a,b)=>b.date.localeCompare(a.date)||byLatest(a,b))
  const cols:Column<Entry>[]=[
    {title:'类型 / 单号',sort:e=>e.number,cell:e=>{
      const Icon=entryIcons[e.kind]
      return <Cell title={entryLabels[e.kind]+(p.state.entry_conflicts?.includes(e.id)?' · 待核对':'')} subtitle={e.number||'未填单号'}
        icon={<span className={'biz-document biz-'+entryTone[e.kind]}><Icon size={17}/></span>}/>
    }},
    ...(!project?[{title:'项目 / 客户',width:'26%',sort:projectName,cell:(e:Entry)=>
      <Cell title={projectName(e)} subtitle={ix.customerName(e.customer_id)}/> }]:[]),
    {title:'金额',sort:amount,right:true,cell:e=>
      <span className={'biz-sum biz-'+entryTone[e.kind]}>{e.kind==='refund'?'−':''}<Money value={e.amount}/></span>},
    {title:'业务日期',sort:e=>e.date,cell:e=>e.date},
    {title:'凭证',sort:e=>e.version_ids.length,cell:e=>e.version_ids.length?
      <LinkButton onClick={()=>e.version_ids.length===1?p.openFile(e.version_ids[0]):p.go('entries',e.id)}><FileText size={14}/>{e.version_ids.length} 份</LinkButton>:
      <span className="biz-small">未附</span>},
    {title:'备注',cell:e=><span className="biz-ellip" title={e.note}>{e.note||'—'}</span>},
    {title:'',width:'34px',cell:()=> <ChevronRight size={16} className="biz-chevron"/>},
  ]
  return <>
    {!project?<PageTitle title="票款台账" subtitle="按业务日期汇总在用记录。分期回款逐笔记录，退款冲减净回款。" actions={
      p.ix.manage?<EntryButtons p={p}/>:<Badge>只读</Badge>}/>:
      <div className="biz-subhead"><h3>分批开票与收退款</h3><EntryButtons p={p} projectId={project.id}/></div>}
    {!!conflicts.length&&<Notice tone="amber">发现 {conflicts.length} 条同类单号重复的历史记录，金额按原账保留，请核对后更正或归档。
      <div className="wf-ref">{conflicts.map(e=><LinkButton key={e.id} onClick={()=>p.go('entries',e.id)}>{e.number} · {projectName(e)} · {money(e.amount)}</LinkButton>)}</div>
    </Notice>}
    {!archived&&!project&&<Stats items={[
      {label:'已开票',value:money(bill.invoice),tone:'blue',icon:ReceiptText,info:(year?year+' 年':'全部年度')+' · '+all.filter(e=>e.kind==='invoice').length+' 笔'},
      {label:'累计回款',value:money(bill.paid),icon:ArrowDownLeft,info:all.filter(e=>e.kind==='payment').length+' 笔回款'},
      {label:'累计退款',value:money(bill.refund),tone:'amber',icon:ArrowUpRight,info:all.filter(e=>e.kind==='refund').length+' 笔退款'},
      {label:'净回款',value:money(bill.net),tone:bill.net<0?'red':'green',icon:Wallet,info:'回款扣除退款'},
    ]}/>}
    {archived&&all.some(e=>!e.archived)&&<Notice>所属业务已归档的票款也会在此列出。</Notice>}
    <section className="panel biz-list">
      <div className="biz-toolbar">
        <Segments<Kind> label="票款类型" value={kind} onChange={setKind} options={[
          {value:'all',label:'全部',count:all.length},
          ...(['invoice','payment','refund'] as const).map(value=>({value,label:entryLabels[value],count:all.filter(e=>e.kind===value).length})),
        ]}/>
        <div className="biz-filters">
          <Find value={query} setValue={setQuery} label={project?'搜索单号、金额或备注':'搜索项目、单号或金额'}/>
          <YearFilter label="业务年度" dates={scoped.map(e=>e.date)} value={year} set={setYear}/>
          <OnlyArchived value={archived} onChange={v=>{setArchived(v);setKind('all')}}/>
        </div>
      </div>
      <Records<Entry> cols={cols} rows={rows} key={[kind,year,archived,query].join('-')} rowLabel={e=>entryLabels[e.kind]+e.number}
        onOpen={e=>p.go('entries',e.id)} empty={query||kind!=='all'||year?'未找到符合条件的票款记录。':archived?'暂无已归档票款。':'还没有票款记录。'}/>
    </section>
  </>
}

function EntryDetail({p,e}:{p:Biz;e:Entry}) {
  const {ix}=p
  const project=ix.project(e.project_id)
  const contract=project&&ix.contract(project.contract_id)
  const parentOpen=ix.projectOpen(e.project_id)
  const options=parentOpen&&ix.manage
  const label=entryLabels[e.kind]
  const numberLabel=e.kind==='invoice'?'发票号码':'流水号'
  const title=label+' · '+money(e.amount)
  const bill=project&&ix.bill(project)
  return <>
    <Back p={p} page="entries" title="票款台账"/>
    <DetailTitle title={title} status={<Badge tone={entryTone[e.kind]}>{e.date}</Badge>}
      subtitle={<><LinkButton onClick={()=>p.go('projects',e.project_id)}>{project?.title||'项目不可见'}</LinkButton> · {ix.customerName(e.customer_id)}</>}
      actions={options&&<>
        <ArchiveButton small p={p} entity="entries" item={e} title={title}/>
        {!e.archived&&<Button variant="primary" icon={Pencil} onClick={()=>p.edit({type:'entry',entry:e})}>更正记录</Button>}
      </>}/>
    <ArchivedNote item={e} parentClosed={!parentOpen}/>
    <div className="biz-split">
      <div className="biz-stack">
        <Section title={label+'明细'}>
          <Info items={[
            [numberLabel,e.number],['业务日期',e.date],[label+'金额',<Money value={e.amount}/>],
            ...(e.kind==='invoice'?[]:[['流水归属',e.plan_id?
              ix.plans(e.project_id).find(t=>t.id===e.plan_id)?.title||'历史分期':'按到期顺序自动分配'] as [string,string]]),
            ['合同编号',contract?<LinkButton onClick={()=>p.go('contracts',contract.id)}>{contract.number}</LinkButton>:'—'],
            ['登记时间',when(e.created_at)],['最近更新',when(e.updated_at)],['备注',e.note],
          ]}/>
        </Section>
        {bill&&<Section title="项目累计" extra={<CreditCard size={17}/>}>
          <Info items={[
            ['合同金额',money(bill.amount)],['累计开票',money(bill.invoice)],['累计回款',money(bill.paid)],
            ['累计退款',money(bill.refund)],['净回款',money(bill.net)],
            [bill.outstanding<0?'超收金额':'待回款',money(Math.abs(bill.outstanding))],
          ]}/>
        </Section>}
      </div>
      <div className="biz-stack">
        <Section title={'原始凭证 · '+e.version_ids.length}>
          {e.version_ids.length?<div className="biz-files">{e.version_ids.map(id=><VersionReference p={p} id={id} key={id}/>)}</div>:
            <NoData>当前仅有登记记录，未附原始凭证。</NoData>}
        </Section>
        <HistoryRows p={p} entity="entries" id={e.id}/>
      </div>
    </div>
  </>
}
