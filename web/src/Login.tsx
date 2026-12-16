import {useEffect,useState,type FormEvent} from 'react'
import {ArrowRight, Check, Eye, EyeOff, FileCheck2, KeyRound, ShieldCheck, UserRound, Waypoints, Sparkles, BriefcaseBusiness, Building2, Crown, ChevronRight, RotateCw} from 'lucide-react'
import {request} from './api'
import {Brand,Button,Spinner,errMsg} from './ui'
import {roleLabels} from './business/labels'
import type {Role} from './types'
import './login.css'

type LoginProps={ready:()=>Promise<void>; message?:string}
const demoUsers=[
  {key:'boss', icon:Crown, copy:'审批与审计', pw:'Boss@2026'},
  {key:'sales',icon:BriefcaseBusiness,copy:'跟进与签约',pw:'Sales@2026'},
  {key:'ops',icon:Building2,copy:'票款与交付',pw:'Ops@2026'},
] as const
function LoginArt(){
  return <div className="nx-illustration" aria-hidden="true">
    <svg viewBox="0 0 560 285" fill="none" className="nx-paths">
      <defs><linearGradient id="track"><stop stopColor="#9b9afa"/><stop offset=".5" stopColor="#5356d9"/><stop offset="1" stopColor="#956be6"/></linearGradient></defs>
      <g stroke="url(#track)" strokeWidth="1.9" strokeLinecap="round" strokeDasharray="5 6"><path d="M52 172H123Q145 172 145 150V97Q145 75 167 75H241"/><path d="M335 176H407Q427 176 427 156V98Q427 78 447 78H502"/><path d="M281 194V228Q281 244 303 244H442"/></g>
      <g stroke="white" strokeWidth="4" fill="#8888ed"><circle cx="145" cy="133" r="6"/><circle cx="427" cy="133" r="6"/><circle cx="338" cy="244" r="6"/></g>
    </svg>
    <div className="nx-art-stack"><div/><div/><div>
      <div className="nx-art-top"><span><FileCheck2 size={24}/></span><i>V2</i></div>
      <b>交付清单</b><small>业务留档</small><i/><i/><i/><strong><Check size={20} strokeWidth={3}/></strong>
    </div></div>
    <div className="nx-art-card nx-art-a"><Waypoints size={20}/> 关联项目</div>
    <div className="nx-art-card nx-art-b"><ShieldCheck size={19}/> 版本已核验</div>
    <div className="nx-art-card nx-art-c"><Sparkles size={18}/> 原文依据</div>
  </div>
}
export function Login({ready,message}:LoginProps){
  const [demo,setDemo]=useState<boolean|undefined>(),[username,setUsername]=useState(''),[pw,setPw]=useState(''),[show,setShow]=useState(false)
  const [error,setError]=useState(''),[busy,setBusy]=useState(''),[checking,setChecking]=useState(true)
  async function check(){
    setChecking(true);setError('')
    try{const health=await request<{demo:boolean}>('/health');setDemo(health.demo)}
    catch(e){setError(errMsg(e))}finally{setChecking(false)}
  }
  useEffect(()=>{void check()},[])
  async function enter(name:string,password:string,role?:Role){
    if(busy)return
    setBusy(role||'login');setError('')
    try{
      await request('/login',{username:name.trim(),password});await ready()
    }catch(e){setError(errMsg(e));setBusy('')}
  }
  function submit(e:FormEvent){e.preventDefault();void enter(username,pw)}
  return <main className="nx-login">
    <div className="nx-login-logo"><Brand/></div>
    <section className="nx-login-art">
      <div className="nx-login-outline">
        <div className="nx-login-label"><span/> 文件关系智能管理系统</div>
        <h1>一份文件，<br/>串起整个<span>业务过程。</span></h1>
        <p>从客户跟进到合同签约，直到最后一批交付。<br/>每个版本都有出处，每次流转都有依据。</p>
        <LoginArt/>
      </div>
    </section>
    <section className="nx-login-form"><div>
      <div className="nx-login-state"><span/> 企业内网 {demo?'· 演示环境':''}</div>
      <h2>登录脉络</h2><p>{demo?'使用演示身份快速体验，也可以输入账号登录。':'使用企业分配的账号继续。'}</p>
      {demo&&<><div className="nx-login-roles">{demoUsers.map(({key,icon:Icon,pw,copy})=>
        <button key={key} disabled={!!busy} onClick={()=>enter(key,pw,key)} title={'以'+roleLabels[key]+'身份进入'}><span><Icon size={19}/></span><b>{roleLabels[key]}{busy===key?<Spinner size={15}/>:<ChevronRight size={13}/>}</b><small>{copy}</small></button>)}</div>
        <div className="nx-divide"><span>账号登录</span></div></>}
      <form onSubmit={submit} className="nx-stack">
        <label>账号<div className="control nx-searchbox"><UserRound size={18}/><input placeholder="请输入账号" autoComplete="username" required value={username} onChange={e=>setUsername(e.target.value)}/></div></label>
        <label>密码<div className="control nx-searchbox"><KeyRound size={18}/><input type={show?'text':'password'} value={pw} placeholder="请输入密码" autoComplete="current-password" required onChange={e=>setPw(e.target.value)}/>
          <button type="button" aria-label={show?'隐藏密码':'显示密码'} onClick={()=>setShow(x=>!x)}>{show?<EyeOff size={18}/>:<Eye size={18}/>}</button></div></label>
        {(error||message)&&<div className="nx-error" role="alert">{error||message}</div>}
        {demo===undefined&&!checking?<Button variant="soft" icon={RotateCw} onClick={check}>重新连接</Button>:<Button loading={checking||busy==='login'} type="submit" disabled={!!busy} size="lg" variant="primary">登录 <ArrowRight size={17}/></Button>}
      </form>
      <div className="nx-login-tip"><ShieldCheck size={15}/>{demo?'仅含虚构业务样例，请勿存放真实客户资料':'仅限获得授权的企业成员访问'}</div>
    </div></section>
    <small className="nx-login-ver">Nexus　/　v1.0</small>
  </main>
}
