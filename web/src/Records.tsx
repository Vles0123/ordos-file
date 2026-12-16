import {useMemo,useState} from 'react'
import {Archive,ArchiveRestore,ArrowUpRight, CheckCheck,ChevronRight, Clock3, FileClock, FolderOpen, Inbox, Info, Layers3, Mail, Search,Send, Share2, UploadCloud} from 'lucide-react'
import type {Desk} from './App'
import type {State,Share} from './types'
import {Avatar,Badge,Button,Empty,PageTitle,errMsg,fullTime,money} from './ui'
import {indexState,byLatest} from './business/model'
import {entryLabels} from './business/labels'
import {FileStamp,Pager} from './FileBits'
import {byTime,fileIndex} from './core'
import ArchivePrompt,{type ArchiveTarget} from './ArchivePrompt'
import './records.css'
const entities={customers:'客户档案',contacts:'联系人',opportunities:'商机',followups:'跟进',contracts:'合同',projects:'项目',entries:'票款',deliveries:'交付',documents:'文件'}
type Archived=ArchiveTarget & {date:string;customer:string;extra:string;version_id?:string}
function archivedRows(s:State):Archived[]{
  const ix=indexState(s)
  const a:Archived[]=[]
  for(const entity of Object.keys(entities) as (keyof typeof entities)[]){
    for(const r of s[entity]){
      if(!r.archived)continue
      const name='name' in r?r.name:'title' in r?r.title:'body' in r?r.body:entryLabels[r.kind]+' '+money(r.amount)
      const customer='customer_id' in r?ix.customerName(r.customer_id):''
      const extra='number' in r?r.number:'position' in r?r.position:'industry' in r?r.industry:'version_ids' in r?r.version_ids.length+' 份附件':''
      a.push({entity,id:r.id,archived:true,date:r.updated_at,customer,name,extra,version_id:'latest_version_id' in r?r.latest_version_id:'version_id' in r?r.version_id:''})
    }
  }
  return a.sort((a,b)=>b.date.localeCompare(a.date))
}
function ArchiveBox(p:Desk){
  const s=p.state,rows=useMemo(()=>archivedRows(s),[s])
  const [q,setQ]=useState(''),[kind,setKind]=useState(''),[page,setPage]=useState(1),[selected,setSelected]=useState<Archived>()
  const list=rows.filter(r=>(!kind||r.entity===kind)&&[r.name,r.customer,r.extra].join(' ').toLowerCase().includes(q.trim().toLowerCase()))
  const size=12,index=Math.max(1,Math.min(page,Math.ceil(list.length/size)))
  return <>
    <PageTitle title="归档箱" subtitle="保留历史记录与业务关联，恢复时需要填写原因。"/>
    <section className="panel">
      <div className="nx-record-filters">
        <div className="control nx-searchbox nx-grow"><Search size={17}/><input placeholder="搜索归档名称、客户或编号" aria-label="查找归档记录" value={q} onChange={e=>{setQ(e.target.value);setPage(1)}}/></div>
        <select className="control" value={kind} onChange={e=>{setKind(e.target.value);setPage(1)}} aria-label="归档类型">
          <option value="">全部类型 · {rows.length}</option>
          {Object.entries(entities).map(([key,label])=><option key={key} value={key}>{label} · {rows.filter(r=>r.entity===key).length}</option>)}</select>
      </div>
      {list.slice((index-1)*size,index*size).map(r=>{
        const permitted=s.user.role!=='sales'||!['projects','entries','deliveries'].includes(r.entity)
        return <div className="nx-arch-row" key={r.id}>
          <span className="nx-tile nx-gray"><Archive size={18}/></span>
          <div className="nx-grow"><div className="nx-row"><b className="nx-ell" title={r.name}>{r.name}</b><Badge>{entities[r.entity as keyof typeof entities]}</Badge></div>
            <div className="nx-small nx-ell">{[r.customer,r.extra,fullTime(r.date)+' 归档'].filter(Boolean).join(' · ')}</div></div>
          <div className="nx-wrap">{r.version_id&&<Button size="sm" variant="ghost" onClick={()=>p.openFile(r.version_id!)}>查看原件</Button>}
            {s.user.role==='boss'&&<Button size="sm" variant="ghost" icon={FileClock} onClick={()=>p.go('audit',r.id)}>操作记录</Button>}
            {permitted?<Button size="sm" icon={ArchiveRestore} onClick={()=>setSelected(r)}>恢复</Button>:<Badge>只读</Badge>}</div>
        </div>
      })}
      {!list.length&&<Empty icon={Archive} title={rows.length?'没有符合条件的记录':'归档箱为空'} description="这里只显示权限范围内的已归档业务和文件。"/>}
      <Pager count={list.length} size={size} page={index} change={setPage}/>
    </section>
    {selected&&<ArchivePrompt p={p} target={selected} close={()=>setSelected(undefined)}/>}
  </>
}
function InboxPage(p:Desk){
  const {state:s}=p,map=useMemo(()=>fileIndex(s),[s]),{ix}=map
  const [tab,setTab]=useState(p.action==='sent'?'out':'in'),[q,setQ]=useState(''),[onlyNew,setOnlyNew]=useState(false),[busy,setBusy]=useState(''),[page,setPage]=useState(1)
  const received=s.shares.filter(x=>x.user_id===s.user.id),outgoing=s.shares.filter(x=>x.sender_id===s.user.id)
  const incoming=tab==='in',unread=received.filter(x=>!x.read_at).length
  const list=(incoming?received:outgoing).filter(x=>!onlyNew||!x.read_at).filter(x=>[x.message,ix.version(x.version_id)?.name,ix.userName(incoming?x.sender_id:x.user_id)].join(' ').toLowerCase().includes(q.trim().toLowerCase()))
   .sort((a,b)=>Number(b.id===p.id)-Number(a.id===p.id)||byTime(a,b))
  async function open(f:Share,mode:'preview'|'diff'|'verify'='preview'){
    if(busy)return
    setBusy(f.id)
    try{
      if(incoming&&!f.read_at)await p.post('/shares/'+f.id+'/read',{})
      const v=ix.version(f.version_id),r=v&&map.byDoc.get(v.document_id)
      const sent=r?.sent.find(x=>x.version.id!==v?.id)
      p.openFile(f.version_id,mode,sent?.version.id)
    }catch(e){p.toast(errMsg(e),'error');void p.refresh().catch(()=>{})}finally{setBusy('')}
  }
  function switchTab(value:string){setTab(value);setOnlyNew(false);setPage(1)}
  const size=10,index=Math.max(1,Math.min(page,Math.ceil(list.length/size)))
  return <>
    <PageTitle title="内部传阅" subtitle="始终打开同事发送的那一版。传阅不会改变客户授权。">
      <Button variant="primary" icon={FolderOpen} onClick={()=>p.go('files')}>选文件传阅</Button>
    </PageTitle>
    <div className="panel">
      <div className="nx-record-filters nx-inbox-filters">
        <div className="nx-tabs"><button className={incoming?'active':''} onClick={()=>switchTab('in')}><Inbox size={16}/>收到的{unread>0?' · '+unread+' 未读':''}</button>
          <button className={!incoming?'active':''} onClick={()=>switchTab('out')}><Send size={15}/>发出的</button></div>
        <div className="control nx-searchbox nx-grow"><Search size={17}/><input placeholder="查文件、同事或留言" aria-label="查找传阅记录" value={q} onChange={e=>{setQ(e.target.value);setPage(1)}}/></div>
        <label className="nx-check"><input type="checkbox" checked={onlyNew} onChange={e=>{setOnlyNew(e.target.checked);setPage(1)}}/>只看未读</label>
      </div>
      {list.slice((index-1)*size,index*size).map(x=>{
        const v=ix.version(x.version_id);if(!v)return null
        const r=map.byDoc.get(v.document_id);if(!r)return null
        const user=ix.userName(incoming?x.sender_id:x.user_id)
        return <article className={'nx-inbox-item '+(x.id===p.id?'focus':'')} key={x.id}>
          <div className="nx-row">
            <Avatar name={user} size={31}/><b>{incoming?user+' 发给我':'发送给 '+user}</b>
            {x.read_at?<Badge tone="green">已读</Badge>:<Badge tone="purple" dot>未读</Badge>}<time>{fullTime(x.created_at)}</time>
          </div>
          <div className="nx-inbox-content">
            <p>{x.message||'请查阅以下文件。'}</p>
            <div className="nx-shared-file">
              <FileStamp name={v.name}/><div className="nx-grow"><div className="nx-row"><b className="nx-ell">{v.name}</b><Badge tone="purple">V{v.version}</Badge></div>
                <div className="nx-small">{r.customer?.name} · {ix.userName(v.user_id)} 保存 · {shortVersionTime(v.created_at)}</div></div>
              <div className="nx-wrap">
                {r.versions.length>1&&<Button size="sm" variant="ghost" icon={Layers3} onClick={()=>open(x,'diff')}>对比版本</Button>}
                <Button size="sm" variant="soft" loading={busy===x.id} onClick={()=>open(x)}>打开 V{v.version}<ArrowUpRight size={15}/></Button>
              </div>
            </div>
            {x.read_at&&<div className="nx-small"><CheckCheck size={14}/> {fullTime(x.read_at)} 打开了传阅</div>}
          </div>
        </article>
      })}
      {!list.length&&<Empty icon={Mail} title={q||onlyNew?'没有符合条件的传阅':incoming?'暂无收到的传阅':'尚未传阅文件'} description="在文件详情里选择“内部传阅”，可给有权限的同事发送指定版本。"/>}
      <Pager page={index} count={list.length} size={size} change={setPage}/>
    </div>
  </>
}
function shortVersionTime(v:string){return fullTime(v).slice(0,10)}
export default function Records(p:Desk){return p.page==='shares'?<InboxPage {...p} key={p.action+p.id}/>:<ArchiveBox {...p}/>}

