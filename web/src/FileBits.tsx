import {useRef,useState,type ReactNode} from 'react'
import {ArrowUpRight,CheckCheck,ChevronLeft,ChevronRight,CloudUpload,Copy as CopyIcon,FileSearch,MailCheck,Sparkles,TextQuote, type LucideIcon} from 'lucide-react'
import {Button,Badge,fullTime,shortDate} from './ui'
import type {Desk} from './App'
import type {Version} from './types'
import {formatFileType,isAI,isOCR,summaryLabel,type FileRecord} from './core'
import './bits.css'

export function FileStamp({name,size=39}:{name:string;size?:number}){
  const ext=formatFileType(name),color=ext==='PDF'?'#e45354':/^(DOCX?|ODT|RTF)$/.test(ext)?'#457ee8':/^(XLSX?|CSV|ODS)$/.test(ext)?'#1b9b75':/^(PNG|JPE?G|TIF|WEBP|HEIC)$/.test(ext)?'#9663d6':/^(PPTX?|ODP)$/.test(ext)?'#dc7a40':'#7183b1'
  const label=ext==='DOCX'||ext==='DOC'?'W':ext==='XLSX'?'XLS':ext==='JPEG'?'JPG':ext&&ext.length<=4?ext:'FILE'
  return <span className="nx-file-stamp" style={{width:size,height:size,color,background:color+'12',borderRadius:Math.round(size*.26)}} aria-hidden="true">
    <svg width={size*.7} height={size*.8} viewBox="0 0 32 36" fill="none">
      <path d="M8 2h11l9 9v19c0 2.2-1.8 4-4 4H8a4 4 0 0 1-4-4V6a4 4 0 0 1 4-4Z" fill="white" stroke={color} strokeWidth="1.6"/>
      <path d="M19 2v6a3 3 0 0 0 3 3h6" stroke={color} strokeWidth="1.3" fill={color+'22'}/>
      <path d="M8 13h8" stroke={color} strokeWidth="1.7" strokeLinecap="round" opacity=".55"/>
      <rect x="1" y="17" width="27" height="12.5" rx="3.2" fill={color}/>
      <text x="14.4" y="26.2" textAnchor="middle" fontWeight="700" fontFamily="Arial,sans-serif" fill="white" fontSize={label.length>3?8:9.5}>{label}</text>
    </svg></span>
}
export function FileDrop({accept,multiple,disabled,pick,children,className='',aria='选择文件'}:
  {accept?:string;multiple?:boolean;disabled?:boolean;pick:(files:File[])=>void;children:ReactNode;className?:string;aria?:string}){
  const [over,setOver]=useState(false),input=useRef<HTMLInputElement>(null)
  function choose(list:FileList|null){if(!disabled&&list?.length)pick(multiple?Array.from(list):[list[0]])}
  return <div className={'nx-drop '+className+(over?' over':'')+(disabled?' disabled':'')}
      onDragOver={e=>{e.preventDefault();if(!disabled){e.dataTransfer.dropEffect='copy';setOver(true)}}}
      onDragLeave={e=>{if(!e.currentTarget.contains(e.relatedTarget as Node))setOver(false)}}
      onDrop={e=>{e.preventDefault();setOver(false);choose(e.dataTransfer.files)}}
      onKeyDown={e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();input.current?.click()}}}
      role="button" aria-label={aria} tabIndex={disabled?-1:0} aria-disabled={disabled} onClick={()=>input.current?.click()}>
    <input hidden ref={input} type="file" accept={accept} multiple={multiple} disabled={disabled} onClick={e=>e.stopPropagation()} onChange={e=>{choose(e.currentTarget.files);e.currentTarget.value=''}}/>
    {children}
  </div>
}
export function Picker({pick,multiple=false,disabled,headline,detail,icon:Icon=CloudUpload}:{pick:(files:File[])=>void;multiple?:boolean;disabled?:boolean;headline?:string;detail:string;icon?:LucideIcon}){
  return <FileDrop pick={pick} multiple={multiple} disabled={disabled} className="nx-picker" aria={headline||'选择文件'}><span><Icon size={23}/></span><b>{headline||'拖放文件到这里，或点击选择'}</b><small>{detail}</small></FileDrop>
}
export function Copy({value,label='复制'}:{value:string;label?:string}){
  const [status,setStatus]=useState<'ok'|'fail'>()
  const handle=async()=>{
    try{await navigator.clipboard.writeText(value);setStatus('ok')}catch{setStatus('fail')}
    window.setTimeout(()=>setStatus(undefined),2500)
  }
  return <Button variant="ghost" size="sm" icon={status==='ok'?CheckCheck:CopyIcon} onClick={handle}>{status==='ok'?'已复制':status==='fail'?'请手动复制':label}</Button>
}
export function Pager({page,count,size=12,change}:{page:number;count:number;size?:number;change:(n:number)=>void}){
  const pages=Math.ceil(count/size)
  if(pages<=1)return null
  return <div className="nx-pager"><div>共 {count} 条</div><div className="nx-row">
    <Button size="sm" icon={ChevronLeft} aria-label="上一页" disabled={page<=1} onClick={()=>change(page-1)}/>{page} / {pages}
    <Button size="sm" icon={ChevronRight} aria-label="下一页" disabled={page>=pages} onClick={()=>change(page+1)}/></div></div>
}
export function Evidence({p,record:r,v,compact=false}:{p:Desk;record:FileRecord;v?:Version;compact?:boolean}){
  const last=r.sent.find(s=>s.version.id===v?.id)||r.sent[0]
  if(!last)return null
  const {version,item}=last
  return <div className={'nx-sent-line '+(compact?'compact':'')}>
    <span><MailCheck size={16}/> {item.mode==='local'?'本地留档':'发件留档'} <b>V{version.version}</b></span>
    {version.id!==r.latest.id&&<span>库内最新 <b>V{r.latest.version}</b></span>}
    {!compact&&<span title={fullTime(item.sent_at)}>{shortDate(item.sent_at)} · {item.to_email}</span>}
    <button onClick={()=>p.go('deliveries',item.id)}>查凭证 <ArrowUpRight size={14}/></button>
  </div>
}
export function Reference({v,full=false,snippet}:{v:Version;full?:boolean;snippet?:string}){
  if(!v.summary&&!snippet)return null
  const AI=isAI(v)||isOCR(v)
  return <div className={'nx-reference '+(full?'full ':'')+(AI?'smart':'')}>
    <span>{AI?<Sparkles size={14}/>:<TextQuote size={14}/>} {snippet?'正文命中':summaryLabel(v)}</span>
    <span>{snippet||v.summary}</span>
  </div>
}
export function RowHead({title,more,onMore,children}:{title:ReactNode;more?:string;onMore?:()=>void;children?:ReactNode}){
  return <div className="nx-row-head"><h2>{title}</h2>{children||onMore&&<button className="nx-link" onClick={onMore}>{more||'查看全部'}<ChevronRight size={14}/></button>}</div>
}
