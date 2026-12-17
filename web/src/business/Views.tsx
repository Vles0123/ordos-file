import {useState, type ReactNode} from 'react'
import {
  Archive, ArchiveRestore, ArrowLeft, ChevronRight, CircleAlert, Clock3,
  FileText, History, Pencil, Plus, Upload, type LucideIcon,
} from 'lucide-react'
import {Badge, Button, Empty, PageTitle, sizeText} from '../ui'
import type {Base, Doc, Followup, Page, Target} from '../types'
import {dateCN, matches, past, relativeDay, when} from './common'
import type {Tone} from './labels'
import {byLatest, type Biz, type Entity} from './model'
import {Cell, Find} from './Records'

export function Notice({children,tone='gray'}: {children:ReactNode; tone?:Tone}) {
  return <div className={'biz-notice biz-'+tone}><CircleAlert size={16}/><div>{children}</div></div>
}
export function LinkButton({children,onClick}: {children:ReactNode; onClick:()=>void}) {
  return <button type="button" className="biz-text-link" onClick={onClick}>{children}</button>
}
export function Back({p,page,title}: {p:Biz;page:Page;title:string}) {
  return <button type="button" className="biz-back" onClick={()=>p.go(page)}><ArrowLeft size={15}/>返回{title}</button>
}
export function Missing({p,page,label}: {p:Biz;page:Page;label:string}) {
  return <div className="panel"><Empty title={'无法查看'+label} description="这条记录已不可见，或你的访问权限已调整。"
    action={<Button onClick={()=>p.go(page)} icon={ArrowLeft}>返回列表</Button>}/></div>
}
export function YearFilter({dates,value,set,label}: {dates:string[];value:string;set:(v:string)=>void;label:string}) {
  const years=[...new Set(dates.map(date=>dateCN(date).slice(0,4)).filter(Boolean).concat(value||[]))].sort().reverse()
  return <select className="control biz-filter" aria-label={label} value={value} onChange={e=>set(e.target.value)}>
    <option value="">{label} · 全部</option>
    {years.map(y=><option key={y} value={y}>{y} 年</option>)}
  </select>
}
export function DetailTitle({title,subtitle,actions,status}: {
  title:string; subtitle:ReactNode; actions?:ReactNode; status?:ReactNode
}) {
  return <PageTitle title={<span className="biz-head-title">{title}{status}</span>}
    subtitle={subtitle} actions={actions && <div className="biz-actions">{actions}</div>}/>
}
export function ArchiveButton({p,entity,item,title,small}: {
  p:Biz; entity:Entity; item:Base; title:string; small?:boolean
}) {
  return <Button variant={small?'ghost':'secondary'} size="sm"
    icon={item.archived?ArchiveRestore:Archive}
    aria-label={(item.archived?'恢复':'归档')+title}
    onClick={()=>p.edit({type:'archive',entity,item,title})}>{item.archived?'恢复':'归档'}</Button>
}
export function OnlyArchived({value, onChange}: {value:boolean; onChange:(value:boolean)=>void}) {
  return <button type="button" className="biz-archive-switch" aria-pressed={value}
    onClick={()=>onChange(!value)}><Archive size={14}/>{value?'查看在用':'已归档'}</button>
}
export function ArchivedNote({item,parentClosed=false}: {item:Base;parentClosed?:boolean}) {
  if (!item.archived&&!parentClosed) return null
  return <Notice tone="amber">{parentClosed?'上级业务已归档。恢复上级记录后可继续操作。':'这条记录已归档。恢复后可继续操作，历史关联和留痕已保留。'}</Notice>
}
export function Tabs<K extends string>({value,set,items}: {
  value:K;set:(v:K)=>void;items:Array<[K,string,number?]>
}) {
  return <div className="biz-tabs" role="group" aria-label="详情切换">
    {items.map(([k,label,n])=><button type="button" key={k} onClick={()=>set(k)} aria-pressed={value===k}>
      {label}{n!=null && <small>{n}</small>}
    </button>)}
  </div>
}
export function Stats({items}: {items:{label:string; value:ReactNode; info?:ReactNode; tone?:Tone; icon?:LucideIcon}[]}) {
  return <div className="panel biz-stats">{items.map(({label,value,info,tone,icon:Icon})=>
    <div className="biz-stat" key={label}>
      <div className="biz-stat-label">{Icon && <Icon size={15}/>}{label}</div>
      <div className={'biz-stat-value biz-'+(tone||'gray')}>{value}</div>
      {info && <div className="biz-small">{info}</div>}
    </div>)}</div>
}
export function Section({title,extra,children,flush=false}: {
  title:ReactNode; extra?:ReactNode; children:ReactNode; flush?:boolean
}) {
  return <section className="panel biz-section">
    <div className="biz-section-header"><h3>{title}</h3>{extra}</div>
    <div className={flush?'':'biz-section-body'}>{children}</div>
  </section>
}
export function Info({items}: {items:[string,ReactNode][]}) {
  return <dl className="biz-info">{items.map(([key,value])=>
    <div key={key}><dt>{key}</dt><dd>{value===''||value==null?'—':value}</dd></div>)}</dl>
}
export function OpenRow({title,subtitle,extra,onOpen}: {
  title:string;subtitle:ReactNode;extra?:ReactNode;onOpen:()=>void
}) {
  return <button type="button" className="biz-list-row" onClick={onOpen}>
    <Cell title={title} subtitle={subtitle}/>{extra}<ChevronRight size={15} aria-hidden/>
  </button>
}
export function NoData({children}: {children:ReactNode}) {
  return <div className="biz-nodata">{children}</div>
}
export function Due({date,settled}: {date:string;settled?:boolean}) {
  if(!date) return <span className="biz-small">—</span>
  const urgent=!settled && past(date)
  return <span className={'biz-due'+(urgent?' overdue':'')} title={date}>{urgent&& <Clock3 size={13}/>}{settled?date:relativeDay(date)}</span>
}

export function VersionReference({p,id,roleLabel,remove,compact=false}: {
  p:Biz;id:string;roleLabel?:string;remove?:()=>void;compact?:boolean
}) {
  const version=p.ix.version(id)
  if(!version) return <div className="biz-version-ref"><span>暂时无法查看此版本</span>{remove&&<button type="button" className="biz-text-link" onClick={remove}>取消选择</button>}</div>
  const latest=p.ix.fromDocument(id)
  const changed=latest && latest.id!==id
  return <div className="biz-version-ref">
    <button type="button" className="biz-version-open" onClick={()=>p.openFile(id)} title={version.name}>
      <FileText size={17}/>
      <span className="biz-ellip">{version.name}</span>
      <Badge tone="blue">{roleLabel} V{version.version}</Badge>
      {!compact && <small>{sizeText(version.size)}</small>}
    </button>
    {changed && <button type="button" className="biz-text-link biz-compare" onClick={()=>p.openFile(latest.id,'diff',id)} title={'与当前最新 V'+latest.version+' 比较'}><History size={13}/>对比 V{latest.version}</button>}
    {remove&&<button type="button" className="biz-text-link" aria-label={'取消选择 '+version.name} onClick={remove}>移除</button>}
  </div>
}

export function FileRows({p,docs,target,canEdit}: {p:Biz;docs:Doc[];target:Target;canEdit:boolean}) {
  const [year,setYear]=useState('')
  const [query,setQuery]=useState('')
  const [expand,setExpand]=useState('')
  const dates=docs.flatMap(d=>p.ix.versions(d.id).map(v=>v.created_at))
  const shown=docs.map(d=>({
    d,versions:p.ix.versions(d.id).filter(v=>
      (!year||dateCN(v.created_at).startsWith(year))&&matches(query,d.name,v.name,v.note,v.summary)),
  })).filter(row=>row.versions.length)
  return <Section title={'关联文件 · '+shown.length}
    extra={canEdit&& <Button variant="soft" size="sm" icon={Upload} onClick={()=>p.edit({type:'upload',target})}>上传文件</Button>}>
    {!!docs.length&&<div className="biz-inline biz-file-filters">
      <Find value={query} setValue={setQuery} label="搜索文件名、说明或摘要"/>
      <YearFilter label="版本年度" dates={dates} value={year} set={setYear}/>
    </div>}
    {shown.length?
      <div className="biz-rows">
        {shown.map(({d,versions})=>{
          const v=versions[0]
          const open=expand===d.id
          const editable=canEdit&&(!d.project_id||p.ix.projectOpen(d.project_id))&&(!d.opportunity_id||p.ix.opportunityOpen(d.opportunity_id))
          return <div key={d.id}>
            <div className="biz-file-row">
              <button type="button" className="biz-row-open" onClick={()=>p.openFile(v.id)}>
                <Cell icon={<FileText size={18}/>} title={v.name}
                  subtitle={(p.ix.isLatest(v.id)?'最新 ':'')+'V'+v.version+' · '+sizeText(v.size)+' · '+when(v.created_at)}/>
              </button>
              {versions.length>1&&<Button variant="ghost" size="sm" icon={History} aria-expanded={open}
                onClick={()=>setExpand(open?'':d.id)}>{open?'收起':versions.length+' 个版本'}</Button>}
              {editable&&<Button variant="ghost" size="sm" icon={Upload} onClick={()=>p.edit({type:'upload',
                target:{customer_id:d.customer_id,project_id:d.project_id||undefined,opportunity_id:d.opportunity_id||undefined,document_id:d.id}})}>新版本</Button>}
            </div>
            {open&&versions.length>1&&<div className="biz-files biz-file-versions">{versions.map(v=><VersionReference p={p} key={v.id} id={v.id} roleLabel={when(v.created_at)}/>)}</div>}
          </div>
        })}
      </div>:
      <NoData>{docs.length?'没有匹配的版本，请调整年份或关键词。':'暂无文件。上传后可从业务档案和文件库打开同一份原件。'}</NoData>}
  </Section>
}

export function HistoryRows({p,entity,id}: {p:Biz;entity:Entity;id:string}) {
  if(!p.ix.isBoss) return null
  const events=p.state.audit.filter(e=>e.entity===entity&&e.entity_id===id)
    .sort((a,b)=>b.created_at.localeCompare(a.created_at))
  if(!events.length)return null
  return <Section title="操作记录" extra={<Button variant="ghost" size="sm" icon={History} onClick={()=>p.go('audit',id)}>审计日志</Button>}>
    <div className="biz-timeline">{events.map(event=>
      <article key={event.id}>
        <div className="biz-between">
          <strong>{event.action}</strong><span className="biz-small">{p.ix.userName(event.user_id)} · {when(event.created_at)}</span>
        </div>
        <details className="biz-proof">
          <summary>操作详情与审计摘要</summary>
          <div className="biz-pre">{event.detail}</div>
          <div className="biz-digest">SHA-256　{event.hash}</div>
        </details>
      </article>)}</div>
  </Section>
}

export function Timeline({p,customerId,opportunityId,canEdit}: {
  p:Biz; customerId:string; opportunityId?:string;canEdit:boolean
}) {
  const [archived,setArchived]=useState(false)
  const talks=p.ix.followups(customerId)
    .filter(x=>!opportunityId||x.opportunity_id===opportunityId)
    .slice().sort((a,b)=>b.created_at.localeCompare(a.created_at)||byLatest(a,b))
  const shown=talks.filter(t=>t.archived===archived)
  const competitor=p.ix.customer(customerId)?.kind==='competitor'
  return <Section title={(competitor?'对手动态 · ':'跟进记录 · ')+shown.length} extra={<div className="biz-actions">
    {(archived||talks.some(t=>t.archived))&&<OnlyArchived value={archived} onChange={setArchived}/>}
    {canEdit&&<Button variant="soft" size="sm" icon={Plus} onClick={()=>p.edit({type:'followup',customerId,opportunityId})}>{competitor?'新增动态':'写跟进'}</Button>}
  </div>}>
    {shown.length?<div className="biz-timeline">{shown.map((t:Followup)=>{
      const o=p.ix.opportunity(t.opportunity_id)
      const locked=p.ix.taskRecord(t.id)
      const editable=canEdit&&(!o||!o.archived)&&!locked
      return <article key={t.id}>
        <div className="biz-between">
          <div className="biz-inline">
            <strong>{p.ix.userName(t.user_id)}</strong><span className="biz-small">{when(t.created_at)}</span>
            {locked&&<Badge tone="green">任务完成记录</Badge>}
            {dateCN(t.updated_at) && t.updated_at!==t.created_at&& <span className="biz-small">已更正</span>}
          </div>
          {editable&& <div className="biz-actions">
            {!archived&&<Button size="sm" variant="ghost" icon={Pencil} onClick={()=>p.edit({type:'followup',customerId,opportunityId:t.opportunity_id,followup:t})}>更正</Button>}
            <ArchiveButton small p={p} entity="followups" item={t} title="跟进记录"/>
          </div>}
        </div>
        {o && !opportunityId&&<LinkButton onClick={()=>p.go('opportunities',o.id)}>{o.title}</LinkButton>}
        <p className="biz-pre">{t.body}</p>
        {!!t.version_ids.length&&<div className="biz-files">{t.version_ids.map(id=><VersionReference p={p} id={id} key={id} compact/>)}</div>}
        {t.next_date&&<div className="biz-small">计划跟进　{t.next_date}</div>}
      </article>
    })}</div>:<NoData>{archived?'暂无归档记录':competitor?'尚未记录对手动态':'还没有跟进记录'}</NoData>}
  </Section>
}
