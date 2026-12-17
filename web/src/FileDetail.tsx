import {Suspense,lazy,useEffect,useMemo,useState} from 'react'
import {
 ArrowUpRight, BadgeCheck, BookOpen, Braces, CheckCircle2, ChevronRight, ClipboardList, ContactRound, Download, ExternalLink,
 FileClock, FilePlus2, FileSearch, FileText, Fingerprint, FolderKanban, GitCompareArrows, History, Info, Link2, MailCheck, MessageCircle, RefreshCcw,
 ScanLine, Send, ShieldCheck, Sparkles, TextQuote, UserRound, UsersRound, Waypoints
} from 'lucide-react'
import {Badge,Button,Drawer,Modal,Empty,Spinner,errMsg,fullTime,shortDate,sizeText,money} from './ui'
import {download,downloadURL,previewURL,request} from './api'
import {FileStamp,Reference,Evidence} from './FileBits'
import {canEditDoc,fileIndex,formatFileType,isAI,isOCR,type FileIndex,type FileRecord} from './core'
import {contractLabels,entryLabels,deliveryLabels} from './business/labels'
import type {Desk} from './App'
import type {Version} from './types'
import {Compare,useText,type Text} from './Compare'
import {FileCheck} from './FileCheck'
import {ShareForm} from './FileEdit'
import {MailProof} from './MailProof'
import './detail.css'
import {ProjectLinks} from './ProjectLinks'
export {CheckDialog} from './FileCheck'
export {UploadDialog} from './FileEdit'

const Pdf=lazy(()=>import('./Pdf'))
type Tab='preview'|'diff'|'verify'|'share'|'links'
type View={id:string;mode?:Tab|'projects';compare?:string;proof?:string}
type Props={p:Desk;start:View;close:()=>void}
type DetailProps={p:Desk;record:FileRecord;v:Version;map:FileIndex}
const tabs=[['preview','文件预览',FileText],['diff','版本对比',GitCompareArrows],['verify','文件核验',Fingerprint],['links','业务凭证',Link2],['share','内部传阅',Send]] as const
function Preview({p,v,map,record:r}:DetailProps){
  const {body,error,setBody}=useText(v.id),[busy,setBusy]=useState(false),[showText,setShowText]=useState(false),[badImage,setBadImage]=useState(false)
  const canEdit=canEditDoc(p.state,r.doc),type=formatFileType(v.name)
  const picture=['PNG','WEBP','JPG','JPEG','GIF'].includes(type),pdf=type==='PDF'
  const original=(picture||pdf)&&v.size<=60*1024*1024
  const ai=p.state.config.ai_enabled
  async function analyze(){
    if(busy)return
    setBusy(true)
    try{
      const result=await p.post<Text>('/versions/'+v.id+'/analyze',{})
      setBody(result)
      if(result.engine.startsWith('ollama')||result.engine.startsWith('ocr'))p.toast('已更新本地参考，请核对原件')
      else if(!result.text)p.toast('未提取到正文，原件可下载核对','info')
      else p.toast(ai?'模型未返回可靠摘要，已保留原文摘录':'已刷新原文摘录','info')
    }catch(e){p.toast(errMsg(e),'error')}finally{setBusy(false)}
  }
  return <div className="nx-stack">
    {v.note&&<div className="nx-version-comment"><b>版本说明</b>{v.note}</div>}
    {v.summary&&<Reference v={v} full/>}
    <div className="nx-between nx-wrap nx-mini-actions">
      <div className="nx-wrap">{original?<div className="nx-tabs">
        <button className={!showText?'active':''} onClick={()=>setShowText(false)}>查看原件</button>
        <button className={showText?'active':''} onClick={()=>setShowText(true)}>提取文本</button></div>:<b><TextQuote size={17}/> 提取文本</b>}</div>
      {canEdit&&<Button icon={ai?Sparkles:RefreshCcw} loading={busy} variant="ghost" size="sm" onClick={analyze}>{busy?'本地解析中':ai?'本地 AI 解读':'重新提取'}</Button>}
    </div>
    {original&&!showText?(pdf?<Suspense fallback={<div className="nx-loading"><Spinner/> 正在加载阅读器</div>}><Pdf id={v.id}/></Suspense>:
      badImage?<div className="nx-error">图片无法预览，可下载核对。</div>:<div className="nx-image-preview"><img alt={v.name} src={previewURL(v.id)} onError={()=>setBadImage(true)}/></div>):
      error?<div className="nx-error">{error}</div>:!body?<div className="nx-loading"><Spinner/></div>:body.text?<div className="nx-extract">
      {isOCR(v)&&<div className="nx-note warn"><Info size={15}/>名称、日期、金额、重量和译文均需人工核对。</div>}
      <pre>{body.text}</pre></div>:<Empty title="暂无可预览的文本" description="扫描件、加密文档、较大或未支持的格式可下载后查看。原文件仍能进行版本核验。" action={<Button icon={Download} onClick={()=>download(downloadURL(v.id))}>下载原件</Button>}/>}
    {(v.keywords||[]).length>0&&<div className="nx-wrap">{v.keywords.map(k=><button key={k} className="nx-keyword" onClick={()=>p.find(k)}>{k}</button>)}</div>}
    <div className="nx-small">{isAI(v)?'本机模型 '+v.engine.slice(7)+' 生成，摘要仅供参考。':isOCR(v)?'本机识别结果，需核对原图。':'文本从文档中提取，格式与内容可能不完整。'} 业务结论以原件和对应凭证为准。</div>
  </div>
}
function IntakeOrigins({p,v}:{p:Desk;v:Version}){
  type Trace={id:string;source_label:string;source_name:string;created_at:string;updated_at:string;
    message_ref:string;reviewed_by:string;owner_id:string;sha256:string;entry_id:string}
  const [items,setItems]=useState<Trace[]>([]),[fault,setFault]=useState(false)
  useEffect(()=>{
    const c=new AbortController()
    request<Trace[]>('/intake/origins/'+encodeURIComponent(v.id),undefined,c.signal)
      .then(t=>{if(!c.signal.aborted)setItems(t.filter(x=>x.sha256===v.sha256))})
      .catch(()=>{if(!c.signal.aborted)setFault(true)})
    return ()=>c.abort()
  },[v.id,v.sha256])
  if(fault)return <div className="nx-small">收件来源暂时无法载入。</div>
  return <>{items.map(item=><div className="nx-receipt" key={item.id}>
    <div className="nx-between nx-wrap"><b><Fingerprint size={16}/> {item.source_label}</b><Badge tone="green">归档原件</Badge></div>
    <dl><dt>接收时间</dt><dd>{fullTime(item.created_at)} · {item.source_name}</dd>
      <dt>归档人</dt><dd>{p.state.users.find(u=>u.id===item.reviewed_by)?.name} · {fullTime(item.updated_at)}</dd>
      <dt>消息摘要</dt><dd><code>{item.message_ref}</code></dd></dl>
    <button className="nx-link" onClick={()=>window.dispatchEvent(new CustomEvent('nexus:intake',{detail:{id:item.id}}))}>查看原件与转发说明 <ChevronRight size={14}/></button>
  </div>)}</>
}
function Links({p,v,map,record:r,proof}:DetailProps&{proof?:string}){
  const [container,setContainer]=useState<HTMLDivElement|null>(null)
  useEffect(()=>{
    if(!container||!proof)return
    const picked=container.querySelector<HTMLElement>('.nx-receipt.nx-picked')
    if(picked){picked.scrollIntoView({block:'nearest'});picked.focus({preventScroll:true})}
  },[container,proof,v.id])
  const marker=(id:string)=>({className:'nx-receipt'+(proof===id?' nx-picked':''),tabIndex:-1})
  const {ix}=map
  const sent=map.deliveries(v.id)
  const contracts=map.contracts(v.id)
  const entries=map.entries(v.id),follow=map.followups(v.id),shares=map.readBy(v.id)
  return <div className="nx-stack" ref={setContainer}>
    <div className="nx-related-chips">
      <button onClick={()=>p.go('customers',r.doc.customer_id)}><UsersRound size={15}/>{r.customer?.name}</button>
      {r.opportunityIds.map(id=><button key={id} onClick={()=>p.go('opportunities',id)}><ContactRound size={15}/>{ix.opportunity(id)?.title}</button>)}
      {r.projectIds.map(id=><button key={id} onClick={()=>p.go('projects',id)}><FolderKanban size={15}/>{ix.project(id)?.title}</button>)}
    </div>
    <h3>V{v.version} 的业务凭证</h3>
    <IntakeOrigins key={v.id} p={p} v={v}/>
    {map.reviews(v.id).map(a=><div {...marker(a.id)} key={a.id}>
      <div className="nx-between nx-wrap"><b>{a.date} · {a.outcome==='returned'?'验收退回':'验收通过'}</b>
        <Badge tone={a.outcome==='returned'?'amber':'green'}>凭证 V{v.version}</Badge></div>
      <p>客户确认人 {a.contact} · {ix.userName(a.user_id)} 登记</p><p>{a.note}</p>
      <button className="nx-link" onClick={()=>p.go('projects',a.project_id)}>查看项目验收 <ChevronRight size={14}/></button></div>)}
    {map.taskProofs(v.id).map(t=><div {...marker(t.id)} key={t.id}>
      <b>{t.title}</b><p>{ix.userName(t.closed_by)} · {fullTime(t.closed_at)} 办结</p><p>{t.note}</p>
      <button className="nx-link" onClick={()=>p.go('projects',t.project_id)}>查看项目任务 <ChevronRight size={14}/></button></div>)}
    {sent.map(d=><div {...marker(d.id)} key={d.id}><div className="nx-between nx-wrap"><b><MailCheck size={16}/> {d.title}</b>
      <Badge tone={d.status==='sent'?'green':'amber'}>{d.mode==='local'?'本地模拟 · ':''}{deliveryLabels[d.status]}</Badge></div>
      <dl><dt>发送人</dt><dd>{ix.userName(d.user_id)} · {fullTime(d.sent_at)}</dd><dt>收件人</dt><dd>{d.to_email}</dd><dt>抄送留档</dt><dd>{d.cc_email||'—'}</dd>
      {d.message_id&&<><dt>邮件编号</dt><dd>{d.message_id}</dd></>}</dl>
      <div className="nx-wrap"><Button size="sm" variant="secondary" icon={ArrowUpRight} onClick={()=>p.go('deliveries',d.id)}>交付详情</Button>
        {d.status==='sent'&&<Button size="sm" icon={Download} onClick={()=>download('/api/deliveries/'+d.id+'/eml')}>下载 EML 凭证</Button>}</div>
      {d.status==='sent'&&<MailProof id={d.id}/>}
    </div>)}
    {!sent.length&&<div className="nx-note"><Info size={16}/>当前版本未关联交付邮件。{r.sent.length?'库内其他版本有发件记录。':''}</div>}
    {contracts.map(c=><div {...marker(c.id)} key={c.id}>
      <div className="nx-between"><b>{c.number} · {c.title}</b><Badge tone="purple">{contractLabels[c.status]}</Badge></div>
      <p>合同金额 {money(c.amount)}{c.signed_date&&' · 签约于 '+c.signed_date}</p>
      {c.reviewed_at&&<p>{ix.userName(c.reviewer_id)} 于 {fullTime(c.reviewed_at)} 审批 · {c.review_comment||'未填写意见'}</p>}
      <button className="nx-link" onClick={()=>p.go('contracts',c.id)}>查看合同 <ChevronRight size={14}/></button></div>)}
    {entries.map(e=><div {...marker(e.id)} key={e.id}><b>{e.date} · {entryLabels[e.kind]} {money(e.amount)}{e.number&&' · '+e.number}</b><p>{e.note}</p><button className="nx-link" onClick={()=>p.go('entries',e.id)}>查看票款记录 <ChevronRight size={14}/></button></div>)}
    {follow.map(f=><div className="nx-receipt" key={f.id}><b>{ix.userName(f.user_id)} · {fullTime(f.created_at)} 跟进</b><p>{f.body}</p><button className="nx-link" onClick={()=>p.go(f.opportunity_id?'opportunities':'customers',f.opportunity_id||f.customer_id)}>查看跟进 <ChevronRight size={14}/></button></div>)}
    {shares.map(f=><div className="nx-receipt" key={f.id}><div className="nx-between"><b>{ix.userName(f.sender_id)} 传给 {ix.userName(f.user_id)}</b><Badge tone={f.read_at?'green':'gray'}>{f.read_at?'已读':'未读'}</Badge></div><p>{f.message}</p><div className="nx-small">{fullTime(f.created_at)} · 内部传阅</div></div>)}
    {ix.isBoss&&<div className="nx-wrap"><Button size="sm" icon={FileClock} onClick={()=>p.go('audit',v.id)}>查版本操作记录</Button></div>}
  </div>
}
function RestoreConfirm({p,v,r,review,leave,done}:{p:Desk;v:Version;r:FileRecord;review:string;leave:()=>void;done:(id:string)=>void}){
  const [running,setRunning]=useState(false),[error,setError]=useState('')
  const changed=review!==r.latest.id
  const close=()=>{if(!running)leave()}
  async function restore(){
    if(!review||changed||running)return
    setRunning(true);setError('')
    try{
      const out=await p.post<{version_id:string;version:number}>('/versions/'+v.id+'/restore',{latest_version_id:review})
      p.toast('已用 V'+v.version+' 的原件新建 V'+out.version)
      done(out.version_id)
    }catch(e){setError(errMsg(e))}
    finally{setRunning(false)}
  }
  return <Modal title={'用 V'+v.version+' 的原件新建版本？'} subtitle={v.name} width={452} onClose={close}
    footer={<><Button disabled={running} onClick={close}>取消</Button>
      <Button icon={History} loading={running} disabled={changed} onClick={restore} variant="primary">确认新建 V{r.latest.version+1}</Button></>}>
    <div className="nx-stack">
      <div className="nx-history-review"><FileStamp name={v.name}/><div><b>V{v.version} · {shortDate(v.created_at)}</b>
        <div className="nx-small">{v.note||'未填写说明'}</div></div></div>
      {changed?<div className="nx-error">已有新修订。请关闭窗口核对，再选择要恢复的版本。</div>:
        <p>确认后，V{r.latest.version+1} 将成为最新版。V{r.latest.version} 和更早的版本全部保留。</p>}
      <div className="nx-note"><Info size={17}/>审批、发件、传阅和票款凭证仍指向原先的版本。系统会记录本次恢复操作。</div>
      {error&&<p role="alert" className="nx-error">{error}</p>}
    </div>
  </Modal>
}
import {Classify} from './research/Classify'
import {Tags,ScanText} from 'lucide-react'
export function FileDetail({p,start,close}:Props){
  const [labeling,setLabeling]=useState(false)
  const [current,setCurrent]=useState<View>(start)
  const map=useMemo(()=>fileIndex(p.state),[p.state]),v=map.ix.version(current.id),r=v&&map.byDoc.get(v.document_id)
  const [review,setReview]=useState<string>()
  const [tab,setTab]=useState<Tab>(start.mode==='projects'?'preview':start.mode||'preview')
  if(!v||!r)return <Drawer title="文件详情" onClose={close}><Empty title="找不到此版本或访问权限已变更" action={<Button onClick={close}>返回</Button>}/></Drawer>
  const sent=r.sent.find(x=>x.version.id===v.id)||r.sent[0],latest=v.id===r.latest.id,canEdit=canEditDoc(p.state,r.doc)
  function switchView(next:View){
    setReview(undefined);setCurrent(next);setTab(next.mode==='projects'?'preview':next.mode||'preview')
  }
  function show(id:string){switchView({id,mode:'preview'})}
  const sub={p,record:r,v,map}
  const versionOptions=r.versions.map(x=><option key={x.id} value={x.id}>V{x.version}{x.id===r.latest.id?' · 最新':''}{r.sent.some(i=>i.version.id===x.id)?' · 发件留档':''} · {shortDate(x.created_at)}</option>)
  return <><Drawer title={<div className="nx-row"><FileStamp name={v.name} size={41}/><span className="nx-ell" title={v.name}>{v.name}</span><Badge tone={latest?'purple':'gray'}>V{v.version}</Badge></div>}
    onClose={close} width={tab==='diff'?864:775} className="nx-file-drawer"
    footer={<>{r.projectIds.length>0&&<Button variant="ghost" className="nx-foot-graph" icon={Waypoints} onClick={()=>p.go('graph',r.projectIds[0])}>关系图谱</Button>}
      {canEdit&&<Button icon={FilePlus2} onClick={()=>p.add({document_id:r.doc.id})}>上传新版本</Button>}
      <Button icon={Download} variant="primary" onClick={()=>download(downloadURL(v.id))}>下载 V{v.version}</Button></>}>
    <div className="nx-stack nx-detail-body">
      <div className="nx-between nx-wrap">
        <div className="nx-grow nx-document-sub">
          <button className="nx-link" onClick={()=>p.go('customers',r.doc.customer_id)}>{r.customer?.name}<ArrowUpRight size={13}/></button>
          <div>{map.ix.userName(v.user_id)} · {fullTime(v.created_at)} · {sizeText(v.size)} {r.doc.archived?' · 已归档':''}</div>
        </div>
        <select className="control nx-version-select" aria-label="切换文件版本" value={v.id} onChange={e=>switchView({id:e.target.value,mode:tab==='diff'?'preview':tab})}>{versionOptions}</select>
      </div>
      {tab==='preview'&&<div className="rs-file-meta">
        <span>{r.facets.get(v.id)?.line} · {r.facets.get(v.id)?.material} · {r.facets.get(v.id)?.date}</span>
        {canEdit&&<button className="nx-link" onClick={()=>setLabeling(true)}><Tags size={14}/>标注</button>}
        {canEdit&&r.customer?.kind==='customer'&&<button className="nx-link" onClick={()=>p.state.surveys.some(x=>x.version_id===v.id)?p.go('customers',r.doc.customer_id,'visits'):p.go('survey',r.doc.customer_id,v.id)}><ScanText size={14}/>{p.state.surveys.some(x=>x.version_id===v.id)?'查看调研记录':'提取调研字段'}</button>}
      </div>}
      {labeling&&<Classify p={p} v={v} close={()=>setLabeling(false)}/>}
      <ProjectLinks map={map} r={r} v={v} p={p} expanded={current.mode==='projects'} goProof={(id,proof)=>switchView({id,mode:'links',proof})}/>
      {r.versions.length>1&&<div className="nx-version-rail" aria-label="历史版本">
        {r.versions.map(x=><button key={x.id} title={x.note||x.name} onClick={()=>switchView({id:x.id,mode:tab==='diff'?'preview':tab})} className={x.id===v.id?'active':''}>
          <b>V{x.version}</b>{r.sent.some(a=>a.version.id===x.id)&&<span>已发留档</span>}{r.latest.id===x.id&&<span>最新</span>}<small title={map.ix.userName(x.user_id)}><em>{map.ix.userName(x.user_id)}</em> <time>{shortDate(x.created_at)}</time></small></button>)}
      </div>}
      {canEdit&&!latest&&tab==='preview'&&(v.sha256===r.latest.sha256?<div className="nx-small">V{v.version} 与最新版本的原件指纹一致。</div>:<div className="nx-history-action">
    <span>正在查看历史版本 V{v.version}</span>
    <Button icon={History} variant="ghost" size="sm" onClick={()=>setReview(r.latest.id)}>恢复为新版本</Button>
  </div>)}
      {sent&&<div className="nx-file-evidence">
        <div><MailCheck size={17}/><span>{sent.item.mode==='local'?'演示发件':'发件'} <b>V{sent.version.version}</b> · {shortDate(sent.item.sent_at)} · {sent.item.to_email}</span></div>
        <div><button onClick={()=>switchView({id:sent.version.id,mode:'links'})}>核对凭证<ChevronRight size={14}/></button>
        {sent.version.id!==r.latest.id&&tab!=='diff'&&<button onClick={()=>switchView({id:r.latest.id,mode:'diff',compare:sent.version.id})}>对比最新 V{r.latest.version}</button>}</div>
      </div>}
      <div className="nx-tabs nx-file-tabs">
        {tabs.filter(([id])=>id!=='share'||canEdit).map(([id,title,Icon])=><button className={id===tab?'active':''} key={id} onClick={()=>setTab(id)}><Icon size={16}/>{title}</button>)}
      </div>
      {tab==='preview'?<Preview key={v.id} {...sub}/>:tab==='diff'?<Compare key={v.id+(current.compare||'')} p={p} base={v} record={r} other={current.compare} preview={show}/>:
       tab==='links'?<Links {...sub} proof={current.proof}/>:tab==='verify'?<FileCheck key={v.id} p={p} expected={v} jump={switchView}/>:canEdit?<ShareForm key={v.id} p={p} v={v} done={()=>setTab('preview')}/>:<div className="nx-note">该业务已归档，暂不可传阅。</div>}
    </div>
  </Drawer>
    {review&&canEdit&&<RestoreConfirm key={v.id} p={p} v={v} r={r} review={review} leave={()=>setReview(undefined)} done={show}/>}
  </>
}
