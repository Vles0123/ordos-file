import {useState,useEffect,useMemo} from 'react'
import {diffArrays,diffWordsWithSpace} from 'diff'
import {ArrowRight,ArrowRightLeft,GitCompareArrows,Info,FileText,ScanLine,ChevronRight} from 'lucide-react'
import type {Desk} from './App'
import {Badge,Button,Empty,Spinner,errMsg,shortDate} from './ui'
import {request} from './api'
import type {FileRecord} from './core'
import type {Version} from './types'
export type Text={text:string;summary:string;engine:string}

export function useText(id:string){
  const [body,setBody]=useState<Text>(),[error,setError]=useState('')
  useEffect(()=>{
    if(!id)return
    const ctl=new AbortController()
    setBody(undefined);setError('')
    request<Text>('/versions/'+id+'/content',undefined,ctl.signal).then(b=>{if(!ctl.signal.aborted)setBody(b)}).catch(e=>{if(!ctl.signal.aborted)setError(errMsg(e))})
    return ()=>ctl.abort()
  },[id])
  return {body,error,setBody}
}
type Line={a:string;b:string;left:number;right:number}
function changes(a:string,b:string){
  const split=(x:string)=>x.replace(/\r/g,'').split('\n').map(v=>v.trim()).filter(Boolean).slice(0,2500)
  const before=split(a),after=split(b)
  const diff=diffArrays(before,after,{timeout:170,maxEditLength:1400})
  if(!diff)return {truncated:true,rows:[] as Line[]}
  const rows:Line[]=[],deleted:string[]=[],added:string[]=[]
  let left=1,right=1
  function flush(){
    for(let i=0;i<Math.max(deleted.length,added.length);i++)
      rows.push({a:deleted[i]||'',b:added[i]||'',left:left+i,right:right+i})
    left+=deleted.length;right+=added.length;deleted.length=0;added.length=0
  }
  for(const change of diff){
    if(change.removed)deleted.push(...change.value)
    else if(change.added)added.push(...change.value)
    else {flush();left+=change.value.length;right+=change.value.length}
  }
  flush()
  return {rows,truncated:before.length>=2500||after.length>=2500}
}
function highlighted(row:Line,side:'a'|'b'){
  const s=row[side]
  if(!s)return <span className="nx-muted">—</span>
  if(!row.a||!row.b||s.length>450)return <mark>{s.slice(0,450)}{s.length>450?'…':''}</mark>
  const diff=diffWordsWithSpace(row.a,row.b,{timeout:15,maxEditLength:250})
  if(!diff)return <mark>{s}</mark>
  return diff.map((x,i)=>{
    if(side==='a'&&x.added||side==='b'&&x.removed)return null
    return x.removed||x.added?<mark key={i}>{x.value}</mark>:x.value
  })
}
function totals(text:string){
  if(!/净重.{0,8}吨/.test(text)||!/金额.{0,8}元/.test(text))return
  const m=text.match(/(?:^|\n)合计\s+([\d,]+(?:\.\d+)?)\s+([\d,]+(?:\.\d+)?)(?:\s|$)/m)
  if(m)return [m[1],m[2]]
}
function delta(before:string,after:string,unit:string){
  const safe=/^(?:[0-9]{1,12}|[0-9]{1,3}(?:,[0-9]{3}){1,3})(?:\.[0-9]{1,3})?$/
  if(!safe.test(before)||!safe.test(after))return null
  const milli=(s:string)=>{const [n,f='']=s.replaceAll(',','').split('.');return Number(n)*1000+Number(f.padEnd(3,'0'))}
  const n=milli(after)-milli(before)
  if(!n||!Number.isSafeInteger(n))return null
  return <span className="nx-amount-change">{n>0?'多':'少'} {Math.abs(n/1000).toLocaleString('zh-CN',{maximumFractionDigits:3})} {unit}</span>
}
function TextDiff({a,b,va,vb}:{a:string;b:string;va:Version;vb:Version}){
  const {rows,truncated}=useMemo(()=>changes(a,b),[a,b])
  const one=totals(a),two=totals(b)
  const [limit,setLimit]=useState(24)
  const identical=va.sha256===vb.sha256
  return <div className="nx-stack">
    <div className={'nx-note '+(identical?'success':'warn')}><ScanLine size={17}/><div>
      <strong>{identical?'两份文件的 SHA-256 一致':'两份文件的 SHA-256 不同'}</strong>
      {a&&b&&!identical&&(rows.length?'，已定位 '+rows.length+' 处文本差异。':'，可对照的文字没有明显变化，请复核图像、排版或元数据。')}
      {!identical&&(!a||!b)&&'。至少有一版未提取到正文，请下载原件对照。'}
    </div></div>
    {one&&two&&(one[0]!==two[0]||one[1]!==two[1])&&<div className="nx-diff-kpis">
      {['合计净重','合计金额'].map((label,i)=>one[i]!==two[i]&&<div key={label}>
        <div>{label} · {i?'元':'吨'}</div>
        <div><b>{one[i]}</b><ArrowRight size={16}/><b>{two[i]}</b>{delta(one[i],two[i],i?'元':'吨')}</div>
      </div>)}
    </div>}
    {a&&b&&rows.length>0&&<div className="nx-diff-table">
      <div className="nx-diff-pair nx-diff-head"><div>V{va.version} · 原文</div><div>V{vb.version} · 对照</div></div>
      {rows.slice(0,limit).map((row,i)=><div className="nx-diff-pair" key={i}>
        <div><small>{row.a?row.left:''}</small><span>{highlighted(row,'a')}</span></div>
        <div><small>{row.b?row.right:''}</small><span>{highlighted(row,'b')}</span></div>
      </div>)}
      {rows.length>limit&&<button className="nx-show-all" onClick={()=>setLimit(n=>n+24)}>显示更多差异</button>}
    </div>}
    {truncated&&<div className="nx-error">文档较长或差异过多，本次只对照部分内容。</div>}
    <div className="nx-small">按已提取正文逐行对照，行号对应提取文本。可能遗漏扫描页、格式、批注或未解析内容。请结合原件确认。</div>
  </div>
}
export function Compare({p,record:r,base,other,preview}:{p:Desk;record:FileRecord;base:Version;other?:string;preview:(id:string)=>void}){
  const first=other&&r.versions.find(x=>x.id===other&&x.id!==base.id)||r.sent.find(x=>x.version.id!==base.id)?.version||r.versions.find(x=>x.id!==base.id)
  const [left,setLeft]=useState(first?.id||''),[right,setRight]=useState(base.id)
  const a=r.versions.find(x=>x.id===left),b=r.versions.find(x=>x.id===right)
  const one=useText(left),two=useText(right)
  if(!a||!b)return <Empty icon={GitCompareArrows} title="还没有第二个版本" description="上传修订版后，可以逐行对照可提取的正文。"/>
  function swap(){setLeft(right);setRight(left)}
  const label=(v:Version)=>'V'+v.version+(r.sent.some(s=>s.version.id===v.id)?' · 已发留档':'')+(r.latest.id===v.id?' · 最新':'')+' · '+shortDate(v.created_at)
  const select=(side:Version,change:(x:string)=>void,opposite:string)=><div className="nx-grow">
    <select className="control" value={side.id} aria-label={side.id===left?'原文版本':'对照版本'} onChange={e=>e.target.value===opposite?swap():change(e.target.value)}>
      {r.versions.map(x=><option value={x.id} key={x.id}>{label(x)}</option>)}</select>
    <button className="nx-link" style={{marginTop:8}} onClick={()=>preview(side.id)}><FileText size={14}/>打开 V{side.version} 原件<ChevronRight size={14}/></button>
  </div>
  return <div className="nx-stack">
    <div className="nx-row nx-diff-chooser">{select(a,setLeft,right)}<Button aria-label="交换版本" title="交换版本" icon={ArrowRightLeft} onClick={swap} variant="ghost"/>{select(b,setRight,left)}</div>
    {one.error||two.error?<div className="nx-error">{one.error||two.error}</div>:one.body&&two.body?<TextDiff a={one.body.text} b={two.body.text} va={a} vb={b}/>:<div className="nx-loading"><Spinner/>正在读取两份原件的提取内容</div>}
  </div>
}
