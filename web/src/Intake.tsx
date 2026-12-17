import {lazy, Suspense, useCallback, useEffect, useRef, useState, type FormEvent} from 'react'
import {
  ArrowLeft, ArrowRight, ArrowUpRight, BadgeCheck, Camera, Check, ChevronLeft, ChevronRight, CircleAlert,
  CircleCheck, FileCheck2, FileText, FileUp, Fingerprint, FolderCheck, FolderOpen, GitCompareArrows, Image as ImageIcon,
  Inbox, Info, LockKeyhole, MessageCircle, Paperclip, Plus, ReceiptText, RefreshCw, RotateCcw, Send, ShieldCheck,
  Sparkles, UsersRound, X
} from 'lucide-react'
import type {Desk} from './App'
import {ApiError, request} from './api'
import {Badge, Button, Empty, Field, Modal, Spinner, errMsg, fullTime, money, sizeText} from './ui'
import './intake.css'

const Pdf=lazy(()=>import('./Pdf'))
const tabs={pending:'待核对',archived:'已归档',dismissed:'暂存'}
const kinds={invoice:'发票',delivery:'交付照片',other:'其他资料'}
type Status=keyof typeof tabs
type Kind=keyof typeof kinds
type Subject={id:string;title:string;number:string;customer:string;customer_id:string;status:string}
type EvidenceFile={id:string;version:number;tons:string;cents:number}
type Match={
  kind:Kind;invoice:string;cents:number|null;batch:string;multiple:boolean;mixed:boolean
  project_id:string;customer_id:string;contract:string;reasons:string[];warnings:string[];conflict:boolean
  entry?:{id:string;number:string;cents:number;date:string;updated_at:string;match:boolean}|null
  difference?:{name:string;linked:EvidenceFile;latest:EvidenceFile;delta_cents:number;delta_tons:string}|null
  same?:{id:string;name:string;version:number}|null
}
type Row={
  id:string;status:Status;name:string;sha256:string;size:number;created_at:string;updated_at:string
  source:string;source_name:string;source_label:string;message_ref:string;owner_id:string;kind:Kind|''
  sent_at:number;revision:number;engine:string;locked_project_id:string;project_id:string;entry_id:string;version_id:string;reviewed_by:string
}
type Item=Row & {proposal:Match;evidence:string;message_text:string;notes:string;content:string;reason:string;
  comments:{content:string;owner_id:string;created_at:string}[]}
type Page={items:Row[];counts:Record<Status,number>;projects:Subject[];ocr:boolean;configured:boolean;reader:boolean;cloud_model?:string}
type Reply={channel?:'masked';quote:string;source:string;hint:string;model:string;project_id:string}
type Viewer={p:Desk;initialId?:string;close:()=>void;onCount:(n:number)=>void}
type Action='comment'|'dismiss'|'reopen'|'archive'
type Send=(file:File,caption:string,source:string,project:string,message:string)=>Promise<void>
const pathFor=(id:string)=>'/intake/'+encodeURIComponent(id)
const price=(c:number)=>money(c/100,c%100?2:0)
const unit=(v:string)=>Number(v).toLocaleString('zh-CN',{maximumFractionDigits:3})+' 吨'
const isPDF=(name:string)=>/\.pdf$/i.test(name)
const uid=()=>Array.from(crypto.getRandomValues(new Uint8Array(16)),i=>i.toString(16).padStart(2,'0')).join('')
const userName=(p:Desk,id:string)=>p.state.users.find(u=>u.id===id)?.name||'经办人'
const sourceTitle=(r:Row)=>r.source.endsWith('_group')?r.source_name:r.source_label

export default function Intake({p,initialId,close,onCount}:Viewer){
  const [tab,setTab]=useState<Status>(initialId?'archived':'pending'),[offset,setOffset]=useState(0)
  const [page,setPage]=useState<Page>(),[record,setRecord]=useState<Item>()
  const [mode,setMode]=useState<'start'|'new'|'item'>('start'),[stale,setStale]=useState(false)
  const [error,setError]=useState(''),[busy,setBusy]=useState(''),[refreshing,setRefreshing]=useState(false)
  const [success,setSuccess]=useState(''),[smallList,setSmallList]=useState(false)
  const selected=useRef(''),view=useRef(mode),listSerial=useRef(0),serial=useRef(0),live=useRef(true)
  const active=useRef<Item|undefined>(undefined),body=useRef<HTMLDivElement>(null)
  const waiting=!!busy
  const show=useCallback((item?:Item,create=false)=>{
    active.current=item;selected.current=item?.id||''
    view.current=create?'new':item?'item':'start'
    setRecord(item);setMode(view.current);setStale(false);setError('')
    if(item||create)setSmallList(false)
    body.current?.scrollTo({top:0})
  },[])
  const select=useCallback(async(id:string,quiet=false)=>{
    const ticket=++serial.current
    if(!quiet){setError('');setSuccess('')}
    selected.current=id
    try{
      const found=await request<Item>(pathFor(id))
      if(ticket!==serial.current||!live.current)return
      show(found)
    }catch(e){
      if(ticket===serial.current&&live.current){show();setError(errMsg(e))}
    }
  },[show])
  const load=useCallback(async(status:Status,start:number,force=false)=>{
    const ticket=++listSerial.current
    if(force)setRefreshing(true)
    try{
      const result=await request<Page>('/intake?status='+status+'&offset='+start)
      if(!live.current||ticket!==listSerial.current)return
      setPage(result);onCount(result.counts.pending)
      if(start>0&&result.items.length===0){setOffset(0);return}
      const existing=active.current
      if(existing&&existing.status===status){
        const latest=result.items.find(r=>r.id===existing.id)
        if((!latest&&result.counts[status]<=40&&!start)||latest&&latest.revision!==existing.revision){
          setStale(true)
          if(!latest)void p.refresh().catch(()=>{})
        }
      }else if(view.current==='start'&&!selected.current&&result.items.length>0){
        await select(result.items[0].id,true)
      }
    }catch(e){
      if(ticket===listSerial.current&&live.current){setError(errMsg(e));if(active.current)setStale(true)}
    }finally{if(live.current&&ticket===listSerial.current)setRefreshing(false)}
  },[onCount,p.refresh,select])
  useEffect(()=>{
    live.current=true
    if(initialId)void select(initialId)
    return ()=>{live.current=false;serial.current++;listSerial.current++}
  },[initialId,select])
  useEffect(()=>{
    // A list request started mid-write can arrive after its newer review response.
    // Wait for the mutation and compare only against the subsequent fresh list.
    if(waiting)return
    void load(tab,offset,true)
    const poll=()=>{if(document.visibilityState==='visible')void load(tab,offset)}
    const t=setInterval(poll,8500)
    document.addEventListener('visibilitychange',poll)
    return ()=>{clearInterval(t);document.removeEventListener('visibilitychange',poll);listSerial.current++}
  },[load,tab,offset,waiting])
  const refresh=async()=>{
    setError('');setSuccess('')
    if(record){
      const ticket=++serial.current
      try{
        const found=await request<Item>(pathFor(record.id))
        if(ticket!==serial.current||!live.current)return
        show(found);if(found.status!==tab){setTab(found.status);setOffset(0)}
      }catch(e){show();setError(errMsg(e))}
    }
    await load(tab,offset,true)
  }
  const change=(status:Status,start=0)=>{
    if(waiting)return
    setSuccess('');listSerial.current++;serial.current++;show()
    setPage(v=>v?{...v,items:[]}:v)
    setTab(status);setOffset(start)
    if(status===tab&&start===offset)void load(tab,offset,true)
  }
  const compose=()=>{
    if(waiting)return
    serial.current++;setSuccess('');show(undefined,true)
  }
  const send:Send=async(file,caption,source,project,message)=>{
    if(waiting)return
    listSerial.current++;setBusy(source);setError('');setSuccess('');serial.current++
    const form=new FormData()
    form.set('file',file,file.name);form.set('caption',caption);form.set('source',source);form.set('message',message)
    if(project)form.set('group_project',project)
    try{
      const r=await request<{item:Item;duplicate:boolean}>('/intake/upload',form)
      if(!live.current)return
      setOffset(0);setTab(r.item.status);show(r.item)
      if(r.duplicate)setSuccess('这份收件已处理过，已打开原记录。')
    }catch(e){if(live.current)setError(errMsg(e))}
    finally{if(live.current)setBusy('')}
  }
  const review=async(action:Action,values:Record<string,string>={})=>{
    if(!record||waiting||stale)return
    listSerial.current++;setBusy(action);setError('');setSuccess('');serial.current++
    let done=false
    try{
      const result=await request<{item?:Item;reused?:boolean}>(pathFor(record.id)+'/review',
        {action,revision:record.revision,evidence:record.evidence,...values})
      done=true
      const updated=result.item||await request<Item>(pathFor(record.id))
      if(!live.current)return
      setTab(updated.status);setOffset(0);show(updated)
      setSuccess(action==='dismiss'?'已暂存，原件和来源仍可查。':action==='reopen'?'已恢复，归档前请核对资料。':
        action==='comment'?'已补充说明，归属建议已更新。':result.reused?'已复用项目中相同的原件，没有新增版本。':'原件已归档，台账金额与交付状态未变。')
      await p.refresh().catch(()=>setError('保存成功，工作台仍需刷新。'))
    }catch(e){
      if(!live.current)return
      if(done){setError('处理已完成，请刷新查看结果。');setStale(true)}
      else if(e instanceof ApiError&&[403,404].includes(e.status)){show();setError(errMsg(e));void p.refresh().catch(()=>{})}
      else {setError(errMsg(e));if(e instanceof ApiError&&e.status===409)setStale(true)}
    }finally{if(live.current)setBusy('')}
  }
  const counts=page?.counts,rows=page?.items||[],all=counts?.[tab]||0
  return <Modal title={<span className="it-title"><Inbox size={21}/>收件助手
      {page&&<small className={page.configured?'it-live':''}>{page.configured?'已配置飞书入口':p.state.config.demo?'本机演示':'本机收件'}</small>}</span>}
      width={1260} className="it-modal" onClose={()=>{if(!waiting)close()}}>
    <div className={'it-grid'+(smallList?' it-list-open':'')}>
      <section className="it-index" aria-label="收件列表">
        <div className="it-actions"><Button icon={Plus} variant="primary" disabled={waiting} onClick={compose}>新收件</Button>
          <Button icon={RefreshCw} loading={refreshing} disabled={waiting} aria-label="刷新收件" title="刷新收件" onClick={refresh}/></div>
        <div className="it-tabs">{(Object.keys(tabs) as Status[]).map(t=><button key={t} disabled={waiting} aria-pressed={t===tab} onClick={()=>change(t)}>
          {tabs[t]}<b>{counts?.[t]??'–'}</b></button>)}</div>
        <div className="it-incoming">
          {smallList&&<button className="it-return" onClick={()=>setSmallList(false)}><ArrowLeft size={15}/>返回收件</button>}
          {rows.map(r=>{
            const Icon=isPDF(r.name)?FileText:ImageIcon
            return <button className="it-listing" aria-current={r.id===record?.id?'true':undefined} disabled={waiting} key={r.id} onClick={()=>select(r.id)}>
              <div><Icon size={16}/><strong title={r.name}>{r.name}</strong></div>
              <span>{r.source_label}<time>{fullTime(r.created_at).slice(5)}</time></span>
            </button>
          })}
          {page&&!refreshing&&!rows.length&&<div className="it-blank"><Inbox size={21}/>暂无{tabs[tab]}材料</div>}
        </div>
        {all>40&&<div className="it-pages"><Button size="sm" icon={ChevronLeft} aria-label="上一页收件" disabled={!offset||waiting} onClick={()=>change(tab,offset-40)}/>
          {offset+1}–{offset+rows.length} / {all}
          <Button size="sm" icon={ChevronRight} aria-label="下一页收件" disabled={offset+40>=all||waiting} onClick={()=>change(tab,offset+40)}/></div>}
        <div className="it-side-note"><ShieldCheck size={16}/><span>{page?.configured?'只收指定账号与项目群的材料':'原件保存在当前工作区'}<br/>归档前由经办人核对</span></div>
      </section>
      <div className="it-content">
        <div className="it-mobile"><Button icon={ArrowLeft} variant="ghost" size="sm" disabled={waiting} onClick={()=>setSmallList(true)}>全部收件 · {all}</Button>
          <div><Button icon={RefreshCw} size="sm" aria-label="更新收件" disabled={waiting} onClick={refresh}/>
          <Button icon={Plus} size="sm" variant="soft" disabled={waiting} onClick={compose}>新收件</Button></div></div>
        {(error||stale)&&<div className="it-callout it-warning" role="alert"><CircleAlert size={16}/><span>{error||(stale?'这份材料已更新，请重新核对。':'')}</span>
          <button className="nx-link" onClick={refresh} disabled={waiting}>刷新</button></div>}
        {success&&!error&&!stale&&<div className="it-callout" role="status"><CircleCheck size={16}/><span>{success}</span>
          <button aria-label="隐藏提示" onClick={()=>setSuccess('')}><X size={15}/></button></div>}
        <div className="it-body" ref={body}>
          {!page?error?<Empty title="暂时无法读取收件" action={<Button onClick={refresh}>重新载入</Button>}/>:<div className="nx-loading"><Spinner/>正在读取收件</div>:record?<Review key={record.id+'-'+record.revision+'-'+record.evidence}
            item={record} page={page} p={p} busy={busy} stale={stale} review={review} compose={compose}/>:
            mode==='new'||(tab==='pending'&&!rows.length&&!refreshing)?
            <Compose page={page} demo={p.state.config.demo} send={send} busy={busy}/>:
            refreshing||rows.length?<div className="nx-loading"><Spinner/>正在核对材料</div>:
            <Empty title={'暂无'+tabs[tab]+'材料'} description="收到的原件会先进入待核对。" action={<Button icon={Plus} onClick={compose}>新收件</Button>}/>}
        </div>
      </div>
    </div>
  </Modal>
}

function Compose({page,demo,send,busy}:{page:Page;demo:boolean;send:Send;busy:string}){
  const [file,setFile]=useState<File>(),[caption,setCaption]=useState(''),[drag,setDrag]=useState(false)
  const [fault,setFault]=useState(''),[preparing,setPreparing]=useState('')
  const chooser=useRef<HTMLInputElement>(null),key=useRef(uid()),sampleIds=useRef({demo_dm:uid(),demo_group:uid()})
  const test=page.projects.some(t=>t.id==='p-beimu')
  const locked=Boolean(busy||preparing)
  const choose=(f?:File)=>{
    if(locked||!f)return
    const issue=f.size>12*1024*1024?'文件超过 12 MB，请使用较小的原件。':!f.size?'原件是空文件。':
      !/\.(pdf|png|jpe?g|webp)$/i.test(f.name)?'请使用 PDF、PNG、JPG 或 WebP 文件。':''
    key.current=uid();setFault(issue);setFile(issue?undefined:f)
  }
  const sample=async(invoice:boolean)=>{
    if(locked)return
    const src=invoice?'demo_dm':'demo_group'
    setPreparing(src);setFault('')
    try{
      const response=await fetch('/intake/'+(invoice?'invoice.pdf':'delivery.png'),{cache:'no-store'})
      if(!response.ok)throw new Error('样张未加载，请重试。')
      const raw=await response.blob()
      if(raw.type==='text/html')throw new Error('此工作区没有安装样张。')
      const f=new File([raw],invoice?'北牧开票资料.pdf':'第二批交付现场.png',{type:raw.type})
      await send(f,invoice?'这是北牧牧业的发票':'第二批交付现场照片',src,invoice?'':'p-beimu',sampleIds.current[src])
    }catch(e){setFault(errMsg(e))}
    finally{setPreparing('')}
  }
  function submit(e:FormEvent){e.preventDefault();if(file&&!locked)void send(file,caption,'upload','',key.current)}
  return <div className="it-compose">
    <div className="it-intro">
      <span><Paperclip size={24}/></span>
      <div><h2>{page.configured?'转给助手，补一句说明':'收下一份材料'}</h2>
        <p>{page.configured?'在飞书转发给「脉络收件助手」，也可直接从这台电脑选择原件。':'选一张发票或交付照，核对项目和原件后再保存。'}</p></div>
    </div>
    <form className="it-form" onSubmit={submit}>
      <input hidden ref={chooser} type="file" accept=".pdf,.png,.jpg,.jpeg,.webp" aria-label="选择收件原件" disabled={locked} onChange={e=>{choose(e.target.files?.[0]);e.target.value=''}}/>
      <button type="button" className={'it-drop'+(drag?' it-drag':'')} disabled={locked} onClick={()=>chooser.current?.click()}
        onDragOver={e=>{e.preventDefault();if(!locked)setDrag(true)}} onDragLeave={()=>setDrag(false)}
        onDrop={e=>{e.preventDefault();setDrag(false);if(e.dataTransfer.files.length>1){setFault('请一次核对一份原件。');return}choose(e.dataTransfer.files[0])}}>
        {file?<><FileCheck2 size={27}/><strong>{file.name}</strong><span>{sizeText(file.size)} · 点击更换</span></>:
          <><FileUp size={28}/><strong>拖入原件，或点击选择</strong><span>PDF、JPG、PNG、WebP · 单份不超过 12 MB</span></>}
      </button>
      {fault&&<span role="alert" className="nx-field-error">{fault}</span>}
      <Field label="补一句说明（选填）">
        <input disabled={locked} className="control" value={caption} maxLength={1500} placeholder="这是北牧牧业的发票" onChange={e=>{setCaption(e.target.value);key.current=uid()}}/>
      </Field>
      <div className="it-at-end"><span>{page.ocr?'可用本机文字识别，结果请对照原件':'图片可补充说明，PDF 可提取文字'}</span>
        <Button type="submit" icon={ArrowRight} variant="primary" disabled={!file||locked||!!fault} loading={busy==='upload'}>{busy==='upload'?'正在读取原件':'开始核对'}</Button></div>
    </form>
    {demo&&test&&<section className="it-samples">
      <div className="it-divider">使用本机演示样张，不会向飞书发送消息</div>
      <div className="it-demo-cards">
        <button disabled={locked} onClick={()=>sample(true)}><i><ReceiptText size={23}/></i><span><strong>转发演示发票</strong><small>私聊转发 · 核对票号与清单</small></span>
          {preparing==='demo_dm'?<Spinner size={18}/>:<ArrowUpRight size={17}/>}</button>
        <button disabled={locked} onClick={()=>sample(false)}><i><img src="/intake/delivery.png" alt=""/></i>
          <span><strong>群内交付照</strong><small>项目群收件 · 核对第二批交付</small></span>
          {preparing==='demo_group'?<Spinner size={18}/>:<ArrowUpRight size={17}/>}</button>
      </div>
    </section>}
    {busy&&<div role="status" className="it-progress"><Spinner size={16}/>正在读取原件和匹配可见项目…</div>}
  </div>
}

function Contrast({p,d}:{p:Desk;d:NonNullable<Match['difference']>}){
  const change=d.delta_cents,weight=Number(d.delta_tons)
  return <section className="it-contrast" aria-label="交付清单版本差异">
    <div className="it-contrast-head"><span><GitCompareArrows size={17}/>台账关联的清单有新版</span>
      <button onClick={()=>p.openFile(d.latest.id,'diff',d.linked.id)} aria-label="查看清单版本对比">看对比 <ArrowUpRight size={14}/></button></div>
    <div className="it-delta">{change!==0?<><span>新版{change<0?'少':'多'}</span><strong>{price(Math.abs(change))}</strong></>:
      <><span>金额相同，净重变化</span><strong>{unit(d.delta_tons)}</strong></>}
      {change!==0&&weight!==0&&<small>净重{weight<0?'减少':'增加'} {unit(String(Math.abs(weight)))}</small>}</div>
    <div className="it-matrix">
      {[d.linked,d.latest].map((v,i)=><button key={v.id} title={d.name+' · V'+v.version} onClick={()=>p.openFile(v.id,'preview')}>
        <span><b>V{v.version}</b>{i?'最新清单':'台账附件'}</span><span>{unit(v.tons)}</span><strong>{price(v.cents)}</strong>
      </button>)}
    </div>
  </section>
}

function Original({item,p,busy,review,stale}:{item:Item;p:Desk;busy:string;stale:boolean;review:(a:Action,v?:Record<string,string>)=>Promise<void>}){
  const [tab,setTab]=useState<'original'|'text'>('original'),[failed,setFailed]=useState(false)
  const [message,setMessage]=useState('')
  const image='/api'+pathFor(item.id)+'/preview'
  const sent=fullTime(new Date(item.sent_at*1000).toISOString())
  const label=item.source==='upload'?'本机说明':item.source.endsWith('_group')?'群内说明':'转发说明'
  return <section className="it-source" aria-label="收件原件">
    <div className="it-tool"><div className="it-pair">
      <button aria-pressed={tab==='original'} onClick={()=>setTab('original')}>原件</button>
      <button aria-pressed={tab==='text'} onClick={()=>setTab('text')}>{item.engine==='ocr'?'识别文字':'提取文字'}</button>
    </div><span>{sizeText(item.size)} · {isPDF(item.name)?'PDF':item.name.split('.').pop()?.toUpperCase()}</span></div>
    {tab==='text'?<div className="it-extract">{item.content?<>{item.engine==='ocr'&&<div className="nx-small">本机识别结果，请核对图中数字和名称。</div>}<pre>{item.content}</pre></>:
      <div className="it-blank"><ImageIcon size={22}/>没有提取到正文，请核对原件和转发说明。</div>}</div>:
      isPDF(item.name)?<Suspense fallback={<div className="nx-loading"><Spinner/>正在打开 PDF</div>}><Pdf id={item.id} source={image}/></Suspense>:
      failed?<div role="alert" className="nx-error">无法显示原件，请刷新或检查文件完整性。</div>:
        <a className="it-photo" href={image} target="_blank" rel="noopener noreferrer"><img src={image} onError={()=>setFailed(true)} alt={item.name}/><span><ArrowUpRight size={14}/>打开原图</span></a>}
    <div className="it-caption">
      <div><MessageCircle size={15}/><b>{label}</b><span>{sent}</span></div>
      {(item.message_text||!item.comments.length)&&<p>{item.message_text||'未附说明'}</p>}
      {item.comments.map((x,i)=><div className="it-note" key={i}><small>{item.source.startsWith('feishu_')?'补充说明 · 经办账号 ':''}{userName(p,x.owner_id)} · {fullTime(x.created_at)}</small><p>{x.content}</p></div>)}
    </div>
    {item.status==='pending'&&<form className="it-append" onSubmit={e=>{e.preventDefault();if(message.trim())void review('comment',{caption:message})}}>
        <input className="control" value={message} placeholder="补充客户、合同号或批次" aria-label="补充说明" maxLength={1500} onChange={e=>setMessage(e.target.value)} disabled={!!busy||stale}/>
        <Button size="sm" icon={Send} variant="soft" type="submit" loading={busy==='comment'} disabled={!message.trim()||!!busy||stale}>补充</Button></form>}
    <details className="it-trace"><summary><Fingerprint size={15}/>原件指纹与收件记录</summary>
      <dl><dt>工作区账号</dt><dd>{userName(p,item.owner_id)}</dd><dt>收到时间</dt><dd>{fullTime(item.created_at)}</dd>
      <dt>来源</dt><dd>{item.source_label}{sourceTitle(item)!==item.source_label?' · '+sourceTitle(item):''}</dd>
      <dt>消息摘要</dt><dd><code>{item.message_ref}</code></dd><dt>SHA-256</dt><dd><code>{item.sha256}</code></dd></dl>
      <p>指纹用于比对文件内容。票据真伪需另行查验。</p>
    </details>
  </section>
}

function Reader({item,page,locked}:{item:Item;page:Page;locked:boolean}){
  const [result,setResult]=useState<Reply>(),[error,setError]=useState(''),[running,setRunning]=useState(false)
  const gate=useRef<AbortController|undefined>(undefined)
  useEffect(()=>()=>gate.current?.abort(),[])
  const holder=useRef<HTMLDivElement>(null)
  useEffect(()=>{if(result)holder.current?.scrollIntoView({block:'nearest',behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'})},[result])
  if(!page.reader||item.status!=='pending'||!(item.content||item.message_text||item.notes))return null
  const masked=page.cloud_model&&['feishu_dm','feishu_group'].includes(item.source)
  const read=async()=>{
    if(running||locked)return
    const c=new AbortController();gate.current=c
    setRunning(true);setError('')
    try{
      const data=await request<Reply>(pathFor(item.id)+'/read',{revision:item.revision},c.signal)
      if(!c.signal.aborted)setResult(data)
    }catch(e){if(!c.signal.aborted)setError(errMsg(e))}
    finally{if(!c.signal.aborted)setRunning(false)}
  }
  return <div className="it-reader" ref={holder}>
    <Button variant="ghost" icon={Sparkles} size="sm" loading={running} disabled={locked} onClick={read}>
      {running?(masked?'正在核对线索…':'正在本机读件…'):result?'重新找依据':masked?'云端 AI 找依据':'本机 AI 找依据'}</Button>
    {masked&&<div className="nx-small">仅发送脱敏分类和匹配状态，原文留在本机。云端不可用时由本机处理。</div>}
    {error&&<p role="alert">{error}</p>}
    {result&&!locked&&<div className="it-quote"><div><b>{result.source}</b><small>{result.model} · {result.channel==='masked'?'云端分析，本机摘录':'本机摘录'}</small></div>
      <q>{result.quote}</q><p>{result.hint}</p></div>}
  </div>
}

function Review({p,item,page,busy,stale,review,compose}:{p:Desk;item:Item;page:Page;busy:string;stale:boolean;
  review:(a:Action,v?:Record<string,string>)=>Promise<void>;compose:()=>void}){
  const m=item.proposal,entry=m.entry,d=m.difference
  const [kind,setKind]=useState<Kind>(item.kind||m.kind)
  const [pid,setPid]=useState(item.project_id||item.locked_project_id||m.project_id||'')
  const [reason,setReason]=useState(''),[bind,setBind]=useState(false)
  const proj=page.projects.find(x=>x.id===pid),pending=item.status==='pending'
  const override=m.conflict||!!(m.project_id&&pid!==m.project_id)||!!(m.customer_id&&m.customer_id!==proj?.customer_id)||
    (m.kind!=='other'&&kind!==m.kind)||m.warnings.some(w=>w.includes('合同号无法'))
  const mayBind=Boolean(!override&&entry?.match&&m.project_id===pid&&kind==='invoice'&&!m.multiple&&p.state.user.role!=='sales')
  const eligible=!!proj&&(!override||reason.trim().length>=4)
  const Side=item.source.endsWith('_group')?UsersRound:item.source==='upload'?Paperclip:MessageCircle
  const save=()=>review('archive',{kind,project_id:pid,reason,...(mayBind&&bind&&entry?{entry_id:entry.id,entry_updated_at:entry.updated_at}:{})})
  const isDemo=item.source.startsWith('demo_')
  const fileTitle=kind==='invoice'&&m.invoice?'发票 '+m.invoice:kind==='delivery'&&m.batch?m.batch+'交付照片':item.name
  const hasEntry=!!entry&&pid===m.project_id&&kind==='invoice'
  const owner=page.projects.find(x=>x.id===item.project_id)
  const blocked=!!busy||stale
  return <article className="it-review">
    <header className="it-file">
      <span className={'it-kind it-'+kind}>{kind==='delivery'?<Camera size={22}/>:kind==='invoice'?<ReceiptText size={22}/>:<FileText size={22}/>}</span>
      <div><h2 title={item.name}>{fileTitle}</h2>
        <div className="it-from"><Side size={13}/><span>{item.source_label}{item.source.endsWith('_group')?' · '+item.source_name.replace('群 · 演示',''):''}</span>
          {fileTitle!==item.name&&<><i/><span>{item.name}</span></>}</div>
      </div>
      <Badge tone={pending?'amber':item.status==='archived'?'green':'gray'} dot>{tabs[item.status]}</Badge>
    </header>
    {pending&&<div className="it-summary">
      {hasEntry&&d?<button className="it-summary-delta" onClick={()=>p.openFile(d.latest.id,'diff',d.linked.id)}>
        <GitCompareArrows size={16}/><span>V{d.linked.version} → V{d.latest.version}　{d.delta_cents===0?'净重变化 '+unit(d.delta_tons):'新版'+(d.delta_cents<0?'少 ':'多 ')+price(Math.abs(d.delta_cents))}</span><ChevronRight size={15}/>
      </button>:proj?<span><FolderCheck size={16}/>{proj.customer} · {proj.number}</span>:<span><Info size={16}/>请先核对归属</span>}
    </div>}
    <div className="it-cols">
      <Original item={item} p={p} busy={busy} review={review} stale={stale}/>
      <section className="it-decide" aria-label="归属核对">
        {!pending?<div className="it-confirmed">
          <div className="it-mark">{item.status==='archived'?<FolderCheck size={26}/>:<Inbox size={25}/>}</div>
          <h2>{item.status==='archived'?'原件已归档':'已留在暂存区'}</h2>
          <p>{userName(p,item.reviewed_by)} · {fullTime(item.updated_at)}</p>
          {item.status==='archived'?<>
            <div className="it-record"><small>{kinds[kind]}</small>
              <strong>{owner?.title||p.state.projects.find(t=>t.id===item.project_id)?.title||'已归档项目'}</strong>
              {owner&&<p>{owner.customer} · {owner.number}</p>}
              {item.reason&&<p>复核说明　{item.reason}</p>}
              {item.entry_id?<p>原件已关联开票记录，金额未变。</p>:<p>仅保存文件，未变更票款或交付状态。</p>}
            </div>
            <div className="it-rel"><Button variant="primary" icon={FileCheck2} onClick={()=>p.openFile(item.version_id,'verify')}>核验归档文件</Button>
              <Button icon={FolderOpen} onClick={()=>p.go('projects',item.project_id)}>查看项目</Button>
              {item.entry_id&&<Button variant="ghost" icon={ReceiptText} onClick={()=>p.go('entries',item.entry_id)}>查看开票记录</Button>}</div>
          </>:<><p>原件和说明仍在收件助手，暂未加入项目。</p>
            <Button icon={RotateCcw} variant="primary" disabled={blocked} loading={busy==='reopen'} onClick={()=>review('reopen')}>恢复待核对</Button></>}
          <button className="nx-link" onClick={compose} disabled={!!busy}>接收下一份 <ArrowRight size={14}/></button>
        </div>:<>
          <div className="it-rowtitle"><h3>核对归属</h3>{item.locked_project_id?<span><LockKeyhole size={13}/>群已绑定项目</span>:m.project_id?<span><BadgeCheck size={15}/>找到关联项目</span>:null}</div>
          <div className="it-choices" role="group" aria-label="材料类型">
            {(Object.keys(kinds) as Kind[]).map(k=><button key={k} disabled={blocked} aria-pressed={k===kind}
              onClick={()=>{setKind(k);setBind(false)}}>{k===kind&&<Check size={14}/>}{kinds[k]}</button>)}
          </div>
          <Field label="归入项目">
            <select className="control" disabled={!!item.locked_project_id||blocked} value={pid} aria-label="归入项目" onChange={e=>{setPid(e.target.value);setBind(false)}}>
              <option value="">选择项目</option>
              {page.projects.filter(a=>!item.locked_project_id||a.id===item.locked_project_id).map(a=>
                <option key={a.id} value={a.id}>{a.customer} · {a.title} · {a.number}</option>)}
            </select>
          </Field>
          {proj&&<div className="it-contract"><span>{proj.customer}</span><i/>{proj.number}{proj.status!=='active'?' · 非在办':''}</div>}
          {!!m.warnings.length&&<div className="it-issues"><Info size={16}/><div>{m.warnings.map(x=><p key={x}>{x}</p>)}</div></div>}
          {override&&<Field label="人工复核原因" required><input className="control" maxLength={240} value={reason} disabled={blocked} onChange={e=>setReason(e.target.value)} placeholder="说明归属依据，至少 4 字"/></Field>}
          {(kind==='invoice'||m.invoice||m.cents!=null)&&<div className="it-invoice">
            <div><small>原件票号</small><strong>{m.invoice||'需核对'}</strong></div>
            <div><small>价税合计</small><strong>{m.cents==null?'需核对':price(m.cents)}</strong></div>
            {hasEntry&&entry&&<p className={entry.match?'it-match':'it-mismatch'}>{entry.match?<CircleCheck size={14}/>:<CircleAlert size={14}/>}
              {entry.match?'票号和金额与台账相符':'同票号台账金额 '+price(entry.cents)}<span>{entry.date}</span></p>}
          </div>}
          {d&&hasEntry&&<Contrast p={p} d={d}/>}
          {kind==='delivery'&&<div className="it-event"><Camera size={19}/><div><b>{m.batch||'批次待核对'}</b><p>照片可以补充交付记录。签收和回款需要各自的凭证。</p></div></div>}
          {mayBind&&entry&&<label className="it-bind"><input type="checkbox" checked={bind} disabled={blocked} onChange={e=>setBind(e.target.checked)}/>
            <span>也补到开票记录 <b>{entry.number}</b> 的附件中</span></label>}
          {m.same&&m.project_id===pid&&<div className="it-event"><Fingerprint size={17}/><div><b>同一项目已有相同文件</b>
            <p>归档将复用 <button className="nx-link" onClick={()=>p.openFile(m.same!.id,'preview')}>{m.same.name} · V{m.same.version}</button>，保留本次来源。</p></div></div>}
          {m.reasons.length>0&&<details open={!d} className="it-reasons">
            <summary>匹配依据 <span>{m.reasons.length}</span></summary>{m.reasons.map(x=><p key={x}>{x}</p>)}
          </details>}
          <Reader item={item} page={page} locked={blocked}/>
        </>}
      </section>
    </div>
    {pending&&<div className="it-bottom">
      <span><ShieldCheck size={16}/>{isDemo?'演示材料 · ':''}只存原件，不改金额或交付状态</span>
      <div><Button icon={Inbox} disabled={blocked} loading={busy==='dismiss'} onClick={()=>review('dismiss')}>暂存</Button>
        <Button variant="primary" icon={FolderCheck} disabled={blocked||!eligible} loading={busy==='archive'} onClick={save}>
          {mayBind&&bind?'归档并补存附件':'确认归档'}</Button></div>
    </div>}
  </article>
}
