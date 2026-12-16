import {useEffect,useRef,useState,useMemo} from 'react'
import {ArrowRight, ArrowUpRight, BadgeCheck, Bell, Building2, Check, CheckCheck, ChevronRight, ExternalLink, Folders, GitCompareArrows, History, Layers3, MessageCircleMore, RotateCcw, Send, Sparkles, X} from 'lucide-react'
import {Brand,Avatar,Badge,Button,fullTime,shortDate,Empty} from './ui'
import {FileStamp} from './FileBits'
import {fileIndex,isVisible} from './core'
import type {Desk} from './App'
import './reveal.css'
export default function Reveal({p,close}:{p:Desk;close:()=>void}){
  const s=p.state,map=useMemo(()=>fileIndex(s),[s]),{ix}=map
  const root=useRef<HTMLDivElement>(null)
  const [type,setType]=useState<'lark'|'wx'>('lark')
  const [play,setPlay]=useState(0)
  const lark=type==='lark'
  const available=map.records.filter(isVisible)
  const second=available.find(x=>x.sent.length&&x.sent[0].version.id!==x.latest.id)
  const share=s.shares.find(x=>x.user_id===s.user.id&&x.version_id===second?.latest.id)||s.shares.find(x=>x.user_id===s.user.id&&available.some(r=>r.versions.some(v=>v.id===x.version_id)))
  const exact=share?ix.version(share.version_id):undefined
  const row=exact?map.byDoc.get(exact.document_id):second||available[0]
  const current=exact||row?.latest,prev=row?.sent.find(x=>x.version.id!==current?.id)
  const older=prev?.version||row?.versions.find(x=>x.id!==current?.id)
  const project=row?.projectIds[0]&&ix.project(row.projectIds[0])
  const sender=share?ix.userName(share.sender_id):current?ix.userName(current.user_id):''
  const time=share?.created_at||current?.created_at||''
  const body=share?.message||current?.note||'请查阅本项目的文件，点击打开对应版本。'
  useEffect(()=>{
    const old=document.body.style.overflow;document.body.style.overflow='hidden'
    const handler=(e:KeyboardEvent)=>{
      if(e.key==='Escape'){e.preventDefault();close()}
      if(e.key==='Tab'&&root.current){
        const all=root.current.querySelectorAll('button')
        const first=all[0],last=all[all.length-1]
        if(e.shiftKey&&(document.activeElement===first||document.activeElement===root.current)){e.preventDefault();last?.focus()}
        else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first?.focus()}
      }
    }
    root.current?.focus({preventScroll:true})
    document.addEventListener('keydown',handler)
    return ()=>{document.body.style.overflow=old;document.removeEventListener('keydown',handler)}
  },[play])
  function open(mode:'preview'|'diff'|'links'){
    if(!current||!row)return
    close()
    if(mode==='links'&&prev){p.go('deliveries',prev.item.id);return}
    p.openFile(current.id,mode==='diff'?'diff':'preview',older?.id)
  }
  function replay(){
    const shell=root.current?.closest('.nx-shell')
    if(shell){
      shell.classList.remove('nx-dissolve')
      void (shell as HTMLElement).offsetHeight
      shell.classList.add('nx-dissolve')
    }
    setType('lark');setPlay(n=>n+1)
  }
  return <div className={'nx-reveal '+(lark?'lark':'wx')} key={play} role="dialog" aria-modal="true" aria-label="工作卡片演示" tabIndex={-1} ref={root}>
    <div className="nx-reveal-bg"/>
    <div className="nx-r-logo" aria-hidden="true"><img src="/feishu.png" alt=""/></div>
    <div className="nx-reveal-bar"><Brand/><div className="nx-row">
      <Button icon={RotateCcw} variant="ghost" onClick={replay}>重播</Button><Button variant="secondary" icon={X} aria-label="关闭演示" onClick={close}/></div></div>
    <div className="nx-reveal-content">
      <div className="nx-reveal-caption">
        <span><i/> 工作卡片 · 入口原型</span>
        <h1>把一年的业务记录<br/>收进<span>一张卡片。</span></h1>
        <p>员工沿用熟悉的办公工具。收到文件，<br className="nx-r-br"/>就能核对版本、修改内容和发件凭证。</p>
        <div className="nx-switch-app">
          <button aria-pressed={lark} onClick={()=>setType('lark')}><Send size={16}/>飞书卡片</button>
          <button aria-pressed={!lark} onClick={()=>setType('wx')}><MessageCircleMore size={17}/>企业微信卡片</button>
        </div>
        <div className="nx-reveal-hint">{lark?'卡片为本地演示，飞书来件可在收件助手核对。':'企业微信卡片仅供预览。'}</div>
        {lark&&<Button variant="soft" icon={ArrowRight} onClick={()=>{close();window.dispatchEvent(new CustomEvent('nexus:intake'))}}>打开收件助手</Button>}
      </div>
      {row&&current?<div className="nx-message">
        <div className="nx-reveal-tone"><div className="nx-row"><img src="/mark.svg" alt="" width="27" height="27"/><b>脉络 · 文件助手</b><span>应用</span></div><time>{fullTime(time)}</time></div>
        <div className="nx-message-card">
          <div className="nx-message-header"><div><span className="nx-row">{lark?<Send size={17}/>:<MessageCircleMore size={18}/>}{share?'同事发来一份文件':'项目文件更新'}</span>
            <h2>{(project&&project.title)||row.customer?.name}</h2></div><Layers3 size={29}/></div>
          <div className="nx-message-body">
            <div className="nx-row nx-r-sender"><Avatar name={sender} size={29}/><b>{sender}</b><span>{share?'· 内部传阅':'· 保存文件'}</span></div>
            <p>{body}</p>
            <button className="nx-r-file" onClick={()=>open('preview')}><FileStamp name={current.name} size={41}/>
              <div className="nx-grow"><b className="nx-ell">{current.name}</b>
                <div>V{current.version} · {shortDate(current.created_at)} {current.id===row.latest.id?' · 最新版本':''}</div></div><ChevronRight size={17}/></button>
            {prev&&<div className="nx-r-proof"><BadgeCheck size={16}/> {prev.item.mode==='local'?'本地演示发件':'已发留档'} V{prev.version.version} · {shortDate(prev.item.sent_at)}</div>}
            <div className="nx-r-actions">
              {older?<button className="nx-r-primary" onClick={()=>open('diff')}>对比 V{older.version} 和 V{current.version}<ArrowRight size={16}/></button>:
                <button className="nx-r-primary" onClick={()=>open('preview')}>查看 V{current.version} 原件<ArrowRight size={16}/></button>}
              {prev&&<button onClick={()=>open('links')}>发件凭证 <ArrowUpRight size={16}/></button>}
            </div>
          </div>
        </div>
        <div className="nx-r-foot"><CheckCheck size={15}/>卡片引用内网原件，按当前账号授权打开</div>
      </div>:<div className="nx-message panel"><Empty title="还没有可生成卡片的文件" action={<Button onClick={close}>返回工作台</Button>}/></div>}
    </div>
  </div>
}
