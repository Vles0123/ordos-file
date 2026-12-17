import {useMemo,useState} from 'react'
import {ArrowDownWideNarrow,ArrowUpDown,ArrowUpRight,CalendarDays,ChevronRight,FileCheck2,Files,FolderOpen,GitCompareArrows,History,Plus,Search,UploadCloud,UsersRound} from 'lucide-react'
import {Badge,Button,Empty,PageTitle} from '../ui'
import type {Desk} from '../App'
import {collect,type Moment} from './events'
import {byName} from '../business/model'
import {Pager} from '../FileBits'
import type {Tone} from '../ui'
const color:Record<string,Tone>={交付:'green',回款:'green',文件:'gray',合同:'purple',审批:'blue',立项:'purple',签约:'purple',调研:'blue',修订:'amber',跟进:'blue',开票:'purple'}
const months=Array.from({length:12},(_,i)=>String(i+1).padStart(2,'0'))
export default function Timeline(p:Desk){
  const s=p.state
  const {rows,ix,openProjects,meta}=useMemo(()=>collect(s),[s])
  const start=p.action==='customer'?'':p.id
  const [cid,customer]=useState(p.action==='customer'?p.id:ix.project(start)?.customer_id||'')
  const [pid,project]=useState(start)
  const [year,setYear]=useState(''),[month,setMonth]=useState(''),[line,business]=useState(''),[material,part]=useState('')
  const [term,search]=useState(''),[oldest,reverse]=useState(!!start),[page,move]=useState(1)
  const current=ix.project(pid),time=year||month
  const options=s.customers.filter(c=>!c.archived).sort(byName)
  const projects=openProjects.filter(x=>!cid||x.customer_id===cid)
  const years=[...new Set(rows.map(e=>e.date.slice(0,4)))].sort().reverse()
  const filtered=rows.filter(e=>(!cid||e.cid===cid)&&(!pid||e.pids.includes(pid))&&(!year||e.date.startsWith(year))&&(!line||e.line===line)&&(!material||e.material===material)
    &&(!term.trim()||[e.title,e.sub,e.kind,e.who,ix.customerName(e.cid),...e.pids.map(id=>ix.project(id)?.title),...e.files.map(id=>ix.version(id)?.name)].join(' ').toLowerCase().includes(term.toLowerCase().trim())))
  const list=filtered.filter(e=>!month||e.date.slice(5,7)===month).sort((a,b)=>(oldest?1:-1)*a.date.localeCompare(b.date))
  const active=pid||cid||line||time||term||material
  const counts=months.map(m=>filtered.filter(e=>e.date.slice(5,7)===m).length)
  const max=Math.max(1,...counts),size=24,index=Math.max(1,Math.min(page,Math.ceil(list.length/size)))
  const pids=new Set(list.filter(x=>!x.shared||x.pids.length===1).flatMap(x=>x.pids))
  const grouped=new Map<string,Moment[]>()
  for(const event of list.slice((index-1)*size,index*size)){
    const heading=event.date.slice(0,7)
    if(!grouped.has(heading))grouped.set(heading,[])
    grouped.get(heading)!.push(event)
  }
  const focusProject=(id:string)=>{
    project(id);customer(ix.project(id)?.customer_id||'');setYear('');setMonth('');search('');business('');part('');move(1);reverse(true)
    window.scrollTo(0,0)
  }
  function clear(){focusProject('');reverse(false)}
  function allTime(){setYear('');setMonth('');move(1)}
  function withinMonth(m:string){setMonth(m===month?'':m);move(1)}
  return <div className="rs-time">
    <PageTitle title={current?'项目历程':'业务时间轴'} subtitle={current?current.title+' · '+ix.contract(current.contract_id)?.number:'按业务日期回看走访、修订、签约、票款和交付。'}>
      {current&&<Button icon={FolderOpen} onClick={()=>p.go('projects',pid)}>项目详情</Button>}
      {current&&<Button icon={Files} onClick={()=>p.go('files',pid)}>查看原件</Button>}
      <Button icon={UploadCloud} variant="primary" onClick={()=>p.add({customer_id:cid,project_id:pid})}>{current?'补充项目材料':'上传文件'}</Button>
    </PageTitle>
    <section className="panel rs-calendar">
      <div className="rs-time-filters">
        <label className="control rs-search"><Search size={16}/><input aria-label="搜索时间轴" placeholder="查客户、文件、项目或经手人" value={term} onChange={e=>{search(e.target.value);move(1)}}/></label>
        <select aria-label="时间轴客户" className="control" value={cid} onChange={e=>{customer(e.target.value);project('');move(1)}}>
          <option value="">全部客户</option>{options.map(c=><option value={c.id} key={c.id}>{c.name}</option>)}</select>
        <select aria-label="时间轴项目" className="control" value={pid} onChange={e=>{project(e.target.value);move(1)}}>
          <option value="">全部项目</option>{projects.map(x=><option key={x.id} value={x.id}>{x.title}</option>)}</select>
        <select className="control" aria-label="时间轴业务类型" value={line} onChange={e=>{business(e.target.value);move(1)}}>
          <option value="">全部业务类型</option>{s.lines.map(x=><option key={x}>{x}</option>)}</select>
        <select className="control" aria-label="时间轴资料类别" value={material} onChange={e=>{part(e.target.value);move(1)}}>
          <option value="">全部资料类别</option>{s.materials.map(x=><option key={x}>{x}</option>)}</select>
      </div>
      <div className="rs-chart-title nx-between nx-wrap">
        <div className="nx-row">
          <select className="control" aria-label="时间轴年度" value={year} onChange={e=>{setYear(e.target.value);setMonth('');move(1)}}>
            <option value="">全部年度</option>{years.map(y=><option key={y} value={y}>{y} 年</option>)}</select>
          <span className="nx-small">{month?Number(month)+' 月 · ':''}{list.length} 条记录 · {pids.size} 个项目 · {new Set(list.map(x=>x.cid)).size} 家客户</span>
        </div>
        <div className="nx-wrap">
          {time&&<button className="nx-link" onClick={allTime}>全部月份</button>}
          {active&&<button className="nx-link" onClick={clear}>重置筛选</button>}
          <button className="nx-link" onClick={()=>{reverse(!oldest);move(1)}}><ArrowUpDown size={14}/>{oldest?'从早到晚':'从晚到早'}</button>
        </div>
      </div>
      <div className="rs-months">{months.map((m,i)=><button key={m} aria-label={i+1+' 月 · '+counts[i]+' 条记录'} aria-pressed={m===month} title={i+1+' 月 · '+counts[i]+' 条记录'} onClick={()=>withinMonth(m)}>
        <b>{counts[i]||'–'}</b>
        <span><i style={{height:counts[i]?Math.max(7,counts[i]/max*100)+'%':'2px'}}/></span>
        <small>{i+1}月</small>
      </button>)}</div>
      <footer className="nx-between nx-wrap"><span className="nx-small">每柱为当月业务记录数，点击月份筛选。{year?'':'跨年数据按月份合并。'}</span>
        {current&&time?<button onClick={()=>focusProject(pid)} className="nx-link">查看完整项目 <ArrowUpRight size={14}/></button>:
          s.config.demo&&!pid&&ix.projectOpen('p-chengchuan')&&<button className="nx-link" onClick={()=>focusProject('p-chengchuan')}>查看 4 月立项、11 月补件 <ArrowRightIcon/></button>}</footer>
    </section>
    <div className="rs-stream">
      {!list.length&&<section className="panel"><Empty icon={CalendarDays} title="当前范围内没有记录" description="请核对客户权限或调整月份与业务类型。" action={<Button onClick={clear}>清空条件</Button>}/></section>}
      {[...grouped.entries()].map(([key,events])=><section key={key} className="rs-group">
        <div className="rs-period"><span>{key.slice(0,4)} 年</span><h2>{Number(key.slice(5))} 月</h2><small>{list.filter(x=>x.date.startsWith(key)).length} 条记录</small></div>
        <div className="panel rs-events">{events.map(e=>{
          const open=()=>e.to?p.go(...e.to):e.files.length&&p.openFile(e.files[0])
          return <article key={e.id}>
            <div className="rs-mark"><time>{e.date.slice(5).replace('-','/')}</time><i className={color[e.kind]||'gray'}/></div>
            <div className="rs-event">
              <header><Badge tone={color[e.kind]||'gray'}>{e.kind}</Badge><span>{e.line}</span><span>{e.material}</span>{e.who&&<span>{e.who}</span>}{e.shared&&<Badge>同商机</Badge>}</header>
              <button onClick={open} className="rs-event-title">{e.title}<ArrowUpRight size={15}/></button>
              {e.sub&&<p>{e.sub}</p>}
              <footer>
                <button className="nx-link" onClick={()=>p.go('customers',e.cid)}>{ix.customerName(e.cid)}</button>
                {e.pids.map(id=>!pid||time||material||line||term?<button className="nx-link" key={id} onClick={()=>focusProject(id)}><FolderOpen size={13}/>{ix.project(id)?.title} · 完整历程</button>:null)}
                {e.to&&e.files.map(id=>{const v=ix.version(id);return v&&<button className="nx-link" key={id} onClick={()=>p.openFile(id)}><FileCheck2 size={13}/>{v.name} · V{v.version}</button>})}
                {e.previous&&<button onClick={()=>p.openFile(e.files[0],'diff',e.previous)} className="nx-link"><GitCompareArrows size={14}/>对比上版</button>}
              </footer>
            </div>
          </article>
        })}</div>
      </section>)}
      <Pager count={list.length} size={size} page={index} change={n=>{move(n);document.querySelector('.rs-stream')?.scrollIntoView({block:'start'})}}/>
      <p className="nx-small rs-legend">有走访或补录日期时优先按业务日期排列，发件和票款分别按发件日与发生日排列。同一商机下的早期记录标注“同商机”，不据此认定文件属于某个项目。</p>
    </div>
  </div>
}
function ArrowRightIcon(){return <ChevronRight size={14}/>}
