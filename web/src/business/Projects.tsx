import {useState} from 'react'
import {
  BriefcaseBusiness, CalendarClock, ChevronRight, Coins, FileCheck2,
  FolderOpen, Mail, Pencil, Receipt, Wallet,
} from 'lucide-react'
import type {Project} from '../types'
import {Badge, Button, Money, PageTitle, money} from '../ui'
import {dateCN, matches, pct, when} from './common'
import {DeliveryBadge, DeliveryButton, DeliveryList} from './Deliveries'
import {EntryButtons, EntryList} from './Entries'
import {AcceptancePanel,Commitments,Schedules} from './Commitments'
import {entryLabels, projectLabels, projectTone} from './labels'
import {active, byLatest, projectDocuments, total, type Biz} from './model'
import {Cell, Find, Records, Segments} from './Records'
import {
  ArchiveButton, ArchivedNote, Back, DetailTitle, Due, FileRows, HistoryRows, Info, LinkButton,
  Missing, NoData, Notice, OnlyArchived, OpenRow, Section, Stats, Tabs, VersionReference, YearFilter,
} from './Views'

type View='all'|'outstanding'|'open'|Project['status']
import {CalendarRange,Tags} from 'lucide-react'
import {Classify} from '../research/Classify'
type Tab='overview'|'entries'|'deliveries'|'files'
const deliveries=(p:Biz,project:Project)=>p.ix.deliveries(project.id).filter(active)
const hasPending=(p:Biz,project:Project)=>deliveries(p,project).some(d=>d.status!=='sent')
const awaiting=(p:Biz,project:Project)=>p.ix.bill(project).outstanding>0

function Meter({paid,amount}:{paid:number;amount:number}) {
  return <div className="biz-meter" title={'合同金额 '+money(amount)}>
    <span><Money value={paid}/> <small>{pct(paid,amount)}</small></span>
    <div><i style={{width:amount?Math.min(100,Math.max(0,paid/amount*100))+'%':'0%'}}/></div>
  </div>
}

export function Projects({p}:{p:Biz}) {
  const [query,setQuery]=useState('')
  const [year,setYear]=useState('')
  const [archived,setArchived]=useState(false)
  const [view,setView]=useState<View>('all')
  const {ix}=p
  if(p.id){
    const project=ix.project(p.id)
    return project?<ProjectDetail p={p} project={project}/>:<Missing p={p} page="projects" label="项目"/>
  }
  const signedDate=(project:Project)=>ix.contract(project.contract_id)?.signed_date||dateCN(project.created_at)
  const all=p.state.projects.filter(project=>ix.projectOpen(project.id)!==archived&&signedDate(project).startsWith(year))
  const activeRows=all.filter(project=>project.status==='active')
  const open=all.filter(project=>hasPending(p,project))
  const outstanding=all.filter(project=>awaiting(p,project))
  const paused=all.filter(project=>project.status==='paused')
  const completed=all.filter(project=>project.status==='completed')
  const groups={all,active:activeRows,open,outstanding,completed,paused}
  const rows=groups[view].filter(project=>matches(query,project.title,project.notes,ix.customerName(project.customer_id),
    ix.contract(project.contract_id)?.number,ix.opportunity(project.opportunity_id)?.title,
    ix.userName(ix.customer(project.customer_id)?.owner_id||''))).sort(byLatest)
  return <>
    <PageTitle title="项目管理" subtitle="每份签约合同对应一个项目，可逐笔查看票款、交付与原始文件。"
      actions={<div className="biz-actions">
        <YearFilter label="签约年度" dates={p.state.projects.map(signedDate)} value={year} set={setYear}/>
        <Button icon={FileCheck2} onClick={()=>p.go('contracts')}>查看合同</Button>
      </div>}/>
    {!archived&&<Stats items={[
      {label:'进行中',value:activeRows.length,icon:BriefcaseBusiness,info:'共 '+all.length+' 个项目'},
      {label:'签约金额',value:money(total(all,project=>ix.bill(project).amount)),icon:Coins,info:year?year+' 年签约':'全部签约年度'},
      {label:'待回款',value:money(total(outstanding,project=>ix.bill(project).outstanding)),icon:Wallet,tone:'amber',info:outstanding.length+' 个项目待收款'},
      {label:'待交付批次',value:open.reduce((n,project)=>n+deliveries(p,project).filter(d=>d.status!=='sent').length,0),
        icon:CalendarClock,tone:'purple',info:open.length+' 个项目待交付'},
    ]}/>}
    {archived&&all.some(active)&&<Notice>包含所属客户、商机或合同已归档的项目。恢复上级记录后可继续维护。</Notice>}
    <section className="panel biz-list">
      <div className="biz-toolbar">
        <Segments<View> label="项目筛选" value={view} onChange={setView} options={[
          {value:'all',label:'全部',count:all.length},{value:'active',label:'进行中',count:activeRows.length},
          {value:'outstanding',label:'待回款',count:outstanding.length},{value:'open',label:'待交付',count:open.length},
          {value:'completed',label:'已完成',count:completed.length},
          ...(paused.length?[{value:'paused' as const,label:'已暂停',count:paused.length}]:[]),
        ]}/>
        <div className="biz-filters">
          <Find value={query} setValue={setQuery} label="搜索项目、客户或合同号"/>
          <OnlyArchived value={archived} onChange={v=>{setArchived(v);setView('all')}}/>
        </div>
      </div>
      <Records<Project> key={[query,year,view,archived].join('-')} rows={rows} rowLabel={project=>project.title}
        onOpen={project=>p.go('projects',project.id)} empty={query||view!=='all'||year?'没有匹配的项目。':archived?'暂无已归档项目。':'合同确认签约后，关联项目会在这里生成。'}
        cols={[
          {title:'项目 / 客户',width:'27%',sort:project=>project.title,cell:project=><Cell
            icon={<span className="biz-document"><FolderOpen size={17}/></span>} title={project.title} subtitle={ix.customerName(project.customer_id)}/>},
          {title:'状态',sort:project=>project.status,cell:project=><Badge dot tone={projectTone[project.status]}>{projectLabels[project.status]}</Badge>},
          {title:'合同金额',sort:project=>ix.bill(project).amount,right:true,cell:project=><Money value={ix.bill(project).amount}/>},
          {title:'净回款 / 进度',sort:project=>ix.bill(project).net,cell:project=><Meter paid={ix.bill(project).net} amount={ix.bill(project).amount}/>},
          {title:'交付批次',sort:project=>deliveries(p,project).length,cell:project=>{
            const list=deliveries(p,project)
            const count=list.filter(d=>d.status==='sent').length
            return list.length?<Cell title={count+' / '+list.length} subtitle={count===list.length?'已发完':(list.length-count)+' 批待发'}/>:<span className="biz-small">暂无批次</span>
          }},
          {title:'计划完成',sort:project=>project.due_date,cell:project=><Due date={project.due_date} settled={project.status==='completed'}/>},
          {title:'',width:'34px',cell:()=> <ChevronRight size={16} className="biz-chevron"/>},
        ]}/>
    </section>
  </>
}

function ProjectDetail({p,project}:{p:Biz;project:Project}) {
  const [classify,setClassify]=useState(false)
  const [tab,setTab]=useState<Tab>(p.action==='entries'||p.action==='deliveries'||p.action==='files'?p.action:'overview')
  const {ix}=p
  const c=ix.contract(project.contract_id)
  const opp=ix.opportunity(project.opportunity_id)
  const bill=ix.bill(project)
  const batches=deliveries(p,project).sort(byLatest)
  const sent=batches.filter(d=>d.status==='sent')
  const entries=ix.entries(project.id).filter(active).sort((a,b)=>b.date.localeCompare(a.date)||byLatest(a,b))
  const docs=projectDocuments(p,project)
  const parentOpen=!!c&&ix.contractOpen(c)
  const open=parentOpen&&!project.archived
  const canManage=open&&ix.manage
  const account=ix.userName(ix.customer(project.customer_id)?.owner_id||'')
  return <>
    <Back p={p} page="projects" title="项目管理"/>
    <DetailTitle title={project.title} status={<Badge dot tone={projectTone[project.status]}>{projectLabels[project.status]}</Badge>}
      subtitle={<><LinkButton onClick={()=>p.go('customers',project.customer_id)}>{ix.customerName(project.customer_id)}</LinkButton> · {account} 负责 · {c?.number}</>}
      actions={<>
        {parentOpen&&ix.manage&&<ArchiveButton small p={p} item={project} title={project.title} entity="projects"/>}
        <Button icon={CalendarRange} onClick={()=>p.go('timeline',project.id)}>项目历程</Button>
        {canManage&&<Button icon={Tags} onClick={()=>setClassify(true)}>业务类型</Button>}
        {canManage&&<Button icon={Pencil} onClick={()=>p.edit({type:'project',project})}>编辑项目</Button>}
        {c&&<Button icon={FileCheck2} onClick={()=>p.go('contracts',c.id)}>查看合同</Button>}
        {canManage&&project.status!=='completed'&&tab!=='deliveries'&&<DeliveryButton p={p} projectId={project.id}/>}
      </>}/>
    {classify&&<Classify p={p} project={project} close={()=>setClassify(false)}/>}
    <ArchivedNote item={project} parentClosed={!parentOpen}/>
    <Stats items={[
      {label:'合同金额',value:money(bill.amount),info:(c?.signed_date||'—')+' 签约',icon:FileCheck2},
      {label:'累计开票',value:money(bill.invoice),tone:'blue',icon:Receipt,
        info:(bill.unbilled<0?'超开 ':'待开 ')+money(Math.abs(bill.unbilled))},
      {label:'净回款',value:money(bill.net),tone:'green',icon:Wallet,info:'已退 '+money(bill.refund)},
      {label:bill.outstanding<0?'超收金额':'待回款',value:money(Math.abs(bill.outstanding)),tone:bill.outstanding>0?'amber':'green',
        info:'回款进度 '+pct(bill.net,bill.amount),icon:Coins},
    ]}/>
    <Tabs<Tab> value={tab} set={setTab} items={[
      ['overview','项目概览'],['entries','票款记录',entries.length],['deliveries','交付批次',batches.length],['files','关联文件',docs.length],
    ]}/>
    {tab==='overview'&&<>
      <div className="biz-split">
        <div className="biz-stack">
          <Commitments p={p} cid={project.customer_id} pid={project.id} editable={open&&project.status!=='completed'}/>
          <AcceptancePanel p={p} project={project} editable={open}/>
          <Section title="立项依据">
            <div className="biz-stack">
              <Info items={[
                ['客户负责人',account],
                ['关联商机',opp?<LinkButton onClick={()=>p.go('opportunities',opp.id)}>{opp.title}</LinkButton>:'—'],
                ['合同编号',c?<LinkButton onClick={()=>p.go('contracts',c.id)}>{c.number}</LinkButton>:'—'],
                ['签约日期',c?.signed_date],['立项时间',when(project.created_at)],['计划完成',<Due date={project.due_date} settled={project.status==='completed'}/>],
                ['项目说明',project.notes],
              ]}/>
              {c&&<VersionReference id={c.version_id} p={p} roleLabel="获批" compact/>}
            </div>
          </Section>
          <Section title="交付进度" extra={<Button size="sm" variant="ghost" onClick={()=>setTab('deliveries')}>全部批次<ChevronRight size={14}/></Button>}>
            <div className="biz-delivery-count">
              <Mail size={18}/><strong>{sent.length} / {batches.length}</strong><span>批已发</span>
              {batches.length>sent.length&&<Badge tone="amber">{batches.length-sent.length} 批待交付</Badge>}
            </div>
            {!!batches.length&&<div className="biz-small">已发批次独立统计，项目验收以凭证为准。{sent.some(d=>d.mode==='local')&&'包含本地模拟发件。'}</div>}
          </Section>
          <HistoryRows p={p} entity="projects" id={project.id}/>
        </div>
        <div className="biz-stack">
          <Schedules p={p} project={project} editable={open}/>
          <Section title="分期票款" extra={<EntryButtons p={p} projectId={project.id}/>}>
            <div className="biz-bill-line">
              <span>累计回款 <b>{money(bill.paid)}</b></span><span>累计退款 <b>{money(bill.refund)}</b></span>
            </div>
            {entries.length?entries.slice(0,4).map(e=>
              <OpenRow key={e.id} title={entryLabels[e.kind]+' · '+(e.number||e.note||'未填写单号')}
                subtitle={e.date+(e.version_ids.length?' · '+e.version_ids.length+' 份凭证':' · 未附凭证')}
                extra={<Money value={e.amount}/>} onOpen={()=>p.go('entries',e.id)}/>
            ):<NoData>暂无票款记录。</NoData>}
            {entries.length>4&&<Button variant="ghost" size="sm" onClick={()=>setTab('entries')}>查看全部 {entries.length} 笔<ChevronRight size={14}/></Button>}
          </Section>
          <Section title="交付批次" extra={<Button size="sm" variant="ghost" onClick={()=>setTab('deliveries')}>查看全部<ChevronRight size={14}/></Button>}>
            {batches.length?batches.slice(0,4).map(d=>{
              const v=ix.version(d.version_ids[0])
              const latest=v&&ix.fromDocument(v.id)
              const sent=d.status==='sent'
              const caption=[sent?when(d.sent_at):d.due_date?'计划 '+d.due_date:'未设日期',
                d.version_ids.length===1&&v?(sent?'实发 ':'选定 ')+'V'+v.version:d.version_ids.length+' 份附件',
                d.version_ids.length===1&&latest&&latest.id!==v?.id?'最新 V'+latest.version:''].filter(Boolean).join(' · ')
              return <OpenRow key={d.id} title={d.title} subtitle={caption} extra={<DeliveryBadge d={d}/>}
                onOpen={()=>p.go('deliveries',d.id)}/>
            }):<NoData>尚未登记交付批次。</NoData>}
          </Section>
        </div>
      </div>
    </>}
    {tab==='entries'&&<><Schedules p={p} project={project} editable={open}/><EntryList p={p} project={project}/></>}
    {tab==='deliveries'&&<DeliveryList p={p} project={project}/>}
    {tab==='files'&&<FileRows p={p} docs={docs} canEdit={open} target={{customer_id:project.customer_id,project_id:project.id}}/>}
  </>
}
