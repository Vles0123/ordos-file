import {useEffect,useMemo,useState} from 'react'
import {Archive,ArrowLeft,ArrowRight,ArrowUpRight,BookOpen,CalendarClock,Check,ChevronDown,ChevronRight,CirclePlus,Clock3,Download,FileJson,FilePlus2,FileSearch,FileText,FlaskConical,FolderCheck,Landmark,MapPin,Megaphone,Plus,Radar as RadarIcon,RefreshCw,Search,Shield,UserPlus,UsersRound,X} from 'lucide-react'
import type {Desk} from '../App'
import {request,download} from '../api'
import {Avatar,Badge,Button,Empty,Field,Modal,PageTitle,Spinner,errMsg} from '../ui'
import {FileDrop,Pager} from '../FileBits'
import {byName,indexState} from '../business/model'
import {tagsOf} from './fields'
import {today} from '../core'
const kinds={tender:'标讯',policy:'政策',research:'科研成果',finance:'融资信息'}
type Kind=keyof typeof kinds
const icons={tender:Megaphone,policy:BookOpen,research:FlaskConical,finance:Landmark}
const colors={tender:'blue',policy:'green',research:'purple',finance:'amber'} as const
type Reason={field:string;term:string;quote:string;word:string;label:string;version_id:string}
type Match={customer_id:string;industry_only:boolean;status:'pending'|'dismissed'|'lead';reasons:Reason[];opportunity_id:string}
type Source={id:string;kind:Kind;title:string;description:string;source:string;external_id:string;filename:string;url:string;keywords:string[];published_on:string;deadline:string;region:string;revision:number;visibility:'managers'|'team';matches:Match[];availability:'open'|'expired'|'upcoming'|'archived'}
type Form={source:string;kind:Kind;title:string;external_id:string;description:string;url:string;keywords:string;published_on:string;deadline:string;region:string;visibility:'managers'|'team'}
type Data={file:File;hash:string}
type Task={type:'lead'|'share'|'archive'|'restore';customer_id?:string}
type ImportStats={created:number;updated:number;unchanged:number;items:{id:string}[]}

function Add({p,close,done}:{p:Desk;close:()=>void;done:(id:string)=>void}){
  const [form,set]=useState<Form>({source:'内部资料库',kind:'tender',external_id:'',title:'',description:'',keywords:'',published_on:'',deadline:'',region:'',url:'',visibility:'managers'})
  const [bulk,setBulk]=useState(false),[json,setJson]=useState(''),[attachment,attach]=useState<Data>(),[hint,setHint]=useState('')
  const [busy,wait]=useState(false),[error,fail]=useState('')
  function bind(k:keyof Form){return {value:form[k],disabled:busy,onChange:(e:React.ChangeEvent<HTMLInputElement|HTMLTextAreaElement|HTMLSelectElement>)=>set({...form,[k]:e.target.value})}}
  async function read(file:File){
    if(busy)return
    wait(true);setHint('');fail('')
    try{
      if(bulk){
        if(file.size>1024*1024)throw new Error('单批导入不超过 1 MB')
        const body=await file.text()
        setJson(body);setHint(file.name);return
      }
      const data=new FormData();data.set('file',file)
      const out=await request<{sha256:string;title:string;description:string;keywords:string[];truncated:boolean}>('/resources/read',data)
      set({...form,external_id:form.external_id||'file-'+out.sha256.slice(0,20),title:out.title,description:out.description,keywords:out.keywords.join('、')})
      attach({file,hash:out.sha256});setHint(!out.description?'未提取正文，请补充说明与关键词。':out.truncated?'已截取前 18,000 字，请核对。':'已读取原件，请核对标题和关键词。')
    }catch(e){fail(errMsg(e))}finally{wait(false)}
  }
  const batch=useMemo(()=>{try{const data=JSON.parse(json);return Array.isArray(data.items)?data:null}catch{return null}},[json])
  async function save(){
    if(busy)return
    wait(true);fail('')
    try{
      if(bulk&&!batch)throw new Error('请提供包含 items 数组的 JSON 文件。')
      const item={...form,keywords:tagsOf(form.keywords),external_id:form.external_id||'manual-'+crypto.randomUUID()}
      if(attachment&&!bulk){
        const data=new FormData();data.set('file',attachment.file);data.set('review',JSON.stringify({...item,sha256:attachment.hash}))
        const out=await request<{id:string;outcome:string}>('/resources/attach',data)
        p.toast(out.outcome==='unchanged'?'已存在相同资源':'已收录原件并重新匹配')
        done(out.id)
      }else{
        const out=await request<ImportStats>('/resources/import',bulk?batch:{items:[item]})
        p.toast('新增 '+out.created+' 条，更新 '+out.updated+' 条，跳过重复 '+out.unchanged+' 条')
        done(out.items[0].id)
      }
    }catch(e){fail(errMsg(e));wait(false)}
  }
  return <Modal title="收录机会资料" subtitle="录入已获授权的资料。来源网址仅作留档，系统不会自动访问。" width={682} onClose={()=>!busy&&close()}
    footer={<><Button disabled={busy} onClick={close}>取消</Button><Button variant="primary" onClick={save} loading={busy} disabled={bulk?!batch?.items.length:!form.title.trim()||!form.source.trim()} icon={Check}>{bulk?'确认导入':'保存并匹配'}</Button></>}>
    <div className="nx-stack rs-add">
      <div className="rs-switch">{['单条录入','批量 JSON'].map((k,i)=><button key={k} disabled={busy} aria-pressed={!i!==bulk} onClick={()=>{setBulk(!!i);fail('');setHint('')}}>{k}</button>)}</div>
      <FileDrop pick={files=>read(files[0])} disabled={busy} aria={bulk?'选择 JSON 文件':'选择资料原件'} className="rs-drop-small" accept={bulk?'.json':'.txt,.md,.csv,.xlsx,.pdf,.docx,.png,.jpeg,.jpg,.webp'}>
        {bulk?<FileJson size={20}/>:<FilePlus2 size={20}/>}<span>{bulk?'拖入或选择 JSON 数据文件':attachment?attachment.file.name:'可选，拖入公告、政策或成果文件提取正文'}</span>
      </FileDrop>
      {hint&&<div className="nx-small">{hint}</div>}
      {bulk?<><div className="nx-between nx-wrap"><span className="nx-small">每批最多 100 条，按来源和来源编号去重。</span>
        <a className="nx-link" href="/research/resources.json" download="机会资料-示例.json"><Download size={14}/>下载示例</a></div>
        <Field label="JSON 数据"><textarea className="control rs-json" spellCheck={false} placeholder={'{"items": […]}'} value={json} onChange={e=>setJson(e.target.value)}/></Field>
        {json.trim()&&(batch?<div className="rs-attention">共 {batch.items.length} 条，其中 {batch.items.filter((x:any)=>x?.visibility==='team').length} 条对全体员工可见。请确认来源与可见范围。</div>:<div className="nx-error">请使用包含 items 数组的有效 JSON。</div>)}
      </>:<>
        <div className="nx-two"><Field label="资料类型"><select className="control" {...bind('kind')}>{Object.entries(kinds).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></Field>
          <Field label="适用地区"><input className="control" {...bind('region')} placeholder="选填，需人工核实"/></Field></div>
        <Field label="标题" required><input className="control" maxLength={240} {...bind('title')} placeholder="请输入公告或成果的完整标题"/></Field>
        <Field label="内容说明"><textarea className="control" maxLength={18000} rows={4} {...bind('description')} placeholder="适用企业、工艺、设备或申报条件"/></Field>
        <Field label="匹配关键词" hint="建议写具体术语，用顿号或逗号分隔，最多 24 个。"><input className="control" {...bind('keywords')} placeholder="如 换热器、超声波、结垢"/></Field>
        <div className="nx-two">
          <Field label="资料来源" required><input className="control" {...bind('source')}/></Field>
          <Field label="来源编号"><input className="control" {...bind('external_id')} placeholder="留空会自动生成"/></Field>
          <Field label="发布日期"><input type="date" className="control" {...bind('published_on')}/></Field>
          <Field label="截止日期"><input type="date" className="control" {...bind('deadline')}/></Field>
        </div>
        <Field label="来源网址"><input className="control" {...bind('url')} placeholder="可留空，请勿填写带凭据的链接"/></Field>
        <label className="rs-check"><input type="checkbox" checked={form.visibility==='team'} onChange={e=>set({...form,visibility:e.target.checked?'team':'managers'})}/>将本条资料和附件共享给全部员工</label>
        <p className="nx-small">未勾选时仅老板和综合管理可见。客户匹配结果始终遵守客户授权。</p>
      </>}
      {error&&<div className="nx-error" role="alert">{error}</div>}
    </div>
  </Modal>
}

const statusNames={open:'开放中',expired:'已截止',archived:'已归档',upcoming:'未开始'}
const decisionText={lead:'创建销售线索',share:'向全体员工共享',archive:'归档资料',restore:'恢复资料'}
function Detail({p,item,cid,reload,filter}:{p:Desk;item:Source;cid:string;reload:()=>void;filter:string}){
  const [confirm,ask]=useState<Task>(),[error,fail]=useState(''),[busy,wait]=useState(false)
  const [next,setNext]=useState(today()),[full,setFull]=useState(''),[showBody,expanded]=useState(false)
  const ix=useMemo(()=>indexState(p.state),[p.state])
  const [includeIndustry,toggleIndustry]=useState(false)
  const weak=item.matches.filter(m=>m.industry_only&&m.status==='pending').length
  const canExpand=weak>0&&!cid&&filter!=='industry'
  const matches=canExpand&&!includeIndustry?item.matches.filter(m=>!m.industry_only||m.status!=='pending'):item.matches
  const editable=ix.manage,open=item.availability==='open'
  const [max,show]=useState(10)
  async function act(action:string,id?:string){
    if(busy)return
    wait(true);fail('')
    try{
      const out=await request<{id:string;duplicate?:boolean}>('/resources/'+item.id+(id?'/decision':'/status'),{
        revision:item.revision,customer_id:id,customer_revision:id?ix.customer(id)?.updated_at:'',action,next_date:next})
      ask(undefined)
      if(action==='lead'){
        await p.refresh();p.toast(out.duplicate?'已打开已有线索':'已创建线索，调研依据已关联到跟进记录')
        p.go('opportunities',out.id);return
      }
      p.toast(action==='dismiss'?'已暂缓，可展开恢复':'已更新')
      reload()
    }catch(e){fail(errMsg(e))}finally{wait(false)}
  }
  const toggleBody=async()=>{
    if(!showBody&&!full){
      try{const out=await request<Source>('/resources/'+item.id);setFull(out.description)}catch(e){fail(errMsg(e));return}
    }
    expanded(!showBody)
  }
  const pending=matches.filter(m=>m.status==='pending'&&!m.industry_only).length
  return <article className="panel rs-detail">
    <header>
      <div className="nx-between nx-wrap">
        <div className="nx-wrap"><Badge tone={colors[item.kind]}>{kinds[item.kind]}</Badge>
          <span className="nx-small">{item.source} · {item.external_id} · V{item.revision}</span></div>
        {item.visibility==='managers'?<Badge tone="amber">仅管理岗</Badge>:<span className="nx-small">团队资料</span>}
      </div>
      <h2>{item.title}</h2>
      <div className="rs-meta">
        {item.region&&<span><MapPin size={14}/>{item.region}</span>}
        {item.published_on&&<span>{item.published_on} 发布</span>}
        {item.deadline&&<span><Clock3 size={14}/>{item.deadline} 截止</span>}
        {!open&&<Badge>{statusNames[item.availability]}</Badge>}
      </div>
      {item.description&&<p className="rs-desc">{showBody?full:item.description}{item.description.length>=380&&<button className="nx-link" onClick={toggleBody}>{showBody?'收起':'展开正文'}</button>}</p>}
      <div className="nx-wrap">{item.keywords.map(k=><span className="rs-term" key={k}>{k}</span>)}</div>
      <div className="rs-sources nx-wrap">
        {item.filename&&<button className="nx-link" onClick={()=>download('/api/resources/'+item.id+'/original')}><Download size={14}/>{item.filename}</button>}
        {item.url&&<a className="nx-link" href={item.url} rel="noopener noreferrer" target="_blank">打开来源 <ArrowUpRight size={14}/></a>}
        {editable&&<>{item.visibility==='managers'&&open&&<button className="nx-link" onClick={()=>ask({type:'share'})}><UsersRound size={14}/>共享给团队</button>}
          <button className="nx-link" onClick={()=>ask({type:item.availability==='archived'?'restore':'archive'})}><Archive size={14}/>{item.availability==='archived'?'恢复':'归档资料'}</button></>}
      </div>
    </header>
    <section>
      <div className="nx-between nx-wrap">
        <h3>相关客户 <Badge tone="purple">{matches.length}</Badge></h3>
        <span className="nx-small">{open?pending+' 条待核对':'当前不可转线索'}</span>
      </div>
      <p className="nx-small rs-note">按档案字段和相关术语匹配。地区、资质、期限及客户意愿需人工确认。</p>
      {canExpand&&<button className="nx-link rs-industry" aria-expanded={includeIndustry} onClick={()=>{toggleIndustry(!includeIndustry);show(includeIndustry?10:Math.max(10,item.matches.length-weak+5))}}>
        {includeIndustry?<ChevronDown size={15}/>:<ChevronRight size={15}/>}{includeIndustry?'收起':'展开'}仅行业相关的 {weak} 家客户</button>}
      {error&&!confirm&&<div className="nx-error">{error}</div>}
      {matches.slice(0,max).map(m=>{
        const c=ix.customer(m.customer_id)
        if(!c)return null
        const groups=new Map<string,Reason[]>()
        for(const r of m.reasons)groups.set(r.field,[...(groups.get(r.field)||[]),r])
        return <div className="rs-match" key={c.id}>
          <div className="nx-between nx-wrap">
            <button className="nx-row" onClick={()=>p.go('customers',c.id,'visits')}><Avatar name={c.name} size={36}/><div><b>{c.name} <ArrowUpRight size={14}/></b>
              <p className="nx-small">{c.industry} · {ix.userName(c.owner_id)} 负责</p></div></button>
          <div className="rs-actions">
            <Badge tone={m.status==='lead'?'green':m.status==='dismissed'||m.industry_only?'gray':'blue'}>{m.status==='lead'?'已转线索':m.status==='dismissed'?'暂不跟进':m.industry_only?'仅行业相关':m.reasons.length+' 个匹配词'}</Badge>
            {m.status==='lead'?<Button size="sm" variant="soft" icon={ArrowRight} onClick={()=>p.go('opportunities',m.opportunity_id)}>查看线索</Button>:
             m.status==='dismissed'?<Button size="sm" disabled={busy} onClick={()=>act('restore',c.id)}>恢复跟进</Button>:open&&<>
               <Button size="sm" variant="ghost" disabled={busy} onClick={()=>act('dismiss',c.id)}>暂不跟进</Button>
               {item.visibility==='team'?<Button size="sm" icon={UserPlus} variant="primary" onClick={()=>{setNext(today());ask({type:'lead',customer_id:c.id})}}>转为线索</Button>:<span className="nx-small">共享后可转线索</span>}
             </>}
          </div>
          </div>
          <div className="rs-reasons">{[...groups.entries()].map(([key,rs])=>{
            const r=rs[0],v=ix.version(r.version_id),visit=p.state.surveys.find(x=>x.version_id===r.version_id)
            return <div key={key}>
              <div className="nx-between nx-wrap"><span>{r.label}</span>
                {v&&<button className="nx-link" onClick={()=>p.openFile(v.id)}><FileText size={13}/>{visit?.visited_on} 调研表 <ArrowUpRight size={13}/></button>}</div>
              <p>{r.quote}</p><div className="nx-wrap">{rs.map(x=><em key={x.term}>{x.word===x.term?x.term:x.word+' ↔ '+x.term}</em>)}</div>
            </div>
          })}</div>
          {!m.reasons.length&&<p className="nx-small">档案有变动，当前未命中原匹配词。</p>}

        </div>
      })}
      {matches.length>max&&<Button variant="soft" onClick={()=>show(max+10)}>再看 10 家</Button>}
      {!item.matches.length&&<Empty title="暂未匹配到客户" icon={FileSearch} description="补充走访记录后会自动重新匹配。" action={<Button size="sm" onClick={()=>p.go('survey')}>导入调研表</Button>}/>}
    </section>
    {confirm&&<Modal title={decisionText[confirm.type]} onClose={()=>{if(!busy){ask(undefined);fail('')}}}
      footer={<><Button disabled={busy} onClick={()=>{ask(undefined);fail('')}}>取消</Button><Button loading={busy} variant="primary" onClick={()=>act(confirm.type,confirm.customer_id)}>确认{confirm.type==='lead'?'创建':''}</Button></>}>
      <div className="nx-stack"><b>{item.title}</b>
        {confirm.customer_id?<><p>为「{ix.customerName(confirm.customer_id)}」新增初步线索。相关调研原件随跟进记录留存，不会发送给客户。</p>
          <Field label="下次跟进"><input type="date" className="control" max={item.deadline||undefined} value={next} onChange={e=>setNext(e.target.value)}/></Field></>:
          <p>{confirm.type==='share'?'原文及附件将对全部员工可见。请确认不含客户隐私、内部未公开技术或其他敏感资料。':confirm.type==='archive'?'归档后不再推荐，已有销售线索将保留。':'恢复后会按资料的有效期重新匹配。'}</p>}
        {error&&<div className="nx-error">{error}</div>}
      </div>
    </Modal>}
  </article>
}

export default function RadarPage(p:Desk){
  const [items,setItems]=useState<Source[]>([]),[error,fail]=useState(''),[loading,wait]=useState(true)
  const [kind,type]=useState(''),[state,status]=useState(''),[term,query]=useState(''),[selected,select]=useState(''),[page,move]=useState(1)
  const [adding,add]=useState(false),[tick,change]=useState(0)
  const [cid,customer]=useState(p.id)
  const s=p.state,people=s.customers.filter(c=>c.kind==='customer'&&!c.archived).sort(byName)
  const manage=s.user.role!=='sales'
  const ix=useMemo(()=>indexState(s),[s])
  useEffect(()=>{
    const ctrl=new AbortController()
    request<{items:Source[]}>('/resources',undefined,ctrl.signal).then(data=>{if(!ctrl.signal.aborted){setItems(data.items);fail('')}})
      .catch(e=>{if(!ctrl.signal.aborted)fail(errMsg(e))}).finally(()=>{if(!ctrl.signal.aborted)wait(false)})
    return ()=>ctrl.abort()
  },[s,tick])
  function reset(){type('');customer('');query('');status('');move(1);select('')}
  function reload(){void p.refresh().catch(()=>change(n=>n+1))}
  const pending=cid?s.radar.customers[cid]||0:s.radar.pending
  const matchFilter=(m:Match)=>state==='industry'?m.status==='pending'&&m.industry_only:
    state==='pending'?m.status==='pending'&&!m.industry_only:state==='lead'||state==='dismissed'?m.status===state:true
  const result=items.map(x=>({...x,matches:x.matches.filter(m=>(!cid||m.customer_id===cid)&&matchFilter(m))}))
    .filter(x=>(!cid||x.matches.length)&&(!kind||x.kind===kind)&&
      (state==='all'||(state==='expired'||state==='archived'||state==='upcoming'?x.availability===state:
        x.availability==='open'&&(!state||(state==='unmatched'?!x.matches.length:!!x.matches.length))))&&
      (!term.trim()||[x.title,x.description,...x.keywords,x.region,x.source,x.external_id,...x.matches.map(m=>ix.customerName(m.customer_id))].join(' ').toLowerCase().includes(term.trim().toLowerCase())))
  const weight=(x:Source)=>x.matches.some(m=>m.status==='pending'&&!m.industry_only)?3:x.matches.some(m=>m.status!=='pending')?2:x.matches.length?1:0
  function countText(x:Source){
    if(x.availability!=='open')return statusNames[x.availability]
    const good=x.matches.filter(m=>!m.industry_only||m.status!=='pending').length
    return good?good+' 家相关客户':x.matches.length?'仅行业相关 · '+x.matches.length+' 家':'暂无匹配'
  }
  result.sort((a,b)=>weight(b)-weight(a))
  const active=result.find(x=>x.id===selected)||result[0],size=8
  const current=Math.max(1,Math.min(Math.ceil(result.length/size),page))
  const choose=(key:string)=>{select(key);if(window.innerWidth<970)setTimeout(()=>document.querySelector('.rs-detail')?.scrollIntoView({behavior:'smooth',block:'start'}),80)}
  return <div className="rs-radar">
    <PageTitle title="机会匹配" subtitle={pending?(cid?ix.customerName(cid)+' 有 ':'当前授权范围内有 ')+pending+' 条匹配待核对。':'按已确认的客户档案与已收录资料匹配。'}>
      <Button icon={RefreshCw} onClick={reload}>刷新</Button>
      {manage&&<Button icon={Plus} variant="primary" onClick={()=>add(true)}>收录资料</Button>}
    </PageTitle>
    <div className="rs-radar-tools panel">
      <nav className="rs-switch">{[['','全部资料'],...Object.entries(kinds)].map(([k,v])=>{
        const Icon=k?icons[k as Kind]:RadarIcon
        return <button key={k} aria-pressed={kind===k} onClick={()=>{type(k);move(1);select('')}}><Icon size={16}/>{v}</button>
      })}</nav>
      <div className="rs-filterbar">
        <label className="control rs-search"><Search size={16}/><input value={term} placeholder="搜索名称、来源或客户" aria-label="搜索机会资料" onChange={e=>{query(e.target.value);move(1);select('')}}/></label>
        <select className="control" aria-label="匹配客户" value={cid} onChange={e=>{customer(e.target.value);move(1);select('')}}>
          <option value="">全部客户</option>{people.map(c=><option value={c.id} key={c.id}>{c.name}</option>)}</select>
        <select className="control" aria-label="跟进状态" value={state} onChange={e=>{status(e.target.value);move(1);select('')}}>
          <option value="">有效资料</option><option value="pending">待核对</option><option value="industry">仅行业相关</option><option value="lead">已转线索</option><option value="dismissed">暂不跟进</option>
          <option value="unmatched">暂无匹配</option><option value="expired">已截止</option><option value="upcoming">未开始</option>
          {manage&&<option value="archived">已归档</option>}<option value="all">全部状态</option>
        </select>
        {(state||cid||kind||term)&&<button onClick={reset} className="nx-link">重置</button>}
      </div>
    </div>
    {error&&<div className="nx-error">{error}</div>}
    {loading?<div className="nx-loading"><Spinner/></div>:!active?<section className="panel"><Empty icon={RadarIcon} title="没有符合当前条件的资料" description="可清空筛选、补充调查记录或收录更多资料。" action={<Button onClick={reset}>清空条件</Button>}/></section>:
      <div className="rs-pair">
        <div className="panel rs-list">
          <div className="nx-between"><h3>资料库 <Badge>{result.length}</Badge></h3><span className="nx-small">待核对优先</span></div>
          {result.slice((current-1)*size,current*size).map(x=>{
            const I=icons[x.kind]
            return <button key={x.id} className={active.id===x.id?'active':''} onClick={()=>choose(x.id)}>
              <span className={'nx-badge nx-'+colors[x.kind]}><I size={18}/></span>
              <div><div className="rs-kind">{kinds[x.kind]} · {x.source}</div>
                <b>{x.title}</b>
                <small>{countText(x)}{x.deadline?'　'+x.deadline.slice(5)+' 截止':''}</small>
              </div><ChevronRight size={16}/>
            </button>})}
          <Pager count={result.length} size={size} page={current} change={n=>{move(n);select(result[(n-1)*size]?.id||'')}}/>
        </div>
        <Detail filter={state} key={[active.id,active.revision,cid,state].join(':')} p={p} item={active} cid={cid} reload={reload}/>
      </div>}
    {adding&&<Add p={p} close={()=>add(false)} done={id=>{add(false);reset();status('all');select(id);reload()}}/>}
  </div>
}
