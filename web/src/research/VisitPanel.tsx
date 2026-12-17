import {ArrowRight,ArrowUpRight,CalendarRange,ChevronRight,FileClock,FileText,FolderOpen,Plus,Radar,ScanText,UserRoundCheck} from 'lucide-react'
import type {Biz} from '../business/model'
import {Badge,Button,Empty,fullTime} from '../ui'
import type {Customer} from '../types'
import {names,tagsOf} from './fields'

export function ProfilePanel({p,c,compact=false,more}:{p:Biz;c:Customer;compact?:boolean;more?:()=>void}) {
  const s=p.state,profile=s.profiles[c.id],values=profile?.values||{}, ix=p.ix
  const visits=s.surveys.filter(v=>v.customer_id===c.id).sort((a,b)=>b.visited_on.localeCompare(a.visited_on))
  const pending=s.radar.customers[c.id]||0
  const list=Object.keys(names).filter(k=>values[k]&&k!=='tags'&&k!=='name'&&(!compact||k==='issue'||k==='needs'||k==='scope'))
  const upload=()=>p.go('survey',c.id)
  const tags=tagsOf(values.tags)
  return <div className={'rs-profile'+(compact?' compact':'')}>
    <section className="panel rs-box">
      <div className="nx-between nx-wrap"><h2>企业调研</h2>
        {compact&&profile?<button className="nx-link" onClick={more}>{profile.count} 次走访 <ChevronRight size={15}/></button>:
          compact&&!c.archived&&<Button size="sm" variant="soft" onClick={upload} icon={ScanText}>导入调研表</Button>}
      </div>
      {!c.archived&&<button className="rs-available" onClick={()=>p.go('radar',c.id)}><Radar size={18}/><span>{pending?pending+' 条匹配待核对':'查看匹配机会'}</span><ArrowRight size={16}/></button>}
      {profile?<><div className="nx-small">最近走访 {profile.last} · 按确认顺序更新</div>
        {tags.length>0&&<div className="nx-wrap">{tags.map(t=><Badge tone="purple" key={t}>{t}</Badge>)}</div>}
        <div className="rs-facts">{list.map(k=>{
          const v=profile.sources[k], visit=visits.find(x=>x.version_id===v)
          return <div key={k}><span>{names[k]}</span>
            <div><strong>{values[k]}</strong>{v&&visit&&<button className="nx-link rs-quote" title={'打开 '+ix.version(v)?.name} onClick={()=>p.openFile(v)}><FileText size={13}/>{visit.visited_on} · {visit.evidence[k]?.via==='manual'?'人工核对':'原件'}<ArrowUpRight size={13}/></button>}</div></div>
        })}</div></>:<p className="nx-small">上传走访材料，可提取企业标签、设备、生产难题和实际需求。</p>}
    </section>
    {!compact&&<section className="panel rs-box">
      <div className="nx-between nx-wrap"><h2>走访记录 <Badge>{visits.length}</Badge></h2>
        <button className="nx-link" onClick={()=>p.go('timeline',c.id,'customer')}><CalendarRange size={15}/> 全部业务历程</button>
      </div>
      {!visits.length&&<Empty icon={FileClock} title="还没有走访记录" description="调研表确认后会连同原件保存在这里。"/>}
      <div className="rs-visit-list">{visits.map((v,i)=>{
        const version=ix.version(v.version_id),d=ix.doc(version?.document_id||''),project=ix.project(d?.project_id||'')
        const old=s.surveys.filter(x=>x.customer_id===c.id).slice(s.surveys.filter(x=>x.customer_id===c.id).findIndex(x=>x.id===v.id)+1)
        const keys=Object.keys(names).filter(k=>k!=='name'&&v.approved[k])
        return <article key={v.id}>
          <header><time>{v.visited_on}</time><span>{ix.userName(v.user_id)} 核对</span><Badge tone="green">{v.method}</Badge></header>
          <button className="rs-original" onClick={()=>p.openFile(v.version_id)}><FileText size={18}/>{version?.name||'查看原件'} · V{version?.version}<ArrowUpRight size={14}/></button>
          {project&&<button className="nx-link rs-project" onClick={()=>p.go('timeline',project.id)}><FolderOpen size={14}/>{project.title}</button>}
          {v.approved.issue&&<p>{v.approved.issue}</p>}
          <details open={i===0}>
            <summary>确认内容 · {keys.length} 项</summary>
            <div className="rs-recorded">{keys.map(k=>{
              const prior=old.find(x=>x.approved[k])?.approved[k]
              return <div key={k}><span>{names[k]}</span><div>{prior&&prior!==v.approved[k]&&<><del>{prior}</del> → </>}{v.approved[k]}
                {v.evidence[k]?.via==='manual'&&<small> · 手动核对</small>}</div></div>
            })}</div>
          </details>
          <div className="nx-small">确认于 {fullTime(v.created_at)}</div>
        </article>
      })}</div>
    </section>}
  </div>
}
