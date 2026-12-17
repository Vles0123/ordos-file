import {useCallback,useEffect,useRef,useState} from 'react'
import {HardDrive,Pause,RefreshCw} from 'lucide-react'
import {request} from '../api'
import {Badge,Button,Modal,errMsg,sizeText} from '../ui'

type Snapshot={id:string;name:string;size:number;verified?:boolean;sha256?:string}
const phases={
  starting:'准备转存',checking:'核对已有副本',copying:'写入加密包',verifying:'回读校验',
  paused:'已暂停',failed:'未完成',done:'校验通过'
}
type Job={id:string;backup_id:string;phase:keyof typeof phases;bytes:number;total:number;
  running:boolean;message:string;sha256:string}
type Status={configured:boolean;rate:number;error:string;job:Job|null}

export default function NasArchive({supported,items,trial}:{supported:boolean;trial:boolean;items:Snapshot[]|undefined}){
  const [status,show]=useState<Status>(),[error,report]=useState(''),[busy,working]=useState(false)
  const [choice,choose]=useState(''),[confirm,ask]=useState<Snapshot>()
  const version=useRef(0)
  const read=useCallback(async()=>{
    const n=++version.current
    try{
      const update=await request<Status>('/nas/status')
      if(n===version.current){show(update);report('')}
    }catch(e){if(n===version.current)report(errMsg(e))}
  },[])
  useEffect(()=>{
    if(supported)void read()
    return ()=>{++version.current}
  },[read,supported])
  const job=status?.job
  useEffect(()=>{
    if(!job?.running||busy||error)return
    const timer=window.setTimeout(()=>void read(),1000)
    return ()=>window.clearTimeout(timer)
  },[status,job,busy,read,error])
  const approved=items?.filter(s=>s.verified===true)??[]
  const eligible=approved.filter(s=>/^[a-f0-9]{64}$/.test(s.sha256||''))
  const selected=eligible.find(s=>s.id===(choice||job?.backup_id))||eligible[0]
  async function submit(snapshot?:Snapshot){
    if(busy||(!snapshot&&!job?.running))return
    working(true)
    report('')
    const n=++version.current
    try{
      if(snapshot)await request<Job>('/nas/backups/'+snapshot.id,{confirm:true})
      else await request('/nas/jobs/'+job!.id+'/pause',{})
      if(n===version.current){ask(undefined);await read()}
    }catch(e){
      if(n===version.current){ask(undefined);report(errMsg(e))}
    }finally{working(false)}
  }
  const hint=!supported?'当前服务尚未启用 NAS 接口。':
    status?.error||(!status?error?'连接状态未知':'正在读取设置…':!status.configured?
      '管理员配置专用挂载目录后，可手动转存加密包。':
      '限速 '+status.rate+' MiB/s · 启动任务时核对卷标识，写入后回读校验。')
  return <div className="nx-nas" data-phase={job?.phase} aria-label="NAS 转存" role="region">
    <div className="nx-nas-line">
      <div className="nx-nas-main"><HardDrive size={17}/>NAS 转存
        <Badge tone={status?.configured?'blue':status?.error?'amber':'gray'}>
          {!supported?'未启用':!status?'待确认':status.configured?'已配置':status.error?'配置异常':'未配置'}</Badge></div>
      {supported&&<Button size="sm" variant="ghost" disabled={busy} icon={RefreshCw} onClick={read}>刷新状态</Button>}
    </div>
    {trial&&<div className="nx-note warn"><span><strong>本机演练 · 临时目录</strong>　使用虚构备份，不连接实际 NAS。服务退出后清空演练数据，请勿上传真实资料。</span></div>}
    <div className="nx-small">{hint}</div>
    {status?.configured&&(selected?<div className="nx-nas-line">
      <select className="control" value={selected.id} aria-label="选择转存的加密备份" disabled={busy||job?.running}
        onChange={e=>choose(e.target.value)}>{eligible.map(s=><option key={s.id} value={s.id}>{s.name} · {sizeText(s.size)}</option>)}</select>
      {job?.running?<Button size="sm" loading={busy} onClick={()=>submit()} icon={Pause}>暂停转存</Button>:
        <Button size="sm" loading={busy} disabled={!!error} onClick={()=>ask(selected)}>{
          job?.backup_id===selected.id&&(job.phase==='paused'||job.phase==='failed')?'核对并续传':
          job?.backup_id===selected.id&&job.phase==='done'?'重新核对':'转存到 NAS'}</Button>}
    </div>:items&&<div className="nx-small">创建或导入有效的加密备份后即可选择。</div>)}
    {status?.configured&&approved.length>eligible.length&&<div className="nx-small">旧版备份缺少加密包摘要。重新创建或导入后才可转存。</div>}
    {error&&<div role="alert" className="nx-error">{error} 请刷新状态。</div>}
    {job&&<div className="nx-nas-task" role="status">
      <div className="nx-nas-line">
        <span>备份 {job.backup_id.slice(0,8)} · {phases[job.phase]}</span>
        <span>{sizeText(job.bytes)} / {sizeText(job.total)}</span>
      </div>
      {job.running&&<progress aria-label={phases[job.phase]} max={job.total} value={job.bytes}/>}
      {job.message&&<div className={job.phase==='failed'?'nx-error':'nx-small'}>{job.message}</div>}
      {job.sha256&&<div className="nx-hash">SHA-256 · {job.sha256}</div>}
    </div>}
    {confirm&&<Modal title="确认转存到 NAS" onClose={()=>{if(!busy)ask(undefined)}} footer={<>
      <Button disabled={busy} onClick={()=>ask(undefined)}>取消</Button>
      <Button variant="primary" loading={busy} onClick={()=>submit(confirm)}>确认转存</Button></>}>
      <div className="nx-stack">
        <b style={{overflowWrap:'anywhere'}}>{confirm.name} · {sizeText(confirm.size)}</b>
        {trial&&<div className="nx-note warn">演练使用本机临时目录，不连接实际 NAS。</div>}
        <p>只把这份加密快照和校验清单写入管理员登记的专用目录。相同副本会核对并跳过，未完成的副本会核对后续传。本机备份会保留。</p>
        <p>请单独保存原备份口令。以后恢复时，需要导入加密包并进行隔离校验。</p>
      </div>
    </Modal>}
  </div>
}
