import {useCallback,useEffect,useRef,useState,Suspense,lazy,type FormEvent} from 'react'
import {Radar, CalendarRange, LayoutGrid, Files, Waypoints, Send, UsersRound, BriefcaseBusiness, FileSignature, FolderKanban,
  WalletCards, MailCheck, Archive, ShieldCheck, Settings2, Search, ChevronDown, ChevronRight, Bell, Menu, X, LogOut,
  RefreshCw, CircleCheck, Info, CircleAlert, PanelLeftClose, PanelLeftOpen, MonitorPlay, Plus, KeyRound, Inbox, type LucideIcon} from 'lucide-react'
import {Brand,Avatar,Badge,Button,Spinner,hasDialog,errMsg} from './ui'
import {roleLabels} from './business/labels'
import {pageLabels} from './core'
import {request,upload,ApiError} from './api'
import type {AppProps,State,Page,Target} from './types'
import {Login} from './Login'
import Home from './Home'
import {FileDetail,CheckDialog,UploadDialog} from './FileDetail'
import './shell.css'
import './research/research.css'

const BossHome=lazy(()=>import('./management/BossHome'))
const Business=lazy(()=>import('./business'))
const Library=lazy(()=>import('./Library'))
const Records=lazy(()=>import('./Records'))
const Admin=lazy(()=>import('./Admin'))
const Relations=lazy(()=>import('./Relations'))
const Intake=lazy(()=>import('./Intake'))
const Survey=lazy(()=>import('./research/Survey'))
const RadarPage=lazy(()=>import('./research/Radar'))
const Timeline=lazy(()=>import('./research/Timeline'))
const Reveal=lazy(()=>import('./Reveal'))

type Item=[Page,LucideIcon]
const main:Item[]=[['home',LayoutGrid],['files',Files],['timeline',CalendarRange],['graph',Waypoints],['shares',Send]]
const business:Item[]=[['customers',UsersRound],['opportunities',BriefcaseBusiness],['contracts',FileSignature],
  ['projects',FolderKanban],['entries',WalletCards],['deliveries',MailCheck]]
const businessNav:Item[]=[business[0],['radar',Radar],...business.slice(1)]
const management:Item[]=[['archive',Archive],['audit',ShieldCheck]]
type Route={page:Page;id:string;action:string}
type View={id:string;mode?:Parameters<AppProps['openFile']>[1];compare?:string}
type Toast={text:string;kind:'ok'|'error'|'info'}
export type Desk=AppProps & {find:(q:string)=>void;query:string;add:(to?:Target)=>void;check:(file?:File)=>void;reveal:()=>void;logout:()=>Promise<void>}
function current():Route{
  const [raw,id='',action='']=location.hash.replace(/^#\/?/,'').split('/')
  const page=Object.hasOwn(pageLabels,raw)?raw as Page:'home'
  return {page,id,action}
}
const roleKey=(s:State)=>s.user.id+':'+s.user.role
export default function App(){
  const [state,setState]=useState<State|null>(),[message,setMessage]=useState(''), seq=useRef(0),alive=useRef(true)
  const [offline,setOffline]=useState(false)
  // On sales access revocation, dispose of the entire old view, including
  // an open preview, cached search snippets and any retained dialog state.
  const scope=useRef<Set<string>|null>(null)
  const [scopeRevision,resetScope]=useState(0)
  const clear=useCallback((reason='')=>{
    seq.current++;scope.current=null;setState(null);setMessage(reason);setOffline(false)
    history.replaceState(null,'',location.pathname)
  },[])
  const refresh=useCallback(async()=>{
    const requestId=++seq.current
    try{
      const data=await request<State>('/state')
      if(requestId===seq.current&&alive.current){
        const next=data.user.role==='sales'?new Set(data.customers.map(c=>c.id)):null
        if(next&&scope.current&&[...scope.current].some(id=>!next.has(id)))resetScope(n=>n+1)
        scope.current=next
        setState(data);setMessage('');setOffline(false)
      }
    }catch(e){
      if(e instanceof ApiError&&e.status===401){if(requestId===seq.current){if(document.querySelector('.nx-shell'))clear();else setState(null)}return}
      if(requestId===seq.current&&alive.current){setOffline(true);setState(s=>s||null)}
      throw e
    }
  },[clear])
  useEffect(()=>{
    alive.current=true
    const expire=()=>{if(alive.current)clear('登录已失效，请重新登录')}
    void refresh().catch(e=>setMessage(errMsg(e)))
    const handler=()=>{if(document.visibilityState==='visible')void refresh().catch(()=>{})}
    const listen=()=>{if(document.querySelector('.nx-shell'))expire()}
    window.addEventListener('nexus:expire',listen)
    document.addEventListener('visibilitychange',handler)
    let ticks=0
    const timer=setInterval(()=>{
      ticks++
      if(document.querySelector('.nx-shell')&&(scope.current||ticks%2===0&&!hasDialog()))handler()
    },12500)
    return ()=>{alive.current=false;clearInterval(timer);window.removeEventListener('nexus:expire',listen);document.removeEventListener('visibilitychange',handler)}
  },[clear,refresh])
  if(state===undefined)return <div className="nx-boot"><Brand/><Spinner/></div>
  if(!state)return <Login ready={refresh} message={message}/>
  return <Workspace key={roleKey(state)+':'+scopeRevision} state={state} refresh={refresh} offline={offline} clear={clear}/>
}
function Workspace({state,refresh,offline,clear}:{state:State;refresh:Desk['refresh'];offline:boolean;clear:(r?:string)=>void}){
  const [route,setRoute]=useState(current),{page,id,action}=route
  const [note,setNote]=useState<Toast|null>(null),[compact,setCompact]=useState(false),[menu,setMenu]=useState(false)
  const [inbox,setInbox]=useState<{id?:string}>(),[waiting,setWaiting]=useState(0)
  const [mobile,setMobile]=useState(false),[rotating,setRotating]=useState(false)
  const [view,setView]=useState<View>(),[checker,setChecker]=useState<{file?:File}>(),[target,setTarget]=useState<Target>(),[show,setShow]=useState(false)
  const [search,setSearch]=useState(''),[query,setQuery]=useState(''),input=useRef<HTMLInputElement>(null)
  const noticeTimer=useRef<number>(0)
  const toast=useCallback<Desk['toast']>((text,kind='ok')=>{
    setNote({text,kind});clearTimeout(noticeTimer.current);noticeTimer.current=window.setTimeout(()=>setNote(null),kind==='error'?5500:3100)
  },[])
  const onRoute=useCallback(()=>{
    setInbox(undefined);setRoute(current());setView(undefined);setChecker(undefined);setTarget(undefined);setShow(false);setMobile(false);setMenu(false);window.scrollTo(0,0)
  },[])
  const go=useCallback<Desk['go']>((page,id='',action='')=>{
    const dest='#/'+page+(id||action?'/'+id:'')+(action?'/'+action:'')
    if(location.hash!==dest)history.pushState({},'',dest)
    onRoute()
  },[onRoute])
  const find=useCallback((q:string)=>{setSearch(q);setQuery(q.trim());go('search')},[go])
  const openFile=useCallback<Desk['openFile']>((id,mode,compare)=>{setView({id,mode,compare});setChecker(undefined)},[])
  useEffect(()=>{
    const open=(e:Event)=>{
      const id=(e as CustomEvent).detail?.id
      setMenu(false);setMobile(false);setShow(false);setView(undefined)
      setInbox({id:typeof id==='string'&&/^[a-zA-Z0-9_-]{1,128}$/.test(id)?id:undefined})
    }
    window.addEventListener('nexus:intake',open)
    return ()=>window.removeEventListener('nexus:intake',open)
  },[])
  useEffect(()=>{
    if(inbox)return
    let busy=false
    const controller=new AbortController()
    const poll=async()=>{
      if(busy||document.visibilityState!=='visible')return
      busy=true
      try{
        const v=await request<{pending:number}>('/intake/pulse',undefined,controller.signal)
        if(!controller.signal.aborted)setWaiting(v.pending)
      }catch{}finally{busy=false}
    }
    void poll()
    const timer=setInterval(poll,15000)
    document.addEventListener('visibilitychange',poll)
    return ()=>{controller.abort();clearInterval(timer);document.removeEventListener('visibilitychange',poll)}
  },[inbox])
  const openIntake=useCallback(()=>{window.dispatchEvent(new CustomEvent('nexus:intake'))},[])
  useEffect(()=>{
    const onKey=(e:KeyboardEvent)=>{
      if(hasDialog())return
      if((e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==='k'){e.preventDefault();input.current?.focus();input.current?.select()}
      if(e.key==='Escape'){setMenu(false);setMobile(false);input.current?.blur()}
    }
    window.addEventListener('keydown',onKey)
    window.addEventListener('popstate',onRoute)
    return ()=>{window.removeEventListener('popstate',onRoute);window.removeEventListener('keydown',onKey);clearTimeout(noticeTimer.current)}
  },[onRoute])
  useEffect(()=>{document.title=pageLabels[page]+' · 脉络 Nexus';if(page!=='search')setSearch('')},[page])
  const post=useCallback<Desk['post']>(async(url,data={},silent=false)=>{
    const result=await request(url,data)
    if(!silent) await refresh().catch(()=>toast('保存成功，页面未能同步，请刷新','info'))
    return result
  },[refresh,toast])
  const logout=useCallback(async()=>{
    try{await request('/logout',{})}catch(e){if(!(e instanceof ApiError&&e.status===401)){toast(errMsg(e),'error');return}}
    clear()
  },[clear,toast])
  async function reload(){
    setRotating(true)
    try{await refresh();toast('已同步最新记录')}catch(e){toast(errMsg(e),'error')}finally{setRotating(false)}
  }
  const p:Desk={state,page,id,action,go,openFile,upload,refresh,post,toast,find,query,logout,add:(to={})=>setTarget(to),check:file=>setChecker({file}),reveal:()=>setShow(true)}
  const unread=state.shares.filter(x=>x.user_id===state.user.id&&!x.read_at).length
  const pending=state.user.role==='boss'?state.contracts.filter(x=>x.status==='pending'&&!x.archived&&!state.customers.find(c=>c.id===x.customer_id)?.archived).length:0
  const isBusiness=business.some(([k])=>k===page)
  const nav=(list:Item[],name?:string)=><div className="nx-nav-group" key={name||'main'}>
    {name&&<div className="nx-nav-title">{name}</div>}
    {list.map(([key,Icon])=>{
      const n=key==='radar'?state.radar.pending:key==='shares'?unread:key==='contracts'?pending:0
      if(key==='audit'&&state.user.role!=='boss')return null
      return <button key={key} aria-current={(key===page||page==='survey'&&key==='customers'||page==='search'&&key==='files')?'page':undefined} aria-label={pageLabels[key]} title={pageLabels[key]} className="nx-nav-item" onClick={()=>go(key)}>
        <Icon size={18.5}/><span>{pageLabels[key]}</span>{n>0&&<em>{n>99?'99+':n}</em>}</button>
    })}</div>
  const submit=(e:FormEvent)=>{e.preventDefault();find(search);input.current?.blur()}
  const me=state.user
  const NoteIcon=note?.kind==='error'?CircleAlert:note?.kind==='info'?Info:CircleCheck
  return <div className={'nx-shell '+(compact?'nx-compact ':'')+(mobile?'nx-mobile-open ':'')+(show?'nx-dissolve':'')}>
    {mobile&&<button className="nx-mobile-veil" aria-label="关闭导航" onClick={()=>setMobile(false)}/>}
    <aside className="nx-side">
      <div className="nx-side-brand"><button onClick={()=>go('home')} aria-label="返回工作台"><Brand/></button><Button className="nx-mobile-only" variant="ghost" icon={X} onClick={()=>setMobile(false)} aria-label="收起导航"/></div>
      <nav aria-label="主导航">{nav(main)}{nav(businessNav,'业务管理')}{nav(management,'记录与安全')}</nav>
      <div className="nx-side-foot">
        <button onClick={()=>go('settings')} className="nx-nav-item" title="设置与备份" aria-label="设置与备份" aria-current={page==='settings'?'page':undefined}><Settings2 size={18.5}/><span>{pageLabels.settings}</span></button>
        {state.config.demo&&<button className="nx-lab-btn" title="工作卡片演示" onClick={p.reveal}><MonitorPlay size={17}/><span>工作卡片演示</span><ChevronRight size={14}/></button>}
      </div>
    </aside>
    <div className="nx-desk">
      <header className="nx-bar">
        <Button className="nx-mobile-only" icon={Menu} variant="ghost" aria-label="打开导航" onClick={()=>setMobile(true)}/>
        <Button className="nx-compact-toggle" variant="ghost" icon={compact?PanelLeftOpen:PanelLeftClose} aria-label="切换侧栏" title="切换侧栏" onClick={()=>setCompact(v=>!v)}/>
        <div className="nx-crumb"><span>{isBusiness||page==='survey'||page==='radar'?'业务管理':page==='home'?'企业空间':['audit','archive','settings'].includes(page)?'记录与安全':'文件管理'}</span><ChevronRight size={14}/><b>{pageLabels[page]}</b></div>
        <form onSubmit={submit} className="nx-global-search">
          <Search size={17}/><input placeholder="搜文件、客户、项目或正文" ref={input} aria-label="全局搜索" value={search} onChange={e=>setSearch(e.target.value)} type="search" maxLength={120}/>
          {search?<button type="submit" aria-label="搜索"><ChevronRight size={16}/></button>:<kbd>⌘ K</kbd>}
        </form>
        <button type="button" className="nx-intake-btn" onClick={openIntake} aria-label="收件助手" title="核对转发文件与凭证">
          <Inbox size={17.5}/><span>收件助手</span>{waiting>0&&<b className="nx-in-count">{waiting>99?"99+":waiting}</b>}
        </button>
        <div className="nx-bar-end">
          {state.config.demo&&<span className="nx-demo-label" title="虚构业务样例，演示账号可快捷登录">{state.config.nas_trial?'NAS 演练':'演示环境'}</span>}
          <Button disabled={rotating} icon={RefreshCw} loading={rotating} variant="ghost" aria-label="同步记录" title="同步记录" onClick={reload} className="nx-reload-btn"/>
          <button className="nx-notify" title="我的收件箱" aria-label="我的收件箱" onClick={()=>go('shares')}><Bell size={19}/>{unread>0&&<i/>}</button>
          <button className="nx-me" onClick={()=>setMenu(v=>!v)} aria-expanded={menu} aria-label="用户菜单">
            <Avatar name={me.name} size={34}/><span><b>{me.name}</b><span>{roleLabels[me.role]}</span></span><ChevronDown size={15}/>
          </button>
          {menu&&<><button className="nx-overlay-dismiss" onClick={()=>setMenu(false)} aria-label="关闭用户菜单"/>
            <div className="nx-user-menu panel"><div className="nx-row"><Avatar size={37} name={me.name}/><span className="nx-grow"><b>{me.name}</b><div className="nx-small">{me.username} · {roleLabels[me.role]}</div></span></div>
              <button onClick={()=>go('settings')}><KeyRound size={16}/>账号与安全</button>
              {state.config.demo&&<button onClick={()=>{setMenu(false);p.reveal()}}><MonitorPlay size={16}/>工作卡片演示</button>}
              <button onClick={logout}><LogOut size={16}/>{state.config.demo?'退出 / 切换身份':'退出登录'}</button>
            </div></>}
        </div>
      </header>
      <main className="nx-main">
        {offline&&<div className="nx-error nx-between">服务暂时离线，当前记录可能已过期。<Button size="sm" onClick={reload}>重试</Button></div>}
        <Suspense fallback={<div className="nx-loading"><Spinner/> 加载中</div>}>
        {page==='survey'?<Survey key={id+action} {...p}/>:page==='radar'?<RadarPage key={id} {...p}/>:page==='timeline'?<Timeline key={id+action} {...p}/>:isBusiness?<Business {...p}/>:page==='home'?(state.user.role==='boss'?<BossHome {...p}/>:<Home {...p}/>):page==='graph'?<Relations {...p}/>:
          page==='files'||page==='search'?<Library {...p} key={page+id+query}/>:['archive','shares'].includes(page)?<Records {...p} key={page}/>:<Admin {...p} key={page}/>}
        </Suspense>
      </main>
      {page==='home'&&state.user.role!=='boss'&&<Button className="nx-mobile-plus" icon={Plus} variant="primary" size="lg" aria-label="上传文件" onClick={()=>p.add()}/>}
    </div>
    {inbox&&<Suspense fallback={<div className="nx-backdrop"><Spinner/></div>}><Intake p={p} initialId={inbox.id} close={()=>setInbox(undefined)} onCount={setWaiting}/></Suspense>}
    {view&&<FileDetail key={view.id+(view.mode||'')+(view.compare||'')} p={p} start={view} close={()=>setView(undefined)}/>}
    {checker&&<CheckDialog p={p} initial={checker.file} close={()=>setChecker(undefined)}/>}
    {target&&<UploadDialog p={p} target={target} close={()=>setTarget(undefined)}/>}
    {show&&<Suspense fallback={null}><Reveal p={p} close={()=>setShow(false)}/></Suspense>}
    {note&&<div role="status" className={'nx-toast '+note.kind}><NoteIcon size={19}/><span>{note.text}</span><button onClick={()=>setNote(null)} aria-label="关闭提示"><X size={15}/></button></div>}
  </div>
}
