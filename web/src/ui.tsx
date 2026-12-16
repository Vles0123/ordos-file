import {useEffect, useId, useRef, type ReactNode, type ButtonHTMLAttributes} from 'react'
import {createPortal} from 'react-dom'
import {X, Inbox, LoaderCircle, type LucideIcon} from 'lucide-react'

export type Tone='green'|'amber'|'blue'|'purple'|'red'|'gray'
type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?:'primary'|'secondary'|'ghost'|'danger'|'soft';size?:'sm'|'md'|'lg';icon?:LucideIcon;loading?:boolean
}
export function Button({variant='secondary',size='md',children,loading,icon:Icon,disabled,type='button',className='',...p}:ButtonProps) {
  return <button type={type} className={['nx-btn','nx-btn-'+variant,'nx-btn-'+size,!children?'nx-icon-btn':'',className].join(' ')} disabled={loading||disabled} aria-busy={loading||undefined} {...p}>
    {loading?<Spinner size={size==='sm'?15:17}/>:Icon?<Icon size={size==='sm'?15:size==='lg'?19:17} aria-hidden="true"/>:null}
    {children}</button>
}
export function Spinner({size=21}:{size?:number}) {return <LoaderCircle aria-label="加载中" className="nx-spin" size={size}/>}
type OverlayProps={title:ReactNode;onClose:()=>void;children:ReactNode;width?:number;footer?:ReactNode;subtitle?:ReactNode;className?:string}
const layers:string[]=[]
let oldOverflow=''
export function hasDialog(){return Boolean(layers.length)}
function Overlay({drawer=false,title,subtitle,onClose,children,footer,width=drawer?640:520,className=''}:OverlayProps&{drawer?:boolean}){
  const id=useId(), container=useRef<HTMLDivElement>(null),handler=useRef(onClose), pressed=useRef(false)
  handler.current=onClose
  useEffect(()=>{
    const prev=document.activeElement as HTMLElement|null
    if(layers.length===0){oldOverflow=document.body.style.overflow;document.body.style.overflow='hidden'}
    layers.push(id)
    const el=container.current
    if(!el?.contains(document.activeElement)) el?.focus({preventScroll:true})
    function key(e:KeyboardEvent){
      if(layers.at(-1)!==id||e.defaultPrevented||e.isComposing)return
      if(e.key==='Escape'){e.preventDefault();handler.current()}
      if(e.key==='Tab'&&el){
        const list=[...el.querySelectorAll<HTMLElement>('button:not(:disabled),a[href],input:not(:disabled),textarea:not(:disabled),select:not(:disabled),[tabindex="0"]')].filter(t=>t.offsetParent!==null)
        const first=list[0],last=list[list.length-1]
        if(!first)return
        if(e.shiftKey&&(document.activeElement===el||document.activeElement===first)){last.focus();e.preventDefault()}
        else if(!e.shiftKey&&document.activeElement===last){first.focus();e.preventDefault()}
      }
    }
    document.addEventListener('keydown',key)
    return ()=>{
      const top=layers.at(-1)===id
      layers.splice(layers.indexOf(id),1)
      if(layers.length===0) document.body.style.overflow=oldOverflow
      document.removeEventListener('keydown',key)
      if(top&&prev&&prev.isConnected)prev.focus({preventScroll:true})
    }
  },[id])
  return createPortal(<div className={'nx-backdrop '+(drawer?'nx-back-drawer':'')} onMouseDown={e=>{pressed.current=e.target===e.currentTarget}}
      onClick={e=>{e.stopPropagation();if(pressed.current&&e.target===e.currentTarget&&layers.at(-1)===id)onClose();pressed.current=false}}>
    <div className={'nx-dialog '+(drawer?'nx-drawer ':'nx-modal ')+className} role="dialog" aria-modal="true" aria-labelledby={id} tabIndex={-1} ref={container} style={{width}}>
      <header className="nx-dialog-head"><div><div className="nx-dialog-title" id={id}>{title}</div>{subtitle&&<div className="nx-dialog-sub">{subtitle}</div>}</div>
        <Button variant="ghost" icon={X} onClick={onClose} aria-label="关闭" title="关闭"/></header>
      <div className="nx-dialog-content">{children}</div>
      {footer&&<div className="nx-dialog-footer">{footer}</div>}
    </div>
  </div>,document.body)
}
export function Drawer(props:OverlayProps){return <Overlay {...props} drawer/>}
export function Modal(props:OverlayProps){return <Overlay {...props}/>}
export function PageTitle({title,subtitle,actions,children}:{title:ReactNode;subtitle?:ReactNode;actions?:ReactNode;children?:ReactNode}){
  return <div className="nx-page-title"><div><h1>{title}</h1>{subtitle&&<div className="nx-sub">{subtitle}</div>}</div>{(actions||children)&&<div className="nx-actions">{actions}{children}</div>}</div>
}
export function Badge({tone='gray',dot,children}:{tone?:Tone;dot?:boolean;children:ReactNode}){
  return <span className={'nx-badge nx-'+tone}>{dot&&<i/>}{children}</span>
}
export function Field({label,required,hint,error,children,className=''}:{label:ReactNode;required?:boolean;hint?:ReactNode;error?:ReactNode;children:ReactNode;className?:string}){
  return <label className={'nx-field '+className}><span className="nx-field-label">{label}{required&&<b> *</b>}</span>{children}
    {error?<span className="nx-field-error" role="alert">{error}</span>:hint?<span className="nx-field-hint">{hint}</span>:null}</label>
}
export function Empty({title,description,action,icon:Icon=Inbox}:{title:ReactNode;description?:ReactNode;action?:ReactNode;icon?:LucideIcon}){
  return <div className="nx-empty"><span><Icon size={26}/></span><strong>{title}</strong>{description&&<p>{description}</p>}{action}</div>
}
export function Avatar({name,size=34,className=''}:{name:string;size?:number;className?:string}){
  const hash=Array.from(name).reduce((a,b)=>a+(b.codePointAt(0)??0),0)
  const styles=[['#e7e7fe','#4e51bf'],['#dcf4ed','#187361'],['#e6efff','#2c5fab'],['#f8e8dc','#aa5426']][hash%4]
  return <span className={'nx-avatar '+className} style={{width:size,height:size,fontSize:Math.round(size*.42),background:styles[0],color:styles[1]}} aria-hidden="true">{Array.from(name.trim())[0]?.toUpperCase()||'·'}</span>
}
export const money=(value:number,decimals=2)=>'¥'+Number(value||0).toLocaleString('zh-CN',{minimumFractionDigits:decimals,maximumFractionDigits:decimals})
export function Money({value}:{value:number}){return <span className="nx-money">{money(value)}</span>}
const fmt=new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai',hourCycle:'h23',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'})
export function fullTime(iso:string){if(!iso)return '—';if(iso.length<=10)return iso;const d=new Date(iso);return Number.isFinite(d.getTime())?fmt.format(d).slice(0,16):'—'}
export function shortDate(iso:string){return fullTime(iso).slice(0,10)}
export function sizeText(bytes:number){if(bytes<1024)return bytes+' B';const n=Math.min(4,Math.floor(Math.log(bytes)/Math.log(1024)));return parseFloat((bytes/1024**n).toFixed(1))+' '+['B','KB','MB','GB','TB'][n]}
export function errMsg(e:unknown){return e instanceof Error?e.message:'操作失败，请稍后重试'}
export function Brand({compact=false}:{compact?:boolean}){return <span className="nx-brand"><img src="/mark.svg" alt="" width="38" height="38"/><b>脉络</b>{!compact&&<span>Nexus</span>}</span>}
