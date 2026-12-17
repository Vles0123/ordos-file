import {useState} from 'react'
import {Check, FileCheck2, FilePlus2, PenLine, Send, X} from 'lucide-react'
import type {Contract, Project} from '../types'
import {Badge, Money} from '../ui'
import {Attachments} from './Attachments'
import {today} from './common'
import {Amount, Area, Form, Input, Pair, Select, options, requireAttachments} from './Form'
import {projectLabels, stageLabels} from './labels'
import {byLatest, type Biz} from './model'
import {Prerequisite} from './PeopleForms'
import {Info, Notice, VersionReference} from './Views'

type Props={p:Biz;close:()=>void}

export function ContractForm({p,close,opportunityId,contract:c}:Props&{opportunityId?:string;contract?:Contract}) {
  const opportunities=p.state.opportunities
    .filter(o=>p.ix.opportunityOpen(o.id)&&(o.stage!=='lost'||o.id===c?.opportunity_id)).sort(byLatest)
  const [opportunity,setOpportunity]=useState(c?.opportunity_id||opportunityId||'')
  const [ids,setIds]=useState<string[]>(c?[c.version_id]:[])
  const selected=p.ix.opportunity(opportunity)
  const customerId=selected?.customer_id
  if(!opportunities.length)return <Prerequisite p={p} close={close} title="新建合同" description="需要一条在跟进或已转化的商机" action="新建商机" to={['opportunities','','new']}/>
  return <Form title={c?'编辑合同':'新建合同'} subtitle={c?'更换附件不影响已经保存的文件版本。':'先保存草稿，核对金额和版本后提交审批。'}
    close={close} label={c?'保存修改':'保存草稿'} icon={FilePlus2} width={665} submit={async data=>{
      requireAttachments(ids)
      const payload={...data,amount:Number(data.amount),version_id:ids[0]}
      const {id}=await p.post(c?'/contracts/'+c.id:'/contracts',c?payload:{...payload,opportunity_id:opportunity})
      p.done(c?'合同草稿已更新':'合同草稿已创建',c?undefined:['contracts',id])
    }}>
    <Select label="关联商机" value={opportunity} set={v=>{setOpportunity(v);setIds([])}} required disabled={!!c||!!opportunityId}
      placeholder="选择商机及所属客户" options={opportunities.map(o=>[o.id,o.title+' · '+p.ix.customerName(o.customer_id)+' · '+stageLabels[o.stage]])}/>
    <Input name="title" label="合同名称" initial={c?.title} required placeholder="输入合同全称"/>
    <Pair>
      <Input name="number" label="合同编号" initial={c?.number} required placeholder="如 HT-2026-001"/>
      <Amount key={opportunity} label="合同金额（元）" initial={c?.amount||selected?.amount||undefined}/>
    </Pair>
    <Attachments key={'contract-'+opportunity} p={p} label="合同文件" required single
      initialDocument={c&&p.ix.version(c.version_id)?.document_id}
      target={{customer_id:customerId,opportunity_id:opportunity}} ids={ids} set={setIds}/>
    <Area label="备注" name="notes" rows={2} initial={c?.notes} placeholder="可记录特殊约定或版本变化"/>
  </Form>
}

export function ContractAction({p,close,type,contract:c}:Props&{type:'submit'|'review'|'sign';contract:Contract}) {
  const [decision,setDecision]=useState<'approve'|'reject'|''>('')
  const [confirmed,setConfirmed]=useState(false)
  const isSign=type==='sign'
  const isReview=type==='review'
  const rejected=decision==='reject'
  const version=p.ix.version(c.version_id)
  const newer=p.ix.fromDocument(c.version_id)
  const details={
    submit:{title:'提交合同审批',label:'确认提交',icon:Send},
    review:{title:'审批合同',label:rejected?'确认驳回':decision?'确认通过':'确认审批结果',icon:FileCheck2},
    sign:{title:'登记实际签约',label:'确认签约并立项',icon:PenLine},
  }[type]
  return <Form {...details} close={close} width={598} subtitle={c.title} danger={rejected}
    disabled={!version||(isReview&&!decision)||(isSign&&!confirmed)}
    submit={async data=>{
      const url='/contracts/'+c.id+'/'+type
      const bound={version_id:c.version_id,updated_at:c.updated_at}
      if(isReview){
        if(!decision)throw new Error('请选择审批结果')
        if(rejected&&!data.comment)throw new Error('请填写驳回原因，说明待修改事项')
        await p.post(url,{...bound,approved:!rejected,comment:data.comment})
        p.done(rejected?'合同已驳回，可修订后再次提交':'审批通过，待实际签约')
      }else if(isSign){
        if(!confirmed)throw new Error('请确认双方已完成实际签约')
        const {id}=await p.post(url,{...bound,signed_date:data.signed_date})
        p.done('签约已登记，已关联履约项目',['projects',id])
      }else{
        await p.post(url,{updated_at:c.updated_at})
        p.done('已提交老板审批')
      }
    }}>
    <Info items={[
      ['客户',p.ix.customerName(c.customer_id)],['合同编号',c.number],['合同金额',<Money value={c.amount}/>],
      ['关联商机',p.ix.opportunity(c.opportunity_id)?.title],
      ...(c.notes?[['备注',c.notes] as [string,string]]:[]),
    ]}/>
    <div className="biz-files">
      <div className="biz-between"><strong>{isSign?'获批版本':'送审版本'}</strong><Badge tone="purple">{version?'V'+version.version:'不可见'}</Badge></div>
      <VersionReference p={p} id={c.version_id}/>
      {version&&<span className="biz-digest">SHA-256　{version.sha256}</span>}
    </div>
    {newer&&newer.id!==c.version_id&&<Notice tone="amber">文件库已有 V{newer.version}，本次操作仍对应 V{version?.version}。请对比后再确认。</Notice>}
    {isReview?<div className="biz-stack">
      <div className="biz-decision" role="group" aria-label="审批结果">
        <button type="button" aria-pressed={decision==='approve'} onClick={()=>setDecision('approve')}><Check size={17}/>审批通过</button>
        <button type="button" aria-pressed={rejected} onClick={()=>setDecision('reject')}><X size={17}/>驳回修改</button>
      </div>
      <Area required={rejected} name="comment" label="审批意见" rows={3} placeholder={rejected?'说明需要修改的内容':'填写意见（可选）'}/>
    </div>:isSign?<div className="biz-stack">
      <Input name="signed_date" type="date" label="实际签约日期" initial={today()} max={today()} required/>
      <Notice tone="blue">登记后将锁定合同版本并生成关联项目。请在双方已完成实际签署后操作。</Notice>
      <label className="biz-check"><input type="checkbox" checked={confirmed} onChange={ev=>setConfirmed(ev.target.checked)}/>
        我已核对，双方实际签署的内容与获批版本一致
      </label>
    </div>:<Notice tone="blue">提交后该合同暂时停止编辑。老板审批通过后，再登记实际签约日期。</Notice>}
  </Form>
}

export function ProjectForm({p,close,project}:Props&{project:Project}) {
  const [status,setStatus]=useState(project.status)
  return <Form title="编辑项目" close={close} subtitle={p.ix.customerName(project.customer_id)}
    label="保存修改" submit={async data=>{
      await p.post('/projects/'+project.id,{...data,status,updated_at:project.updated_at})
      p.done('项目已更新')
    }}>
    <Input name="title" label="项目名称" initial={project.title} required/>
    <Pair>
      <Select label="项目状态" required options={options(projectLabels).filter(([k])=>k!=='completed'||project.status==='completed')} value={status} set={setStatus}/>
      <Input name="due_date" type="date" label="计划完成日期" initial={project.due_date}/>
    </Pair>
    <Area label="项目说明" name="notes" rows={5} initial={project.notes} placeholder="进度、交付要求、项目备注等"/>
    {project.status==='completed'&&status!=='completed'?<Notice tone="amber">重新开启会保留上次验收记录，再次完成时需重新验收。</Notice>:
      <Notice tone="blue">在项目概览登记验收后，系统会将项目标为已完成。票款独立跟踪。</Notice>}
  </Form>
}
