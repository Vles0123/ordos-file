import {useEffect,useMemo,useRef,useState} from 'react'
import {ArrowLeft,ArrowUpRight,ArrowRight,BookOpenCheck,Check,CheckCircle2,CloudUpload,Download,FileCheck2,FileText,FolderClock,Info,LockKeyhole,ScanText,Sparkles,TriangleAlert} from 'lucide-react'
import type {Desk} from '../App'
import {request} from '../api'
import {Badge,Button,Empty,Field,PageTitle,Spinner,errMsg} from '../ui'
import {FileDrop,FileStamp} from '../FileBits'
import {byName,indexState} from '../business/model'
import {today} from '../core'
import type {Visit} from '../types'
import {names,customerValues,tagsOf} from './fields'

type Reading={ticket:string;name:string;body:string;method:string;sha256:string;version_id:string;customer_id:string;candidates:string[];fields:Record<string,string>;evidence:Visit['evidence'];warnings:string[]}
type Preview={file?:File;result:Reading}
const accepted='.docx,.xlsx,.pdf,.png,.jpg,.jpeg,.webp,.csv,.tsv,.txt,.md'
const fold=(s:string)=>s.normalize('NFKC').toLowerCase().replace(/\s/g,'')
const descriptions:Record<string,string>={energy:'请保留计量单位',tags:'可用顿号分隔',contact:'新联系人将加入通讯录',phone:'与客户档案的联系电话同步'}
const fields=Object.keys(names).filter(k=>!['name','visited_on'].includes(k))
const longFields=['scope','equipment','issue','needs','funding']
const samples=[{key:'revisit.txt',label:'澄川化工 · 十一月复访',sub:'核对年用电量变化，补充换热器结垢问题',name:'澄川化工-十一月复访.txt'},
  {key:'first-visit.csv',label:'星桥新材 · 首次走访',sub:'从表格新建客户，匹配固废相关政策',name:'星桥新材-首次走访.csv'}]

function Review({p,preview,change}:{p:Desk;preview:Preview;change:()=>void}){
  const {result:r,file}=preview, s=p.state
  const ix=useMemo(()=>indexState(s),[s])
  const people=s.customers.filter(c=>c.kind==='customer'&&!c.archived).sort(byName)
  const init=r.version_id?r.customer_id:p.id||r.customer_id
  const [cid,setCid]=useState(init),[company,setCompany]=useState(r.fields.name||'')
  const suggestedDate=r.evidence.visited_on?.via==='model'
  const [date,setDate]=useState(suggestedDate?'':r.fields.visited_on||'')
  const [pid,setPid]=useState(r.version_id?ix.doc(ix.version(r.version_id)?.document_id||'')?.project_id||'':'')
  const [values,setValues]=useState({...r.fields}),[allow,setAllow]=useState<Record<string,boolean>>({})
  const [checkedName,setCheckedName]=useState(false),[focus,setFocus]=useState(r.fields.issue?'issue':'name')
  const [saving,setSaving]=useState(false),[error,setError]=useState(''),[showBlank,setShowBlank]=useState(!fields.some(key=>!!r.fields[key]))
  const [stamp,setStamp]=useState(ix.customer(init)?.updated_at||'')
  const pane=useRef<HTMLDivElement>(null)
  const target=people.find(c=>c.id===cid), name=target?.name||company.trim()
  const curr=customerValues(s,cid),conflict=(k:string)=>Boolean(curr[k]&&values[k]?.trim()&&curr[k]!==values[k].trim())
  const active=(k:string)=>Boolean(values[k]?.trim()&&(allow[k]??(!conflict(k)&&r.evidence[k]?.via!=='model')))
  const included=fields.filter(active)
  const mismatch=Boolean(r.fields.name&&fold(r.fields.name)!==fold(name))
  const modelName=Boolean(r.evidence.name?.via==='model')
  const changed=Boolean(cid&&stamp!==target?.updated_at)
  const dup=s.surveys.find(x=>x.customer_id===cid&&x.sha256===r.sha256)
  const same=people.filter(c=>fold(c.name)===fold(company))
  const projects=ix.projects(cid).filter(v=>ix.projectOpen(v.id))
  const selected=ix.project(pid)
  const highlighting=r.evidence[focus]?.line
  const lineCount=r.body.split('\n')
  const emptyCount=fields.filter(k=>!r.fields[k]).length
  const eligible=Boolean(name&&date&&date>='1900-01-01'&&date<='2199-12-31'&&(!cid||target)&&(!(modelName||mismatch)||checkedName)&&!changed&&(cid||!same.length))
  function swap(value:string){
    setCid(value);setPid('');setCheckedName(false);setAllow({});setStamp(ix.customer(value)?.updated_at||'');setError('')
  }
  function trace(k:string){
    setFocus(k)
    const el=pane.current?.querySelector<HTMLElement>('[data-ln="'+r.evidence[k]?.line+'"]')
    if(el&&pane.current)pane.current.scrollTo({top:Math.max(0,el.offsetTop-72),behavior:'smooth'})
  }
  async function save(){
    if(!eligible||saving)return
    const data=new FormData()
    data.set('ticket',r.ticket)
    if(file)data.set('file',file)
    data.set('review',JSON.stringify({name,customer_id:cid,project_id:pid,visited_on:date,updated_at:stamp,
      fields:Object.fromEntries(included.map(k=>[k,values[k].trim()])),replace:included.filter(conflict),name_checked:checkedName}))
    setSaving(true);setError('')
    try{
      const out=await p.post<{id:string;version_id:string;duplicate:boolean}>('/surveys/confirm',data)
      p.toast(out.duplicate?'此表已确认，已打开原档案':(cid?'走访已归档':'客户已建档')+'，已保存原件与核对记录')
      p.go('customers',out.id,'visits')
    }catch(e){setSaving(false);setError(errMsg(e))}
  }
  return <>
    <PageTitle title="核对调研表" subtitle="先核对归属，再确认要写入档案的内容。">
      <Button onClick={change} icon={ArrowLeft} disabled={saving}>换一份</Button>
    </PageTitle>
    <div className="rs-review">
      <section className="panel rs-source">
        <div className="rs-source-head nx-row">
          <FileStamp name={r.name} size={38}/><div className="nx-grow"><h3 className="nx-ell">{r.name}</h3><span className="nx-small">{r.method} · 待复核</span></div>
          <Badge tone="green">本机</Badge>
        </div>
        <div className="rs-paper" ref={pane}>
          {r.body?lineCount.map((line,i)=><button type="button" className={highlighting===i+1?'active':''} key={i} data-ln={i+1}
            onClick={()=>{const k=Object.keys(r.evidence).find(k=>r.evidence[k]?.line===i+1);if(k){setFocus(k);document.getElementById('rs-input-'+k)?.focus()}}}>
              <span>{String(i+1).padStart(2,'0')}</span><span>{line||' '}</span>
          </button>):<Empty title="没有可读文字" description="对照本机原件填写，保存时标为人工核对。"/>}
        </div>
        <footer><LockKeyhole size={14}/>原文仅在内网服务处理 <span title={r.sha256}>SHA-256 · {r.sha256.slice(0,9)}</span></footer>
      </section>
      <div className="rs-review-right">
        <section className="panel rs-box">
          <div className="nx-between"><h2>客户与项目</h2><Badge tone={cid?'blue':'purple'}>{cid?'追加走访':'新建档案'}</Badge></div>
          <div className="nx-two">
            <Field label="归入客户" required><select className="control" aria-label="归入客户" disabled={!!r.version_id||saving} value={cid} onChange={e=>swap(e.target.value)}>
              <option value="">＋ 新建客户</option>{people.map(c=><option key={c.id} value={c.id}>{c.name}</option>)}
            </select></Field>
            <Field label="调研日期" required><input type="date" min="1900-01-01" max="2199-12-31" className="control" aria-label="调研日期" value={date} onFocus={()=>trace('visited_on')} onChange={e=>setDate(e.target.value)}/></Field>
          </div>
          {!date&&<div className="rs-attention">{suggestedDate?'请核实模型摘录的日期。':'请填写实际走访日期。'}
            <button type="button" className="nx-link" onClick={()=>setDate(suggestedDate?r.fields.visited_on:today())}>
              {suggestedDate?'采用 '+r.fields.visited_on:'使用今天的日期'}</button></div>}
          {!cid&&<Field label="企业名称" required><input className="control" aria-label="企业名称" id="rs-input-name" value={company} onFocus={()=>trace('name')} onChange={e=>{setCompany(e.target.value);setCheckedName(false)}}/></Field>}
          {!cid&&same.length>0&&<div className="rs-attention">发现同名客户，请核对后归入原档案。{same.map(c=><button className="nx-link" key={c.id} onClick={()=>swap(c.id)}>{c.name} · {ix.userName(c.owner_id)} <ArrowRight size={14}/></button>)}</div>}
          {(mismatch||modelName)&&<label className="rs-attention"><input type="checkbox" checked={checkedName} onChange={e=>setCheckedName(e.target.checked)}/> {modelName?'模型摘录':'原文为'}“{r.fields.name}”。已确认这份资料属于“{name}”。</label>}
          {cid&&<Field label="关联项目" hint={selected?'按实际走访日期归入项目历程。':'不确定时可以先放在客户名下。'}>
            <select className="control" aria-label="关联项目" value={pid} disabled={!!r.version_id} onChange={e=>setPid(e.target.value)}>
              <option value="">仅归入客户档案</option>{projects.map(x=><option value={x.id} key={x.id}>{x.title} · {x.created_at.slice(0,7)}</option>)}
            </select></Field>}
          {cid&&!dup&&!r.version_id&&!pid&&projects.length===1&&<button className="nx-link rs-existing" onClick={()=>setPid(projects[0].id)}>
            <FolderClock size={15}/>归回 {projects[0].created_at.slice(0,7)} 已建项目「{projects[0].title}」<ArrowRight size={14}/></button>}
          {dup&&<div className="rs-attention">这份原件在 {dup.visited_on} 的调研中已确认过。<button className="nx-link" onClick={()=>p.go('customers',cid,'visits')}>查看原记录 <ArrowRight size={14}/></button></div>}
          {r.warnings.map(w=><div className="rs-attention" key={w}><TriangleAlert size={15}/>{w}</div>)}
        </section>
        {!dup&&<section className="panel rs-box rs-field-list">
          <div className="nx-between"><h2>写入客户档案</h2><Badge tone="purple">已选 {included.length} 项</Badge></div>
          <p className="nx-small">只写入勾选项。模型补充和不同的旧值都需手工确认。</p>
          {fields.filter(k=>showBlank||r.fields[k]||values[k]).map(key=>{
            const different=conflict(key), evidence=r.evidence[key]
            const control={id:'rs-input-'+key,'aria-label':names[key],className:'control',value:values[key]||'',placeholder:descriptions[key]||'可手动填写',
              onFocus:()=>trace(key),onChange:(e:React.ChangeEvent<HTMLInputElement|HTMLTextAreaElement>)=>{
                setValues({...values,[key]:e.target.value})
                if(curr[key])setAllow({...allow,[key]:false})
              }}
            return <div key={key} className={'rs-field '+(different?'change ':'')+(focus===key?'focus':'')}>
              <div className="nx-between nx-wrap">
                <label className="rs-check"><input type="checkbox" disabled={!values[key]?.trim()} checked={active(key)}
                  aria-label={'写入'+names[key]} onChange={e=>setAllow({...allow,[key]:e.target.checked})}/>{names[key]}
                  {evidence?.via==='model'&&!active(key)&&<Badge tone="amber">模型待核对</Badge>}
                  {different?<Badge tone={active(key)?'purple':'amber'}>{active(key)?'更新旧值':'保留旧值'}</Badge>:values[key]&&curr[key]===values[key]?<span className="nx-small">与原值相同</span>:null}
                </label>
                {evidence&&r.fields[key]===values[key]?<button className="nx-link" onClick={()=>trace(key)}><ScanText size={14}/>{evidence.via==='model'?'模型摘录':'原文'} · 第 {evidence.line} 行</button>:<span className="nx-small">手动填写</span>}
              </div>
              {longFields.includes(key)?<textarea rows={2} {...control}/>:<input {...control}/>}
              {different&&<div className="rs-old">原值　{curr[key]}
                {key==='tags'&&tagsOf(curr[key]).some(t=>!tagsOf(values.tags).includes(t))&&
                  <button className="nx-link" type="button" onClick={()=>{
                    setValues({...values,tags:tagsOf(curr.tags+'、'+values.tags).join('、')})
                    setAllow({...allow,tags:true})
                  }}>合并新旧标签</button>}</div>}
            </div>
          })}
          {emptyCount>0&&<button className="nx-link" onClick={()=>setShowBlank(!showBlank)}>{showBlank?'收起未填写项':'＋ 补充其他字段（'+emptyCount+'）'}</button>}
        </section>}
        {!dup&&<footer className="panel rs-save">
          {error&&<div className="nx-error" role="alert">{error}</div>}
          {changed&&<div className="rs-attention">客户档案刚刚更新。<button className="nx-link" onClick={()=>swap(cid)}>重新核对</button></div>}
          <div className="nx-between nx-wrap"><span className="nx-small">{included.filter(conflict).length} 项覆盖 · 原件留存</span>
            <Button icon={Check} variant="primary" onClick={save} disabled={!eligible} loading={saving}>{cid?'确认更新档案':'确认建档'}</Button></div>
        </footer>}
      </div>
    </div>
  </>
}

export default function Survey(p:Desk){
  const [preview,setPreview]=useState<Preview>(),[error,setError]=useState(''),[busy,setBusy]=useState(false)
  const started=useRef(false)
  const [useAI,setAI]=useState(p.state.config.ai_enabled)
  async function analyze(file?:File,version?:string){
    if(busy)return
    setBusy(true);setError('')
    const data=new FormData()
    if(file)data.set('file',file)
    if(version)data.set('version_id',version)
    data.set('use_model',String(useAI))
    try{
      const result=await request<Reading>('/surveys/read',data)
      setPreview({file,result});window.scrollTo(0,0)
    }catch(e){setError(errMsg(e))}finally{setBusy(false)}
  }
  useEffect(()=>{if(!started.current&&p.action){started.current=true;void analyze(undefined,p.action)}},[])
  async function example(sample:typeof samples[number]){
    try{
      const res=await fetch('/research/'+sample.key,{cache:'no-store'})
      if(!res.ok)throw new Error('示例文件未找到')
      await analyze(new File([await res.blob()],sample.name))
    }catch(e){setError(errMsg(e))}
  }
  const back=()=>p.go('customers',p.id)
  if(preview)return <Review p={p} preview={preview} change={()=>{setPreview(undefined);if(p.action)p.go('survey',p.id);window.scrollTo(0,0)}}/>
  const c=p.state.customers.find(c=>c.id===p.id)
  return <div className="rs-visit">
    <PageTitle title="导入调研表" subtitle={c?'本次调研将优先匹配 '+c.name:'用一次走访补全客户资料，保留原件和历次核对记录。'}>
      <a className="nx-btn nx-btn-md nx-btn-ghost" href="/research/visit-template.xlsx" download="企业走访调研表（试用稿）.xlsx"><Download size={15}/>空白 Excel 模板</a>
      <Button icon={ArrowLeft} onClick={back}>客户档案</Button>
    </PageTitle>
    <div className="rs-intro">
      <section className="panel rs-upload">
        <FileDrop className="rs-drop" pick={files=>analyze(files[0])} aria="选择企业调研表" disabled={busy} accept={accepted}>
          <span className="rs-orbit">{busy?<Spinner size={30}/>:<CloudUpload size={33}/>}</span>
          <h2>{busy?'正在本机读取调研表…':'拖入一份企业调研表'}</h2>
          <p>Word、Excel、PDF、图片或文本 · 单份 16 MB 以内</p>
          <span className="nx-btn nx-btn-primary nx-btn-md">{busy?'读取中':'选择文件'}</span>
        </FileDrop>
        {error&&<div className="nx-error" role="alert">{error}</div>}
        <div className="nx-between nx-wrap">
          <span className="nx-small nx-row"><LockKeyhole size={14}/>仅在内网服务解析，确认后才归档</span>
          {p.state.config.ai_enabled&&<label className="rs-check"><input type="checkbox" checked={useAI} onChange={e=>setAI(e.target.checked)} disabled={busy}/>本机模型辅助</label>}
        </div>
      </section>
      <aside className="panel rs-intro-side">
        <h2>{p.state.config.demo?'用一份样表试试':'走访资料如何入库'}</h2>
        {p.state.config.demo?<><p>演示企业和走访内容均为虚构。</p>
          {samples.map(row=><div className="rs-sample" key={row.key}>
            <button disabled={busy} onClick={()=>example(row)}>
              <span><FileCheck2 size={20}/></span>
              <div><b>{row.label}</b><small>{row.sub}</small></div><ArrowUpRight size={17}/>
            </button>
            <a href={'/research/'+row.key} download={row.name}><Download size={13}/>下载样表</a>
          </div>)}</>:<p>请按一家企业一份表上传。建议包含企业名称、调研日期、产品、设备、技术难题和实际需求。无正文的扫描件需本机启用 OCR 或人工核对。</p>}
      </aside>
    </div>
    <div className="rs-steps">
      {[[FileText,'原文可查','逐项定位字段来源，识别有误可以当场更正。'],[FolderClock,'历次走访','同一客户多次调研，旧值默认保留，旧表仍可查看。'],[Sparkles,'发现机会','依据确认过的需求，匹配已有标讯、政策和技术成果。']].map(([Icon,title,copy])=>{
        const Symbol=Icon as typeof FileText
        return <div key={String(title)}><Symbol size={20}/><div><h3>{String(title)}</h3><p>{String(copy)}</p></div></div>
      })}
    </div>
  </div>
}
