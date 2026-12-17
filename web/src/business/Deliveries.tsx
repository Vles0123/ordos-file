import {useState} from 'react'
import {
  ArrowRight, CalendarClock, ChevronRight, CircleCheck, Download, FileDiff, FileText,
  Mail, MailCheck, Pencil, Plus, Send, ShieldCheck,
} from 'lucide-react'
import type {Delivery, Project} from '../types'
import {Badge, Button, PageTitle, sizeText} from '../ui'
import {MailProof} from '../MailProof'
import {dateCN, matches, past, textError, when} from './common'
import {deliveryLabels, deliveryTone} from './labels'
import {byLatest, type Biz} from './model'
import {Cell, Find, Records, Segments, type Column} from './Records'
import {
  ArchiveButton, ArchivedNote, Back, DetailTitle, Due, HistoryRows, Info, LinkButton,
  Missing, NoData, Notice, OnlyArchived, Section, Stats, YearFilter,
} from './Views'

type View='all'|'open'|'sent'|'changed'
const activityDate=(d:Delivery)=>dateCN(d.sent_at||d.due_date||d.created_at)
const changed=(p:Biz,d:Delivery)=>d.status==='sent'&&d.version_ids.some(id=>{
  const curr=p.ix.fromDocument(id)
  return curr&&id!==curr.id
})

export function Deliveries({p}:{p:Biz}) {
  if(!p.id)return <DeliveryList p={p}/>
  const delivery=p.state.deliveries.find(d=>d.id===p.id)
  return delivery?<DeliveryDetail p={p} d={delivery}/>:<Missing p={p} page="deliveries" label="交付记录"/>
}

export function DeliveryButton({p,projectId}:{p:Biz;projectId?:string}) {
  if(!p.ix.manage||projectId&&(!p.ix.projectOpen(projectId)||p.ix.project(projectId)?.status==='completed'))return null
  return <Button variant="primary" size={projectId?'sm':'md'} icon={Plus}
    onClick={()=>p.edit({type:'delivery',projectId})}>新建交付批次</Button>
}

export function DeliveryBadge({d}:{d:Delivery}) {
  return <Badge tone={deliveryTone[d.status]} dot>
    {d.status==='sent'?d.mode==='local'?'已发送 · 模拟':'已发送':deliveryLabels[d.status]}
  </Badge>
}

export function DeliveryList({p,project}:{p:Biz;project?:Project}) {
  const [view,setView]=useState<View>('all')
  const [query,setQuery]=useState('')
  const [year,setYear]=useState('')
  const [archived,setArchived]=useState(false)
  const {ix}=p
  const scope=project?ix.deliveries(project.id):p.state.deliveries
  const all=scope.filter(d=>(d.archived||!project&&!ix.projectOpen(d.project_id))===archived&&activityDate(d).startsWith(year))
  const sent=all.filter(d=>d.status==='sent')
  const open=all.filter(d=>d.status!=='sent')
  const revised=sent.filter(d=>changed(p,d))
  const groups={all,sent,open,changed:revised}
  const projectName=(d:Delivery)=>ix.project(d.project_id)?.title||'项目不可见'
  const rows=groups[view].filter(d=>matches(query,d.title,d.to_email,d.cc_email,d.message_id,d.body,
    projectName(d),ix.customerName(d.customer_id),d.sent_at,d.due_date,
    ...d.version_ids.flatMap(id=>[ix.version(id)?.name,'V'+ix.version(id)?.version])))
    .sort(view==='open'?(a,b)=>(a.due_date||'9999').localeCompare(b.due_date||'9999')||byLatest(a,b):byLatest)
  const cols:Column<Delivery>[]=[
    {title:'交付批次 / 收件人',width:project?'33%':'27%',sort:d=>d.title,
      cell:d=><Cell title={d.title} subtitle={d.to_email} icon={<span className="biz-document"><Mail size={17}/></span>}/>},
    ...(!project?[{title:'项目 / 客户',width:'22%',sort:projectName,cell:(d:Delivery)=>
      <Cell title={projectName(d)} subtitle={ix.customerName(d.customer_id)}/> }]:[]),
    {title:'交付状态',sort:d=>d.status,cell:d=><DeliveryBadge d={d}/>},
    {title:'附件版本',sort:d=>d.version_ids.length,cell:d=>{
      const v=ix.version(d.version_ids[0])
      const diff=changed(p,d)
      const last=v&&ix.fromDocument(v.id)
      return v?<Cell title={d.version_ids.length===1?(d.status==='sent'?'实发 ':'已选 ')+'V'+v.version:d.version_ids.length+' 份附件'}
        subtitle={diff?<span className="biz-accent">{d.version_ids.length===1?'库内 V'+last?.version:'部分文件已更新'}</span>:undefined}/>:<span className="biz-small">待核对</span>
    }},
    {title:'发送 / 计划日期',sort:activityDate,cell:d=>d.status==='sent'?dateCN(d.sent_at):<Due date={d.due_date}/>},
    {title:'',width:'34px',cell:()=> <ChevronRight size={16} className="biz-chevron"/>},
  ]
  return <>
    {!project?<PageTitle title="交付记录" subtitle="按发送年度查看已发批次。待交付按计划日期统计，无计划日期时按创建日期。"
      actions={ix.manage?<DeliveryButton p={p}/>:<Badge>只读</Badge>}/>:
      <div className="biz-subhead"><h3>分批交付与邮件凭证</h3><DeliveryButton p={p} projectId={project.id}/></div>}
    {!project&&!archived&&<Stats items={[
      {label:'待交付批次',value:open.length,info:open.filter(d=>past(d.due_date)).length+' 批已逾期',icon:CalendarClock,tone:open.length?'amber':'gray'},
      {label:'已发送批次',value:sent.length,info:'客户验收另行登记',icon:CircleCheck,tone:'green'},
      {label:'留档邮件',value:sent.filter(d=>d.message_id).length,info:sent.filter(d=>d.mode==='local').length+' 封为本地模拟',icon:MailCheck},
      {label:'实发版与最新不同',value:revised.length,info:'可对比两个版本',icon:FileDiff,tone:'purple'},
    ]}/>}
    {archived&&all.some(d=>!d.archived)&&<Notice>所属业务已归档的交付批次也会在此列出。</Notice>}
    <section className="panel biz-list">
      <div className="biz-toolbar">
        <Segments<View> label="交付状态" value={view} onChange={setView} options={[
          {value:'all',label:'全部',count:all.length},{value:'open',label:'待交付',count:open.length},
          {value:'sent',label:'已发送',count:sent.length},{value:'changed',label:'版本有变',count:revised.length},
        ]}/>
        <div className="biz-filters">
          <Find value={query} setValue={setQuery} label="搜索批次、附件或收件人"/>
          <YearFilter label="交付年度" dates={scope.map(activityDate)} value={year} set={setYear}/>
          <OnlyArchived value={archived} onChange={v=>{setArchived(v);setView('all')}}/>
        </div>
      </div>
      <Records<Delivery> cols={cols} rows={rows} key={[query,year,view,archived].join('-')}
        onOpen={d=>p.go('deliveries',d.id)} rowLabel={d=>d.title}
        empty={query||year||view!=='all'?'未找到符合条件的交付批次。':archived?'暂无已归档批次。':'当前项目范围内暂无交付批次。'}/>
    </section>
  </>
}

function DownloadProof({p,id}:{p:Biz;id:string}) {
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  async function download(){
    if(busy)return
    setError('');setBusy(true)
    try{
      const response=await fetch('/api/deliveries/'+encodeURIComponent(id)+'/eml',{credentials:'same-origin',cache:'no-store'})
      if(!response.ok){
        const payload=await response.json().catch(()=>null)
        throw new Error(payload?.detail||'无法下载这份发件凭证')
      }
      if(!response.headers.get('Content-Type')?.includes('message/rfc822'))throw new Error('未找到原始邮件，请核实凭证是否可用。')
      const url=URL.createObjectURL(await response.blob())
      const link=document.createElement('a')
      link.href=url;link.download='交付凭证-'+id.slice(0,12)+'.eml'
      document.body.append(link);link.click();link.remove()
      window.setTimeout(()=>URL.revokeObjectURL(url),30000)
      void p.refresh().catch(()=>undefined)
    }catch(err){setError(textError(err))}
    finally{setBusy(false)}
  }
  return <div className="biz-stack">
    <Button loading={busy} variant="soft" icon={Download} onClick={download}>下载原始邮件 .eml</Button>
    {error&&<Notice tone="red">{error}</Notice>}
  </div>
}

function Evidence({p,id,sent}:{p:Biz;id:string;sent:boolean}) {
  const v=p.ix.version(id)
  const latest=p.ix.fromDocument(id)
  if(!v)return <Notice tone="amber">当前无法查看附件，缺少可核对的版本依据。</Notice>
  const newer=latest&&latest.id!==v.id
  const label=sent?'实发':'选定'
  return <article className="biz-evidence">
    <div className="biz-inline">
      <span className="biz-document"><FileText size={18}/></span>
      <Cell title={v.name} subtitle={sizeText(v.size)+' · '+p.ix.userName(v.user_id)+' 上传'}/>
    </div>
    <div className="biz-proof-pair">
      <button type="button" onClick={()=>p.openFile(v.id)}>
        <span>{label}版</span><b>V{v.version}</b><small>{dateCN(v.created_at)} 上传</small>
      </button>
      <ArrowRight size={18} aria-hidden/>
      {latest?<button type="button" onClick={()=>p.openFile(latest.id)}>
        <span>库内最新</span><b>V{latest.version}</b><small>{dateCN(latest.created_at)} 上传</small>
      </button>:<span>当前版本待核对</span>}
    </div>
    {latest&&<div className="biz-small">{newer?
      (latest.sha256===v.sha256?'版本号不同，留档的内容指纹相同。':label+'版本与库内最新版的内容指纹不同。'):
      label+'版本与库内最新版本相同。'}</div>}
    {v.note&&<div className="biz-pre"><span className="biz-small">{label}版说明　</span>{v.note}</div>}
    {newer&&latest.note&&<div className="biz-pre"><span className="biz-small">最新版说明　</span>{latest.note}</div>}
    <div className="biz-digest">SHA-256　{v.sha256}</div>
    <div className="biz-actions">
      <Button variant="primary" icon={ShieldCheck} onClick={()=>p.openFile(id,'verify')}>核对手头文件</Button>
      <Button icon={FileText} onClick={()=>p.openFile(id)}>查看{label}件</Button>
      {newer&&<Button icon={FileDiff} onClick={()=>p.openFile(latest.id,'diff',v.id)}>对比 V{v.version} / V{latest.version}</Button>}
    </div>
  </article>
}

function DeliveryDetail({p,d}:{p:Biz;d:Delivery}) {
  const {ix}=p
  const project=ix.project(d.project_id)
  const parentOpen=ix.projectOpen(d.project_id)
  const manager=parentOpen&&ix.manage
  const sent=d.status==='sent'
  const local=d.mode==='local'
  const editing=manager&&!d.archived&&(d.status==='draft'||d.status==='failed')
  const configChanged=d.mode!==p.state.config.mail_mode||d.cc_email!==p.state.config.cc_email
  const send=editing&&d.status==='draft'&&!configChanged
  return <>
    <Back p={p} page="deliveries" title="交付记录"/>
    <DetailTitle title={d.title} status={<DeliveryBadge d={d}/>}
      subtitle={<><LinkButton onClick={()=>p.go('projects',d.project_id)}>{project?.title||'项目不可见'}</LinkButton> · {ix.customerName(d.customer_id)}</>}
      actions={<>
        {manager&&d.status!=='sending'&&<ArchiveButton small p={p} entity="deliveries" item={d} title={d.title}/>}
        {editing&&<Button icon={Pencil} onClick={()=>p.edit({type:'delivery',delivery:d})}>编辑草稿</Button>}
        {send&&<Button variant="primary" icon={Send} onClick={()=>p.edit({type:'send',delivery:d})}>{local?'模拟发送':'确认发送'}</Button>}
      </>}/>
    <ArchivedNote item={d} parentClosed={!parentOpen}/>
    {sent?<Notice tone={local?'blue':'green'}>
      {local?'已完成本地模拟发送，未向外部邮箱投递。':'邮件服务器已接受。'}客户签收情况需另行核实，验收凭证在项目概览登记。
    </Notice>:d.status==='failed'?<Notice tone="red">
      {d.error||'未能完成发送。'}请先人工核对收件情况，确认未发出后再编辑并保存草稿。
    </Notice>:d.status==='sending'?<Notice tone="blue">正在发送，稍后刷新查看发件结果。</Notice>:configChanged?
      <Notice tone="amber">发件配置已变化，请编辑并保存草稿，重新核对抄送地址和发件模式。</Notice>:
      <Notice tone="blue">{local?'本地演示模式，仅生成邮件凭证。':'SMTP 模式，确认后会实际投递邮件。'}草稿使用下方选定的文件版本。</Notice>}
    <div className="biz-split biz-delivery">
      <div className="biz-stack">
        <Section title={sent?'发件凭证':'邮件信息'} extra={<Badge tone={local?'gray':'blue'}>{local?'本地模拟':'SMTP'}</Badge>}>
          <div className="biz-stack">
            <Info items={[
              ['收件人',d.to_email],['抄送留档',d.cc_email],['经办人',ix.userName(d.user_id)],
              ['计划日期',d.due_date],
              ...(sent?[['发送时间',when(d.sent_at)],['邮件标识',d.message_id]] as [string,string][]:[]),
              ['邮件正文',d.body||'请查收随附交付文件。'],
            ]}/>
            {sent&&<><MailProof id={d.id}/><DownloadProof p={p} id={d.id}/></>}
          </div>
        </Section>
        <HistoryRows p={p} entity="deliveries" id={d.id}/>
      </div>
      <Section title={(sent?'实发附件':'选定附件')+' · '+d.version_ids.length} extra={changed(p,d)&&<Badge tone="amber">库内已有新版本</Badge>}>
        {d.version_ids.length?d.version_ids.map(id=><Evidence p={p} key={id} id={id} sent={sent}/>):<NoData>没有可核对的附件。</NoData>}
      </Section>
    </div>
  </>
}
