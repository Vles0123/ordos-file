import {useState,useMemo,type FormEvent} from 'react'
import {Archive,ArrowRight, ArrowUpRight, BadgeCheck, ChevronRight, CircleCheck, CircleAlert, Download, FileCheck2, FileJson2, Filter, Fingerprint, FlaskConical, Info, LockKeyhole, Search, Shield, ShieldCheck, ShieldQuestion, UserRound, X} from 'lucide-react'
import type {Desk} from './App'
import type {Audit,Page} from './types'
import {Avatar,Badge,Button,Drawer,Empty,Field,Modal,PageTitle,Spinner,errMsg,fullTime} from './ui'
import {Copy,Pager,Picker} from './FileBits'
import {download,request} from './api'
import {indexState} from './business/model'
import {localVerify,asReport,type Exported,type Verdict} from './auditLocal'

type Online={ok:boolean;count:number;head:string;failed_id?:string;anchor_found?:boolean;corrupt_version_ids?:string[];corrupt_delivery_ids?:string[];corrupt_intake_ids?:string[];corrupt_resource_ids?:string[]}
const names:Record<string,string>={customers:'客户档案',contacts:'联系人',opportunities:'商机',followups:'跟进',contracts:'合同',projects:'项目',entries:'票款',deliveries:'交付',documents:'文件',shares:'传阅',users:'账号',versions:'文件版本',backups:'备份',resources:'机会资料',system:'工作区',work_tasks:'任务',payment_plans:'回款计划'}

function Independent({p,close}:{p:Desk;close:()=>void}){
  const [sample,setSample]=useState(()=>asReport(p.state.audit)),[anchor,setAnchor]=useState(''),[name,setName]=useState('本次会话的审计副本')
  const [result,setResult]=useState<Verdict>(),[busy,setBusy]=useState(false),[edit,setEdit]=useState(false),[patch,setPatch]=useState('')
  const [failure,setFailure]=useState('')
  const primary=sample.events.findIndex(x=>x.action.includes('发送')||x.action.includes('发件'))
  const row=primary<0?Math.max(0,sample.events.length-1):primary
  const event=sample.events[row]
  async function verify(modified=false){
    setBusy(true);setFailure('');setResult(undefined)
    const events=[...sample.events]
    if(modified&&event)events[row]={...event,detail:patch}
    try{setResult(await localVerify({...sample,events},anchor))}catch(e){setFailure(errMsg(e))}finally{setBusy(false)}
  }
  async function load(file:File){
    setFailure('');setResult(undefined);setEdit(false)
    try{
      if(file.size>50*1024*1024)throw new Error('浏览器校验上限为 50 MB，更大的文件请使用随附离线校验程序。')
      const data=JSON.parse(await file.text()) as Exported
      const verdict=await localVerify(data,anchor)
      if(!verdict.ok){setFailure(file.name+' · '+verdict.text);return}
      setSample(data);setName(file.name);setResult(verdict)
    }catch(e){setFailure(e instanceof SyntaxError?'文件格式不正确，请选择审计 JSON。':errMsg(e))}
  }
  function trial(){setPatch(event.detail+'〔副本改动〕');setEdit(true);setResult(undefined);setFailure('')}
  return <Modal title="独立复核" width={620} subtitle="在本浏览器重新计算摘要。文件和试改内容均不上传。" onClose={close}
    footer={<><Button onClick={close}>关闭</Button>{edit&&<Button variant="ghost" onClick={()=>{setEdit(false);setResult(undefined)}}>放弃副本改动</Button>}
    <Button icon={ShieldCheck} disabled={busy||!!failure} loading={busy} variant="primary" onClick={()=>verify(edit)}>{edit?'核验试改副本':'重新计算'}</Button></>}>
    <div className="nx-stack">
      <Picker headline="选择已导出的审计 JSON" icon={FileJson2} pick={files=>void load(files[0])} disabled={busy} detail="也可以直接核验当前已加载的审计副本。"/>
      <div className="nx-between nx-wrap"><b>{name}</b><Badge>{sample.count} 条</Badge></div>
      <Field label="独立保管的历史摘要（可选）"><input className="control" type="text" value={anchor} maxLength={64} placeholder="粘贴之前另存的 64 位 SHA-256" onChange={e=>{setAnchor(e.target.value);setResult(undefined)}}/></Field>
      {failure&&<div className="nx-error"><div>{failure}</div><button className="nx-link" onClick={()=>{setFailure('');setName('本次会话的审计副本');setSample(asReport(p.state.audit))}}>重新载入当前副本</button></div>}
      {result&&<div role="status" className={result.ok?'nx-note success':'nx-error'}>{result.ok?<CircleCheck size={17}/>:<CircleAlert size={16}/>} {result.text}</div>}
      {!failure&&event&&p.state.config.demo&&(edit?<div className="nx-stack">
         <div className="nx-note warn"><FlaskConical size={16}/>仅修改内存中第 {row+1} 条“{event.action}”的副本。保存的记录与文件不受影响。</div>
         <Field label="试改操作内容"><textarea className="control" rows={2} value={patch} maxLength={3000} onChange={e=>{setPatch(e.target.value);setResult(undefined)}}/></Field>
        </div>:<Button variant="soft" icon={FlaskConical} onClick={trial}>在副本里改一条记录试试</Button>)}
    </div>
  </Modal>
}
function AuditDetail({p,row,close}:{p:Desk;row:Audit;close:()=>void}){
  const ix=indexState(p.state)
  const v=row.entity==='versions'?ix.version(row.entity_id):row.entity==='documents'?ix.version(ix.doc(row.entity_id)?.latest_version_id||''):undefined
  const hasPage=['customers','contracts','opportunities','projects','deliveries','entries'].includes(row.entity)
  return <Drawer title={row.action} subtitle={fullTime(row.created_at)+' · '+ix.userName(row.user_id)} onClose={close} width={530}>
    <div className="nx-stack">
      <h3>{names[row.entity]||row.entity}</h3>
      <div className="nx-audit-full">{row.detail||'这条操作没有额外说明。'}</div>
      <div className="nx-wrap">
        {v&&<Button icon={ArrowUpRight} variant="soft" onClick={()=>{close();p.openFile(v.id)}}>查看 V{v.version} 文件</Button>}
        {hasPage&&<Button icon={ArrowUpRight} variant="soft" onClick={()=>p.go(row.entity as Page,row.entity_id)}>查看相关业务</Button>}
      </div>
      {([['本条摘要',row.hash],['前一条摘要',row.prev_hash],['操作编号',row.id],['对象编号',row.entity_id]] as const).map(([label,value])=><div key={label}>
        <div className="nx-between"><b>{label}</b><Copy value={value}/></div><div className="nx-hash">{value||'—'}</div></div>)}
      <div className="nx-note"><Info size={16}/>操作内容与上一条摘要一起参与计算。若需要识别整段历史被替换，请与独立保留的旧摘要交叉核对。</div>
    </div>
  </Drawer>
}
export default function AuditPage(p:Desk){
  const {state:s}=p,ix=useMemo(()=>indexState(s),[s])
  const [q,setQ]=useState(''),[person,setPerson]=useState(''),[entity,setEntity]=useState(''),[page,setPage]=useState(1)
  const [row,setRow]=useState<Audit>(),[anchor,setAnchor]=useState(''),[blobs,setBlobs]=useState(true),[busy,setBusy]=useState(false)
  const [verification,setVerification]=useState<Online>(),[error,setError]=useState(''),[dialog,setDialog]=useState(false)
  if(!ix.isBoss)return <div className="panel"><Empty title="仅老板可查看审计日志" icon={LockKeyhole} action={<Button onClick={()=>p.go('home')}>返回工作台</Button>}/></div>
  const rows=s.audit.filter(e=>(!p.id||e.entity_id===p.id||e.id===p.id)&&(!person||person===e.user_id)&&(!entity||entity===e.entity)&&[e.id,e.action,e.entity_id,e.detail,ix.userName(e.user_id),e.hash].join(' ').toLowerCase().includes(q.trim().toLowerCase()))
  const size=15,num=Math.max(1,Math.min(page,Math.ceil(rows.length/size)))
  const head=s.audit[0]?.hash||''
  async function check(){
    if(busy)return
    setError('');setVerification(undefined)
    if(anchor.trim()&&!/^[a-fA-F0-9]{64}$/.test(anchor.trim())){setError('请输入 64 位十六进制摘要，或留空。');return}
    setBusy(true)
    try{setVerification(await request<Online>('/audit/verify?blobs='+(blobs?'1':'0')+'&head='+anchor.trim().toLowerCase()));await p.refresh()}
    catch(e){setError(errMsg(e))}finally{setBusy(false)}
  }
  return <>
    <PageTitle title="审计日志" subtitle="按写入顺序记录操作。检查历史记录、库内原件和邮件留档是否发生变化。">
      <Button icon={FileCheck2} onClick={()=>setDialog(true)}>独立复核</Button>
      <Button icon={Download} variant="primary" onClick={()=>download('/api/audit/export')}>导出审计凭据</Button>
    </PageTitle>
    <div className="nx-stack">
      <section className="panel nx-audit-check">
        <div className="nx-audit-about">
          <div className="nx-row"><span className="nx-tile nx-purple"><ShieldCheck size={21}/></span><h2>连续摘要校验</h2><Badge tone="purple">{s.audit.length} 条事件</Badge></div>
          <div className="nx-between"><span className="nx-small">当前末尾摘要 · SHA-256</span><Copy value={head} label="复制摘要"/></div>
          <div className="nx-hash">{head}</div>
          <p>将摘要保存在另一台设备或独立保管处。仅凭本机连续记录，无法排除全部记录被重写的情况。</p>
        </div>
        <div className="nx-stack">
          <Field label="与独立保存的历史摘要对照（可选）"><input className="control" maxLength={64} placeholder="输入先前保管的 64 位摘要" value={anchor} onChange={e=>{setAnchor(e.target.value);setVerification(undefined)}}/></Field>
          <div className="nx-between nx-wrap"><label className="nx-check"><input type="checkbox" checked={blobs} onChange={e=>{setBlobs(e.target.checked);setVerification(undefined)}}/>同时检查原件与邮件</label>
            <Button variant="soft" icon={Fingerprint} loading={busy} onClick={check}>{busy?'核验中':'开始核验'}</Button></div>
          {verification&&<div className={(verification.ok?'nx-note success':'nx-error')} role="status">
            {verification.ok?<CircleCheck size={17}/>:<CircleAlert size={16}/>}
            <div>{verification.ok?verification.count+' 条审计记录校验通过'+(blobs?'，原件与邮件指纹一致。':'。'):'核验发现异常，请复核原始凭据。'}
              {verification.failed_id&&<div>首处异常 · {verification.failed_id}</div>}
              {verification.anchor_found!==undefined&&<div>独立摘要{verification.anchor_found?'已匹配':'未匹配'}</div>}
              {verification.head!==head&&<div>核验后有新增记录，可重新核验。</div>}
              {!!verification.corrupt_version_ids?.length&&<div>原件异常 {verification.corrupt_version_ids.map(id=><button className="nx-link" key={id} onClick={()=>p.openFile(id,'verify')}>{ix.version(id)?.name||id}</button>)}</div>}
              {!!verification.corrupt_intake_ids?.length&&<div>收件原件异常　{verification.corrupt_intake_ids.join('、')}</div>}
              {!!verification.corrupt_resource_ids?.length&&<div>机会资料原件异常　{verification.corrupt_resource_ids.join('、')}</div>}
              {!!verification.corrupt_delivery_ids?.length&&<div>邮件异常 {verification.corrupt_delivery_ids.map(id=><button className="nx-link" key={id} onClick={()=>p.go('deliveries',id)}>{s.deliveries.find(d=>d.id===id)?.title||id}</button>)}</div>}
            </div>
          </div>}
          {error&&<div className="nx-error">{error}</div>}
        </div>
      </section>
      <section className="panel nx-audit-log">
        <div className="nx-record-filters">
          <div className="control nx-searchbox nx-grow"><Search size={17}/><input value={q} placeholder="搜索操作、记录内容、对象编号或摘要" aria-label="搜索审计" onChange={e=>{setQ(e.target.value);setPage(1)}}/></div>
          <select className="control" aria-label="操作人" value={person} onChange={e=>{setPerson(e.target.value);setPage(1)}}><option value="">全部人员</option>{s.users.map(u=><option key={u.id} value={u.id}>{u.name}</option>)}</select>
          <select className="control" aria-label="业务类型" value={entity} onChange={e=>{setEntity(e.target.value);setPage(1)}}><option value="">全部类型</option>
            {Array.from(new Set(s.audit.map(e=>e.entity))).map(k=><option key={k} value={k}>{names[k]||k}</option>)}</select>
          {p.id&&<Button size="sm" icon={X} onClick={()=>p.go('audit')}>取消对象筛选</Button>}
        </div>
        <div className="nx-audit-line head"><span>时间</span><span>操作人</span><span>操作</span><span>记录内容</span><span>本条摘要</span><span/></div>
        {rows.slice((num-1)*size,num*size).map(e=><button className={'nx-audit-line '+(verification?.failed_id===e.id?'bad':'')} key={e.id} onClick={()=>setRow(e)}>
          <span>{fullTime(e.created_at)}</span>
          <span className="nx-row"><Avatar name={ix.userName(e.user_id)} size={25}/>{ix.userName(e.user_id)}</span>
          <span><Badge tone={e.entity==='versions'?'blue':e.entity==='deliveries'?'green':e.entity==='users'?'gray':'purple'}>{e.action}</Badge></span>
          <span className="nx-ell" title={e.detail}>{e.detail||'—'}</span>
          <code>{e.hash.slice(0,11)}…</code><ChevronRight size={15}/></button>)}
        {!rows.length&&<Empty icon={Search} title="没有匹配的记录"/>}
        <Pager count={rows.length} page={num} size={size} change={setPage}/>
      </section>
    </div>
    {row&&<AuditDetail p={p} row={row} close={()=>setRow(undefined)}/>}
    {dialog&&<Independent p={p} close={()=>setDialog(false)}/>}
  </>
}
