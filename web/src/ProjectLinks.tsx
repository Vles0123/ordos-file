import {useMemo} from 'react'
import {ArrowUpRight, ChevronDown, FolderKanban, GitMerge, Waypoints} from 'lucide-react'
import {associations,relationType,strength,type Association} from './affinity'
import type {FileIndex,FileRecord} from './core'
import type {Desk} from './App'
import type {Version} from './types'
import './projectlinks.css'

type Base={map:FileIndex;r:FileRecord;v:Version;p:Desk}
function Signal({a}:{a:Association}){
  return <span className={'nx-strength level-'+a.level} title={a.why}><i aria-hidden="true"><b/><b/><b/></i>{strength(a)}</span>
}
function Name({a,p}:{a:Association;p:Desk}){
  if(!a.usable)return <span className="nx-pj-name">{a.project.title} · 已归档</span>
  return <button className="nx-pj-name" onClick={()=>p.go('projects',a.project.id)}>{a.project.title}<ArrowUpRight size={12}/></button>
}
export function ProjectLine({map,r,v,p}:Base){
  const items=useMemo(()=>associations(map,r,v),[map,r,v]),one=items[0]
  if(!one)return <span className="nx-pj-absent">未关联项目</span>
  return <div className="nx-pj-line"><FolderKanban size={14}/><Name a={one} p={p}/>
    <button className="nx-pj-open" onClick={()=>p.openFile(v.id,'projects')} title={'查看关联依据 · '+one.why}>
      <Signal a={one}/><span>{relationType(one)}</span>{items.length>1&&<span>另有 {items.length-1} 项</span>}<span className="nx-pj-more">查看依据</span>
    </button>
  </div>
}
export function ProjectLinks({map,r,v,p,expanded,goProof}:Base&{expanded:boolean;goProof:(id:string,ref:string)=>void}){
  const items=useMemo(()=>associations(map,r,v),[map,r,v])
  const first=items[0]
  if(!first)return <div className="nx-rel-zero"><FolderKanban size={15}/>未关联项目<span>{r.opportunityIds.length?'仅有商机记录，没有可核对的项目凭证。':'当前可见资料中没有项目依据。'}</span></div>
  return <details key={v.id} className="nx-rel" open={expanded||undefined}>
    <summary><FolderKanban size={17}/><span className="nx-rel-lead">关联项目{items.length>1?' · '+items.length:''}</span>
      <strong>{first.project.title}</strong><Signal a={first}/><span className="nx-rel-type">{relationType(first)}</span>
      <span className="nx-rel-toggle"><span>依据</span><ChevronDown size={15}/></span></summary>
    <div className="nx-rel-content">{items.map(a=><div className="nx-rel-item" key={a.project.id}>
      <div className="nx-rel-title">{items.length>1?<><Name a={a} p={p}/><Signal a={a}/><span>{relationType(a)}</span></>:a.usable?<button className="nx-link" onClick={()=>p.go('projects',a.project.id)}>项目详情<ArrowUpRight size={13}/></button>:<span>已归档</span>}
      {a.usable&&<button className="nx-link" onClick={()=>p.go('graph',a.project.id)}><Waypoints size={13}/>查看图谱</button>}</div>
      <div className="nx-rel-reason">{a.assigned&&a.facts.some(x=>x.version.id===v.id)?'文件已归入该项目 · ':''}{a.why}
        {a.number&&!a.why.includes(a.number)&&<span> · 合同 {a.number}</span>}</div>
      {a.facts.length>0&&<div className="nx-rel-facts">
        {a.facts.map((f,i)=><button key={i} className={f.version.id===v.id?'active':''} onClick={()=>goProof(f.version.id,f.ref)}>
         <b>V{f.version.version}</b><span>{f.label}{f.archived?' · 已归档':''}</span><ArrowUpRight size={13}/></button>)}
      </div>}
      {a.other&&!a.facts.some(f=>f.version.id===v.id)&&<div className="nx-rel-notice">凭证引用的是 {a.other}，当前查看的是 V{v.version}。</div>}
      {!a.direct&&<div className="nx-rel-notice">仅供核对，文件尚未归入此项目。</div>}
    </div>)}
    <div className="nx-rel-legend"><GitMerge size={13}/><span>强关联有直接归属或本版凭证。中关联来自其他版本的凭证、合同号或项目全名。弱关联仅表示商机相同。</span></div>
    </div>
  </details>
}
