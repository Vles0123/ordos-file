import {useState} from 'react'
import {
  Check, ChevronRight, CircleAlert, FileCheck2, FileDiff, FileText, FolderOpen,
  Pencil, PenLine, Plus, Send, ShieldCheck,
} from 'lucide-react'
import type {Contract} from '../types'
import {Badge, Button, Money, PageTitle, sizeText} from '../ui'
import {dateCN, matches, when} from './common'
import {contractLabels, contractTone} from './labels'
import {byLatest, type Biz} from './model'
import {Cell, Find, Records, Segments} from './Records'
import {
  ArchiveButton, ArchivedNote, Back, DetailTitle, HistoryRows, Info, LinkButton, Missing,
  NoData, Notice, OnlyArchived, Section, VersionReference, YearFilter,
} from './Views'

type View='all'|Contract['status']
const choices:Contract['status'][]=['pending','approved','signed','draft','rejected']

export function Contracts({p}:{p:Biz}) {
  const [view,setView]=useState<View>('all')
  const [query,setQuery]=useState('')
  const [year,setYear]=useState('')
  const [archived,setArchived]=useState(false)
  const {ix}=p
  if(p.id){
    const c=ix.contract(p.id)
    return c?<ContractDetail p={p} c={c}/>:<Missing p={p} page="contracts" label="合同"/>
  }
  const all=p.state.contracts.filter(c=>ix.contractOpen(c)!==archived&&dateCN(c.created_at).startsWith(year))
  const rows=all.filter(c=>view==='all'||view===c.status)
    .filter(c=>matches(query,c.number,c.title,ix.customerName(c.customer_id),ix.opportunity(c.opportunity_id)?.title,
      ix.version(c.version_id)?.name,c.notes,c.signed_date,c.review_comment)).sort(byLatest)
  return <>
    <PageTitle title="合同审批" subtitle="按指定文件版本审批，确认实际签约后自动建立项目。"
      actions={<Button variant="primary" icon={Plus} onClick={()=>p.edit({type:'contract'})}>新建合同</Button>}/>
    {archived&&all.some(c=>!c.archived)&&<Notice>包含所属客户或商机已归档的合同。恢复上级记录后可继续维护。</Notice>}
    <section className="panel biz-list">
      <div className="biz-toolbar">
        <Segments<View> value={view} onChange={setView} label="合同状态" options={[
          {value:'all',label:'全部',count:all.length},...choices.map(value=>({
            value,label:contractLabels[value],count:all.filter(c=>c.status===value).length,
          }))]}/>
        <div className="biz-filters">
          <Find value={query} setValue={setQuery} label="搜索合同、编号或客户"/>
          <YearFilter dates={p.state.contracts.map(c=>c.created_at)} value={year} set={setYear} label="创建年度"/>
          <OnlyArchived value={archived} onChange={v=>{setArchived(v);setView('all')}}/>
        </div>
      </div>
      <Records<Contract> rows={rows} key={[query,year,view,archived].join('-')} onOpen={c=>p.go('contracts',c.id)} rowLabel={c=>c.title}
        empty={query||year||view!=='all'?'没有匹配的合同。':archived?'暂无已归档的合同。':'还没有合同，可先从商机新建合同草稿。'}
        cols={[
          {title:'合同 / 编号',width:'27%',sort:c=>c.title,cell:c=><Cell icon={<span className="biz-document"><FileText size={17}/></span>} title={c.title} subtitle={c.number}/>},
          {title:'客户',sort:c=>ix.customerName(c.customer_id),cell:c=><span className="biz-ellip" title={ix.customerName(c.customer_id)}>{ix.customerName(c.customer_id)}</span>},
          {title:'合同金额',right:true,sort:c=>c.amount,cell:c=><Money value={c.amount}/>},
          {title:'状态',sort:c=>contractLabels[c.status],cell:c=><Badge dot tone={contractTone[c.status]}>{contractLabels[c.status]}</Badge>},
          {title:'合同版本',sort:c=>ix.version(c.version_id)?.version||0,cell:c=>{
            const v=ix.version(c.version_id)
            return v?<LinkButton onClick={()=>p.openFile(v.id)}>V{v.version}</LinkButton>:'—'
          }},
          {title:'更新日期',sort:c=>c.updated_at,cell:c=>dateCN(c.updated_at)},
          {title:'',width:'34px',cell:()=> <ChevronRight size={16} className="biz-chevron"/>},
        ]}/>
    </section>
  </>
}

function Path({c}:{c:Contract}) {
  const progress:{[K in Contract['status']]:number}={draft:0,pending:1,rejected:1,approved:2,signed:4}
  const n=progress[c.status]
  const steps=['合同草稿',c.status==='rejected'?'审批驳回':'老板审批','实际签约','自动立项']
  return <ol className="panel biz-path" aria-label="合同流程">{steps.map((text,i)=>{
    const failed=i===1&&c.status==='rejected'
    return <li key={text} className={failed?'rejected':i<n?'done':i===n?'now':''} aria-current={i===n?'step':undefined}>
      <span>{failed?<CircleAlert size={16}/>:i<n?<Check size={15}/>:i+1}</span>{text}
    </li>
  })}</ol>
}

function ContractDetail({p,c}:{p:Biz;c:Contract}) {
  const {ix}=p
  const o=ix.opportunity(c.opportunity_id)
  const project=ix.project(c.project_id)
  const version=ix.version(c.version_id)
  const latest=ix.fromDocument(c.version_id)
  const revisions=version?ix.versions(version.document_id):[]
  const open=ix.contractOpen(c)
  const ready=open&&o?.stage!=='lost'
  const signed=c.status==='signed'
  const editable=ready&&(c.status==='draft'||c.status==='rejected')
  const canReview=ready&&c.status==='pending'&&ix.isBoss
  const approved=c.status==='approved'||signed
  const selected=approved?'获批':c.status==='draft'?'草稿':'送审'
  return <>
    <Back p={p} page="contracts" title="合同审批"/>
    <DetailTitle title={c.title} status={<Badge dot tone={contractTone[c.status]}>{contractLabels[c.status]}</Badge>}
      subtitle={<>{c.number} · <LinkButton onClick={()=>p.go('customers',c.customer_id)}>{ix.customerName(c.customer_id)}</LinkButton> · 创建于 {dateCN(c.created_at)}</>}
      actions={<>
        {ix.opportunityOpen(c.opportunity_id)&&<ArchiveButton small p={p} entity="contracts" item={c} title={c.title}/>}
        {editable&&<>
          <Button icon={Pencil} onClick={()=>p.edit({type:'contract',contract:c})}>编辑合同</Button>
          <Button icon={Send} variant="primary" onClick={()=>p.edit({type:'submit',contract:c})}>{c.status==='rejected'?'重新提交审批':'提交审批'}</Button>
        </>}
        {canReview&&<Button icon={FileCheck2} variant="primary" onClick={()=>p.edit({type:'review',contract:c})}>审批合同</Button>}
        {ready&&c.status==='approved'&&<Button variant="primary" icon={PenLine} onClick={()=>p.edit({type:'sign',contract:c})}>登记签约</Button>}
        {project&&<Button variant="primary" icon={FolderOpen} onClick={()=>p.go('projects',project.id)}>查看项目</Button>}
      </>}/>
    <ArchivedNote item={c} parentClosed={!ix.opportunityOpen(c.opportunity_id)}/>
    <Path c={c}/>
    {open&&o?.stage==='lost'&&<Notice tone="amber">关联商机已失单，需先恢复商机阶段才能继续审批或签约。</Notice>}
    {ready&&c.status==='pending'&&!ix.isBoss&&<Notice tone="blue">合同已提交老板审批，当前锁定送审版本。</Notice>}
    {ready&&c.status==='approved'&&<Notice tone="blue">审批已通过。双方实际签署后再登记日期，系统将据此自动立项。</Notice>}
    {ready&&c.status==='rejected'&&<Notice tone="amber">老板已驳回。{c.review_comment||'请编辑合同并重新提交。'}</Notice>}
    <div className="biz-split">
      <div className="biz-stack">
        <Section title="合同信息">
          <Info items={[
            ['合同编号',c.number],['合同金额',<Money value={c.amount}/>],
            ['关联商机',o?<LinkButton onClick={()=>p.go('opportunities',o.id)}>{o.title}</LinkButton>:'—'],
            ['签约日期',c.signed_date||'待实际签约'],
            ['关联项目',project?<LinkButton onClick={()=>p.go('projects',project.id)}>{project.title}</LinkButton>:'未立项'],
            ['备注',c.notes],
          ]}/>
        </Section>
        <Section title="审批结果" extra={c.reviewed_at&&<Badge tone={approved?'green':'red'}>{approved?'已通过':'已驳回'}</Badge>}>
          {c.reviewed_at?<Info items={[
            ['审批人',ix.userName(c.reviewer_id)],['审批时间',when(c.reviewed_at)],
            ['审批版本',version?<LinkButton onClick={()=>p.openFile(version.id)}>V{version.version} · {version.name}</LinkButton>:'不可见'],
            ['审批意见',c.review_comment||'无补充意见'],
          ]}/>:<NoData>{c.status==='pending'?'等待老板审批指定版本。':'草稿尚未提交审批。'}</NoData>}
        </Section>
        <HistoryRows p={p} entity="contracts" id={c.id}/>
      </div>
      <div className="biz-stack">
        <Section title={signed?'签约登记所依据的获批文件':selected+'文件'}
          extra={version&&<Button size="sm" variant="soft" icon={ShieldCheck} onClick={()=>p.openFile(version.id,'verify')}>核对文件</Button>}>
          {version?<div className="biz-stack">
            <VersionReference p={p} id={version.id} roleLabel={selected}/>
            <Info items={[
              ['上传人',ix.userName(version.user_id)],['上传时间',when(version.created_at)],
              ['版本说明',version.note],['SHA-256',<span className="biz-digest">{version.sha256}</span>],
            ]}/>
            {latest&&latest.id!==c.version_id&&<Notice tone="amber">合同固定关联 V{version.version}。库内已有 V{latest.version}，不会自动替换。</Notice>}
          </div>:<NoData>当前无法查看合同依据，需核实文件权限。</NoData>}
        </Section>
        <Section title={'文件版本历史 · '+revisions.length}>
          {revisions.map(v=><div className="biz-file-row" key={v.id}>
            <button type="button" className="biz-row-open" onClick={()=>p.openFile(v.id)}>
              <Cell title={'V'+v.version+'　'+v.name} subtitle={when(v.created_at)+' · '+ix.userName(v.user_id)+' · '+sizeText(v.size)}/>
            </button>
            {c.version_id===v.id?<Badge tone="green">{selected}版</Badge>:
              <Button variant="ghost" size="sm" icon={FileDiff} onClick={()=>p.openFile(v.id,'diff',c.version_id)}>对比{selected}版</Button>}
          </div>)}
        </Section>
      </div>
    </div>
  </>
}
