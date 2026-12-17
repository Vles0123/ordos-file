import {useState} from 'react'
import {Commitments} from './Commitments'
import {Form} from './Form'
import {appointment,submissionId,openTasks} from './workflow'
import {BriefcaseBusiness, CalendarClock, ChartNoAxesCombined, ChevronRight, CopyCheck, FilePlus2, Pencil, Plus} from 'lucide-react'
import type {Opportunity} from '../types'
import {Badge, Button, Money, PageTitle, money} from '../ui'
import {dateCN, matches, pct, today} from './common'
import {contractLabels, contractTone, stageLabels, stageTone} from './labels'
import {active, byLatest, projectDocuments, total, type Biz} from './model'
import {Cell, Find, Records, Segments} from './Records'
import {
  ArchiveButton, ArchivedNote, Back, DetailTitle, Due, FileRows, Info, LinkButton, Missing,
  NoData, Notice, OnlyArchived, OpenRow, Section, Stats, Tabs, Timeline, YearFilter,
} from './Views'

const progressing=(o:Opportunity)=>o.stage!=='won'&&o.stage!=='lost'
function nextDate(ix:Biz['ix'],o:Opportunity){
  const last=ix.followups(o.customer_id).filter(f=>!f.archived&&f.opportunity_id===o.id)
    .sort((a,b)=>b.created_at.localeCompare(a.created_at)||b.updated_at.localeCompare(a.updated_at))[0]
  return [appointment(o,last),openTasks(ix.workByDeal(o.id))[0]?.due_date].filter(Boolean).sort()[0]||''
}
type View='all'|'due'|'active'|'won'|'lost'|'lead'

export function Opportunities({p}:{p:Biz}) {
  const [query,setQuery]=useState('')
  const [year,setYear]=useState('')
  const [view,setView]=useState<View>('all')
  const [archived,setArchived]=useState(false)
  if(p.id){
    const opp=p.ix.opportunity(p.id)
    return opp?<OpportunityDetail p={p} o={opp}/>:<Missing p={p} page="opportunities" label="商机"/>
  }
  const {ix}=p
  const all=p.state.opportunities.filter(o=>ix.opportunityOpen(o.id)!==archived&&dateCN(o.created_at).startsWith(year))
  const activeRows=all.filter(progressing)
  const next=(o:Opportunity)=>nextDate(ix,o)
  const due=all.filter(o=>next(o)&&next(o)<=today())
  const leads=all.filter(o=>o.stage==='lead')
  const won=all.filter(x=>x.stage==='won')
  const lost=all.filter(x=>x.stage==='lost')
  const groups={all,active:activeRows,due,won,lost,lead:leads}
  const rows=groups[view].filter(o=>matches(query,o.title,o.notes,ix.customerName(o.customer_id),
    stageLabels[o.stage],ix.userName(ix.customer(o.customer_id)?.owner_id||''))).sort(
      view==='due'?(a,b)=>next(a).localeCompare(next(b)):byLatest)
  const signed=all.flatMap(o=>ix.contracts(o.id)).filter(c=>c.status==='signed')
  const owner=(o:Opportunity)=>ix.userName(ix.customer(o.customer_id)?.owner_id||'')
  return <>
    <PageTitle title="商机跟进" subtitle="按商机创建年度统计。首份合同签约即转化，同一商机只计一次。"
      actions={<div className="biz-actions">
        <YearFilter dates={p.state.opportunities.map(o=>o.created_at)} value={year} set={setYear} label="创建年度"/>
        <Button variant="primary" icon={Plus} onClick={()=>p.edit({type:'opportunity'})}>新建商机</Button>
      </div>}/>
    {!archived&&<Stats items={[
      {label:'线索与商机',value:all.length,icon:BriefcaseBusiness,info:(year?year+' 年':'全部年度')+'创建'},
      {label:'待跟进',value:due.length,icon:CalendarClock,tone:due.length?'amber':'gray',info:'今天及逾期'},
      {label:'已转化商机',value:won.length,icon:CopyCheck,tone:'green',info:'累计签约 '+signed.length+' 份合同'},
      {label:'综合签约率',value:pct(won.length,all.length),icon:ChartNoAxesCombined,tone:'purple',info:'签约数 ÷ 线索与商机总数'},
    ]}/>}
    {archived&&all.some(active)&&<Notice>包含所属客户已归档的商机。恢复客户档案后，可继续维护下级记录。</Notice>}
    <section className="panel biz-list">
      <div className="biz-toolbar">
        <Segments<View> label="商机状态" value={view} onChange={setView} options={[
          {value:'all',label:'全部',count:all.length},{value:'lead',label:'初步线索',count:leads.length},
          {value:'active',label:'推进中',count:activeRows.length},
          {value:'due',label:'待跟进',count:due.length},{value:'won',label:'已转化',count:won.length},
          {value:'lost',label:'已失单',count:lost.length},
        ]}/>
        <div className="biz-filters">
          <Find value={query} setValue={setQuery} label="搜索商机、客户或阶段"/>
          <OnlyArchived value={archived} onChange={v=>{setArchived(v);setView('all')}}/>
        </div>
      </div>
      <Records<Opportunity> key={[query,year,view,archived].join('-')} rows={rows} rowLabel={o=>o.title} onOpen={o=>p.go('opportunities',o.id)}
        empty={query||view!=='all'||year?'没有匹配的商机。':archived?'暂无已归档的商机。':'先新建商机，随后记录沟通和关联合同。'}
        cols={[
          {title:'商机 / 客户',sort:o=>o.title,width:'30%',cell:o=><Cell title={o.title} subtitle={ix.customerName(o.customer_id)}/>},
          {title:'商机阶段',sort:o=>o.stage,cell:o=><Badge tone={stageTone[o.stage]} dot>{stageLabels[o.stage]}</Badge>},
          {title:'负责人',sort:owner,cell:owner},
          {title:'预计金额',right:true,sort:o=>o.amount,cell:o=>o.amount?<Money value={o.amount}/>:<span className="biz-small">未估算</span>},
          {title:'下次跟进',sort:next,cell:o=>next(o)?<Due date={next(o)}/>:<span className="biz-small">—</span>},
          {title:'合同',sort:o=>ix.contracts(o.id).filter(active).length,cell:o=>ix.contracts(o.id).filter(active).length},
          {title:'',width:'34px',cell:()=> <ChevronRight size={16} className="biz-chevron"/>},
        ]}/>
    </section>
  </>
}

function OpportunityDetail({p,o}:{p:Biz;o:Opportunity}) {
  const [conversion,setConversion]=useState<{request_id:string;updated_at:string}>()
  const [tab,setTab]=useState<'overview'|'files'>('overview')
  const {ix}=p
  const contracts=ix.contracts(o.id).slice().sort(byLatest)
  const signed=contracts.filter(c=>c.status==='signed')
  const projects=ix.projects(o.customer_id).filter(project=>project.opportunity_id===o.id)
  const talks=ix.followups(o.customer_id).filter(f=>f.opportunity_id===o.id)
  const related=new Set([...contracts.map(c=>c.version_id),...talks.flatMap(t=>t.version_ids)]
    .map(id=>ix.version(id)?.document_id))
  for(const project of projects)for(const doc of projectDocuments(p,project))related.add(doc.id)
  const docs=ix.documents(o.customer_id).filter(d=>active(d)&&(d.opportunity_id===o.id||related.has(d.id))).sort(byLatest)
  const editable=ix.opportunityOpen(o.id)
  const createContract=editable&&o.stage!=='lost'
  const totalSigned=total(signed,c=>c.amount)
  return <>
    <Back p={p} page="opportunities" title="商机跟进"/>
    <DetailTitle title={o.title} status={<Badge tone={stageTone[o.stage]} dot>{stageLabels[o.stage]}</Badge>}
      subtitle={<><LinkButton onClick={()=>p.go('customers',o.customer_id)}>{ix.customerName(o.customer_id)}</LinkButton> · {ix.userName(ix.customer(o.customer_id)?.owner_id||'')} 负责 · 创建于 {dateCN(o.created_at)}</>}
      actions={<>
        {ix.customerOpen(o.customer_id)&&<ArchiveButton p={p} entity="opportunities" item={o} title={o.title} small/>}
        {editable&&<>
          {o.stage==='lead'&&<Button onClick={()=>setConversion({request_id:submissionId(),updated_at:o.updated_at})}>转为商机</Button>}
          <Button icon={Pencil} onClick={()=>p.edit({type:'opportunity',opportunity:o})}>编辑商机</Button>
          {createContract&&<Button icon={FilePlus2} onClick={()=>p.edit({type:'contract',opportunityId:o.id})}>新建合同</Button>}
          <Button icon={Plus} variant="primary" onClick={()=>p.edit({type:'followup',customerId:o.customer_id,opportunityId:o.id})}>写跟进</Button>
        </>}
      </>}/>
    <ArchivedNote item={o} parentClosed={!ix.customerOpen(o.customer_id)}/>
    {conversion&&<Form title="确认客户需求" subtitle={o.title} close={()=>setConversion(undefined)} label="确认转为商机" submit={async()=>{
      await p.post('/opportunities/'+o.id,{...conversion,stage:'contact'})
      setConversion(undefined)
      p.toast('已转为商机，原文件和跟进记录保留')
    }}><Notice tone="blue">请核实客户有明确需求。确认后进入需求确认阶段，首次转化时间会保留。</Notice></Form>}
    {o.stage==='lost'&&<Notice tone="amber">商机已失单。如需继续洽谈，可编辑商机并调整阶段。</Notice>}
    {signed.length>0&&<Notice tone="green">
      此商机已计 1 次转化，累计签约 {signed.length} 份合同，关联 {projects.length} 个项目。历史合同与原始跟进记录均保留。
    </Notice>}
    <Tabs value={tab} set={setTab} items={[['overview','商机与跟进'],['files','关联文件',docs.length]]}/>
    {tab==='overview'?<div className="biz-split">
      <div className="biz-stack">
        <Section title="商机信息">
          <Info items={[
            ['预计金额',o.amount?<Money value={o.amount}/>:'未估算'],
            ['累计签约',signed.length?<Money value={totalSigned}/>:'—'],
            ['线索转化',ix.leadPath(o.id)?.qualified_at?dateCN(ix.leadPath(o.id)!.qualified_at)+' · '+ix.userName(ix.leadPath(o.id)!.qualified_by):
              o.stage==='lead'||ix.leadPath(o.id)?'尚未转为商机':'未登记线索来源'],
            ['下次跟进',<Due date={nextDate(ix,o)} settled={!progressing(o)&&!openTasks(ix.workByDeal(o.id)).length}/>],
            ['需求与备注',o.notes],
          ]}/>
        </Section>
        <Section title={'关联合同 · '+contracts.length}>
          {contracts.length?contracts.map(c=>
            <OpenRow title={c.title} subtitle={c.number+' · '+money(c.amount)} key={c.id}
              extra={<Badge tone={c.archived?'gray':contractTone[c.status]}>{c.archived?'已归档':contractLabels[c.status]}</Badge>}
              onOpen={()=>p.go('contracts',c.id)}/>):<NoData>此商机还没有关联合同。</NoData>}
        </Section>
        {!!projects.length&&<Section title={'履约项目 · '+projects.length}>
          {projects.map(project=><OpenRow title={project.title} subtitle={(project.archived?'已归档 · ':'')+ix.contract(project.contract_id)?.number}
            key={project.id} onOpen={()=>p.go('projects',project.id)}/>)}
        </Section>}
      </div>
      <div className="biz-stack">
        <Commitments p={p} cid={o.customer_id} oid={o.id} editable={editable}/>
        <Timeline p={p} customerId={o.customer_id} opportunityId={o.id} canEdit={editable}/>
      </div>
    </div>:<FileRows p={p} docs={docs} target={{customer_id:o.customer_id,opportunity_id:o.id}} canEdit={editable}/>}
  </>
}
