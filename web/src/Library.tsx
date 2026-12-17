import {useEffect,useMemo,useState} from 'react'
import {
 Archive, ArrowRight,ArrowUpRight, BookOpenCheck, CalendarDays, Check, ChevronRight, Download, FileCheck, FilePlus2, FileSearch2, Fingerprint, FolderKanban,
 GitCompareArrows, Info, Layers3, Link2, MailCheck, Search, Send, ShieldCheck, SlidersHorizontal, Sparkles, UploadCloud, X
} from 'lucide-react'
import type {Desk} from './App'
import {Badge,Button,Empty,PageTitle,Spinner,errMsg,fullTime,shortDate,sizeText} from './ui'
import {Evidence,FileStamp,Pager,Reference} from './FileBits'
import {canEditDoc,fileIndex,isAI,type FileIndex,type FileRecord} from './core'
import {request,download,downloadURL} from './api'
import {byName} from './business/model'
import {defaultFilter,parseQuery,queryIndex,related,type Hit,type BodyHits} from './search'
import ArchivePrompt,{type ArchiveTarget} from './ArchivePrompt'
import {MailProof} from './MailProof'
import './library.css'
import {ProjectLine} from './ProjectLinks'
function Answer({p,hit,year,count}:{p:Desk;hit:Hit;year?:string;count:number}){
  const {r,v}=hit
  const matched=r.sent.find(x=>x.version.id===v.id&&(!year||shortDate(x.item.sent_at).startsWith(year)))||r.sent[0]
  const {item,version}=matched,different=version.id!==r.latest.id
  return <section className="nx-answer panel">
    <div className="nx-between nx-wrap">
      <span className="nx-answer-label"><BookOpenCheck size={17}/> {count>1?'匹配到 '+count+' 份留档文件 · 最相关的一份':'根据交付记录回查'}</span>
      <Badge tone={item.mode==='local'?'amber':'green'}>{item.mode==='local'?'本地演示邮件':'已发邮件'}</Badge>
    </div>
    <h2>{r.customer?.name}的《{version.name}》{item.mode==='local'?'留档':'发出'}的是 <strong>V{version.version}</strong>{different?'，库内最新为 V'+r.latest.version:'，与最新版本一致'}</h2>
    <p>{fullTime(item.sent_at)} · {p.state.users.find(x=>x.id===item.user_id)?.name} 发往 {item.to_email} · 抄送 {item.cc_email}</p>
    <div className="nx-answer-actions"><Button icon={FileCheck} variant="primary" size="sm" onClick={()=>p.openFile(version.id)}>查看留档 V{version.version}</Button>
      {different&&<Button icon={GitCompareArrows} size="sm" onClick={()=>p.openFile(r.latest.id,'diff',version.id)}>与 V{r.latest.version} 对比</Button>}
      <Button icon={Fingerprint} size="sm" onClick={()=>p.openFile(version.id,'verify')}>核验手里的文件</Button>
      <button className="nx-link" onClick={()=>p.go('deliveries',item.id)}>发件凭证 <ArrowUpRight size={15}/></button>
    </div>
    <MailProof key={item.id} id={item.id}/>
  </section>
}
function Result({p,hit,map,archive}:{p:Desk;hit:Hit;map:FileIndex;archive:(x:ArchiveTarget)=>void}){
  const {r,v,snippet}=hit,{doc,versions,latest}=r
  const sent=r.sent.find(x=>x.version.id===v.id)||r.sent[0],edit=canEditDoc(p.state,doc)
  const older=v.id===latest.id
  const compare=sent?.version.id!==latest.id&&sent?sent.version:!older?v:versions[1]
  const show=()=>p.openFile(v.id)
  const facet=r.facets.get(v.id)
  return <article className="nx-file-row">
    <div className="nx-result-left"><FileStamp name={v.name} size={43}/></div>
    <div className="nx-file-info">
      <div className="nx-file-name">
        <button title={v.name} onClick={show}>{v.name}</button>
        <Badge tone="purple">V{v.version}</Badge>{versions.length>1&&<button className="nx-version-count" onClick={()=>p.openFile(latest.id)}><Layers3 size={13}/>共 {versions.length} 版</button>}
        {doc.archived&&<Badge>已归档</Badge>}
        {!older&&<Badge tone="amber">历史版本</Badge>}
      </div>
      <div className="nx-file-path">
        <button onClick={()=>p.go('customers',doc.customer_id)}>{r.customer?.name}</button>
        {!r.projectIds.length&&r.opportunityIds.map(id=><button key={id} onClick={()=>p.go('opportunities',id)}><ChevronRight size={13}/>{map.ix.opportunity(id)?.title}</button>)}
        <ProjectLine p={p} map={map} r={r} v={v}/>
      </div>
      {facet&&<div className="rs-file-tags"><span>{facet.line}</span><span>{facet.material}</span>{facet.date!==shortDate(v.created_at)&&<span>业务日期 {facet.date}</span>}
        {facet.projects.length===1&&<button onClick={()=>p.go('timeline',facet.projects[0])}><CalendarDays size={13}/>项目历程</button>}</div>}
      <Reference v={v} snippet={snippet}/>
      {snippet&&isAI(v)&&<Reference v={v}/>}
      {sent&&<Evidence p={p} record={r} v={v}/>}
      <div className="nx-file-meta">
        <span>{map.ix.userName(v.user_id)} · {fullTime(v.created_at)}</span><i/> <span>{sizeText(v.size)}</span>
        <div className="nx-file-actions">
        {compare&&<button onClick={()=>p.openFile(latest.id,'diff',compare.id)}><GitCompareArrows size={15}/>对比</button>}
        <button onClick={()=>p.openFile(v.id,'verify')}><Fingerprint size={15}/>核验</button>
        {edit&&<button onClick={()=>p.openFile(v.id,'share')}><Send size={14}/>传阅</button>}
        {edit&&<button onClick={()=>p.add({document_id:doc.id})}><FilePlus2 size={15}/>新版本</button>}
        <button onClick={()=>download(downloadURL(v.id))}><Download size={15}/>下载</button>
        {edit&&<button onClick={()=>archive({entity:'documents',name:doc.name,id:doc.id,archived:doc.archived})}><Archive size={14}/>归档</button>}
        </div>
      </div>
    </div>
  </article>
}
export default function Library(p:Desk){
  const s=p.state,global=p.page==='search'
  const [term,setTerm]=useState(global?p.query:''),[deferred,setDeferred]=useState(term)
  const [filter,setFilter]=useState({...defaultFilter,project:p.page==='files'&&p.id&&s.projects.some(x=>x.id===p.id)?p.id:''})
  const [showFilters,setShowFilters]=useState(!global),[archive,setArchive]=useState<ArchiveTarget>(),[page,setPage]=useState(1)
  const [body,setBody]=useState<BodyHits>({}),[loading,setLoading]=useState(false),[error,setError]=useState('')
  const map=useMemo(()=>fileIndex(s),[s])
  const query=useMemo(()=>parseQuery(deferred),[deferred])
  const years=[...new Set(map.records.flatMap(r=>r.years))].sort().reverse()
  const customerNames=s.customers.filter(c=>filter.archive||!c.archived).sort(byName)
  const opportunities=s.opportunities.filter(o=>(filter.archive||!o.archived)&&(!filter.customer||filter.customer===o.customer_id))
  const projects=s.projects.filter(v=>(filter.archive||!v.archived)&&(!filter.customer||v.customer_id===filter.customer)&&(!filter.opportunity||v.opportunity_id===filter.opportunity))
  const visibility=s.versions.map(x=>x.id).join('|')
  useEffect(()=>{const handle=setTimeout(()=>{setDeferred(term.trim());setPage(1)},220);return ()=>clearTimeout(handle)},[term])
  useEffect(()=>{
    const ctl=new AbortController()
    setBody({});setError('')
    const tokens=query.words.filter(w=>w.length>=2).slice(0,5)
    if(tokens.length){
      setLoading(true)
      Promise.all(tokens.map(async word=>{
        const r=await request<{items:{version_id:string;excerpt:string}[]}>('/search?q='+encodeURIComponent(word),undefined,ctl.signal)
        return [word,new Map(r.items.map(x=>[x.version_id,x.excerpt]))] as const
      })).then(rows=>{if(!ctl.signal.aborted)setBody(Object.fromEntries(rows))})
       .catch(e=>{if(!ctl.signal.aborted)setError(errMsg(e))})
       .finally(()=>{if(!ctl.signal.aborted)setLoading(false)})
    }else setLoading(false)
    return ()=>ctl.abort()
  },[query,visibility])
  const list=useMemo(()=>queryIndex(map,query,filter,body),[map,query,filter,body])
  const filterCount=Object.values(filter).filter(Boolean).length
  const other=useMemo(()=>global&&!filterCount?related(s,query.words):[],[global,s,query,filterCount])
  const answerList=deferred?list.filter(x=>x.r.sent.some(d=>d.version.id===x.v.id)):[]
  const limit=9,actual=Math.max(1,Math.min(page,Math.ceil(list.length/limit)))
  function patch(changes:Partial<typeof filter>){setFilter(prev=>({...prev,...changes}));setPage(1)}
  const reset=()=>{setTerm('');setDeferred('');setPage(1);patch(defaultFilter)}
  function goPage(index:number){setPage(index);document.querySelector('.nx-results')?.scrollIntoView({block:'start'})}
  const sample=map.records.find(r=>r.sent.length&&r.sent[0].version.id!==r.latest.id&&!r.doc.archived)
  return <div className="nx-library">
    <PageTitle title={global?'搜索结果':'文件库'} subtitle={global?'在当前授权范围内查询原文、历史版本、发件留档和业务对象。':'按客户、项目、月份和业务类型交叉查找，同一份原件只保存一次。'}>
      <Button icon={Fingerprint} onClick={()=>p.check()}>核验文件</Button>
      <Button variant="primary" icon={UploadCloud} onClick={()=>p.add({customer_id:filter.customer,project_id:filter.project,opportunity_id:filter.opportunity})}>上传文件</Button>
    </PageTitle>
    <div className="nx-stack">
      <div className="panel nx-file-filter">
        <div className="nx-row">
          <form onSubmit={e=>{e.preventDefault();setDeferred(term.trim());setPage(1)}} className="control nx-searchbox nx-grow">
            <Search size={18}/><input value={term} maxLength={120} placeholder="搜索文件名、客户、项目、正文或批次" aria-label="在文件中查找" onChange={e=>setTerm(e.target.value)}/>
            {loading?<Spinner size={16}/>:term?<button type="button" aria-label="清空关键字" onClick={()=>setTerm('')}><X size={16}/></button>:null}
          </form>
          <Button variant={showFilters||filterCount?'soft':'secondary'} icon={SlidersHorizontal} onClick={()=>setShowFilters(v=>!v)}>筛选{filterCount?' '+filterCount:''}</Button>
          {(filterCount||term)?<button className="nx-link" onClick={reset}>重置</button>:null}
        </div>
        {showFilters&&<div className="nx-filters">
          <select className="control" aria-label="按客户查找" value={filter.customer} onChange={e=>patch({customer:e.target.value,project:'',opportunity:''})}>
            <option value="">全部客户</option>{customerNames.map(x=><option key={x.id} value={x.id}>{x.name}</option>)}</select>
          <select className="control" aria-label="按年度查找" value={filter.year} onChange={e=>patch({year:e.target.value})}>
            <option value="">全部年度</option>{years.map(y=><option value={y} key={y}>{y} 年</option>)}</select>
          <select className="control" aria-label="按商机查找" value={filter.opportunity} onChange={e=>patch({opportunity:e.target.value,project:''})}>
            <option value="">全部商机</option>{opportunities.map(x=><option key={x.id} value={x.id}>{x.title}</option>)}</select>
          <select className="control" aria-label="按项目查找" value={filter.project} onChange={e=>patch({project:e.target.value})}>
            <option value="">全部项目</option>{projects.map(x=><option key={x.id} value={x.id}>{x.title}</option>)}</select>
          <select className="control" aria-label="按版本查找" value={filter.status} onChange={e=>patch({status:e.target.value})}>
            <option value="">全部版本状态</option><option value="multiple">有修订版</option><option value="sent">有发件留档</option><option value="changed">发件版与最新版本不同</option>
          </select>
          <select className="control" aria-label="按月份查找" value={filter.month} onChange={e=>patch({month:e.target.value})}>
            <option value="">全部月份</option>{Array.from({length:12},(_,i)=><option value={String(i+1).padStart(2,'0')} key={i}>{i+1} 月</option>)}</select>
          <select className="control" aria-label="按业务类型查找" value={filter.line} onChange={e=>patch({line:e.target.value})}>
            <option value="">全部业务类型</option>{s.lines.map(x=><option key={x}>{x}</option>)}</select>
          <select className="control" aria-label="按资料类别查找" value={filter.material} onChange={e=>patch({material:e.target.value})}>
            <option value="">全部资料类别</option>{s.materials.map(x=><option key={x}>{x}</option>)}</select>
          <label className="nx-check"><input type="checkbox" checked={filter.archive} onChange={e=>patch({archive:e.target.checked,customer:'',opportunity:'',project:''})}/>含归档</label>
        </div>}
        {s.config.demo&&sample&&!deferred&&!filterCount&&<div className="nx-try"><Sparkles size={14}/> 试试搜索
          <button onClick={()=>p.find((sample.customer?.name||'')+' '+shortDate(sample.sent[0].item.sent_at).slice(0,4)+' 发的是哪一版')}>查发件版</button>
          <button onClick={()=>p.find((sample.customer?.name||'')+' '+sample.sent[0].version.name.split('.')[0])}>{sample.customer?.name} · {sample.sent[0].version.name.split('.')[0]}</button></div>}
      </div>
      {error&&<div className="nx-error">全文查询未完成，当前只显示文件信息匹配。{error}</div>}
      {other.length>0&&<section className="panel nx-related">
        <h3>关联业务 <Badge>{other.length}</Badge></h3>
        <div className="nx-related-chips">{other.slice(0,15).map((row,i)=><button key={i} onClick={()=>p.go(row.page,row.id)}>
          <span>{row.type}</span><b>{row.label}</b><ArrowUpRight size={14}/></button>)}</div>
      </section>}
      {answerList.length>0&&<Answer p={p} hit={answerList[0]} year={query.year} count={answerList.length}/>}
      <section className="panel nx-results">
        <div className="nx-between nx-results-title">
          <h2>{term?'匹配文件':'全部文件'} <Badge>{list.length}</Badge></h2><div className="nx-small">{list.reduce((n,x)=>n+x.r.versions.length,0)} 个版本 · 按文档合并</div>
        </div>
        {list.slice((actual-1)*limit,actual*limit).map(hit=><Result key={hit.r.doc.id} hit={hit} p={p} archive={setArchive} map={map}/>)}
        {!list.length&&!loading&&<Empty icon={FileSearch2} title={term||filterCount?'当前范围内没有找到匹配的文件':'还没有文件'} description={term||filterCount?'请尝试更短的词、调整筛选条件，或向负责人确认客户授权。':'上传文件或通过桌面助手连接一个已授权的工作目录。'}
          action={term||filterCount?<Button variant="soft" onClick={reset}>清空条件</Button>:<Button variant="soft" onClick={()=>p.add()}>上传文件</Button>}/>}
        <Pager count={list.length} page={actual} size={limit} change={goPage}/>
      </section>
      <div className="nx-small">月份和年度按入库、业务、走访及发送日期匹配。未标注的业务类型依据文件名或项目推断。全文搜索覆盖已提取的内容，每个词最多取 100 个正文匹配版本。AI 参考需要结合原件复核。</div>
    </div>
    {archive&&<ArchivePrompt p={p} close={()=>setArchive(undefined)} target={archive}/>}
  </div>
}
