import {useEffect,useMemo,useRef,useState} from 'react'
import {ShieldCheck, ShieldAlert, FileSearch, Fingerprint, ChevronRight, FileQuestion, History, GitCompareArrows, RefreshCw, CircleCheck, CircleAlert,ArrowRight} from 'lucide-react'
import type {Desk} from './App'
import {Badge,Button,Modal,Spinner,errMsg,sizeText,fullTime} from './ui'
import {FileStamp,Picker,Copy,Evidence} from './FileBits'
import type {Version} from './types'
import {fileIndex} from './core'
import {request} from './api'
type Selected={id:string;mode?:'preview'|'verify'|'diff';compare?:string}
type CheckProps={p:Desk;expected?:Version;initial?:File;jump?:(value:Selected)=>void}
export async function fingerprint(file:File,report:(pct:number)=>void,keep:()=>boolean){
  const {sha256}=await import('@noble/hashes/sha2.js')
  const hash=sha256.create(),step=2*1024*1024
  for(let offset=0;offset<file.size;offset+=step){
    if(!keep())return ''
    hash.update(new Uint8Array(await file.slice(offset,offset+step).arrayBuffer()))
    report(Math.min(100,Math.round(100*(offset+step)/file.size)))
  }
  return Array.from(hash.digest(),x=>x.toString(16).padStart(2,'0')).join('')
}
function VerifyStorage({v}:{v:Version}){
  const [verified,setVerified]=useState<{ok:boolean;sha256:string}>(),[error,setError]=useState(''),[busy,setBusy]=useState(false)
  async function check(){
    setBusy(true);setError('')
    try{setVerified(await request('/versions/'+v.id+'/verify'))}catch(e){setError(errMsg(e))}finally{setBusy(false)}
  }
  return <div className="nx-digest">
    <div className="nx-between"><b><Fingerprint size={16}/> V{v.version} 入库指纹 · SHA-256</b><Copy value={v.sha256}/></div>
    <div className="nx-hash">{v.sha256}</div>
    <div className="nx-between nx-wrap">
      {verified?<span className={verified.ok?'nx-status-ok':'nx-status-error'}>{verified.ok?<CircleCheck size={16}/>:<CircleAlert size={16}/>}
        {verified.ok?'库内原件与入库指纹一致':verified.sha256?'原件内容有变化，请检查备份':'原件缺失，请检查备份'}</span>:<span className="nx-small">重新读取库内原件，检查是否有变化。</span>}
      <Button icon={RefreshCw} size="sm" loading={busy} onClick={check}>核验库内原件</Button>
    </div>
    {error&&<div className="nx-error">{error}</div>}
  </div>
}
export function FileCheck({p,expected,initial,jump}:CheckProps){
  const [file,setFile]=useState<File|undefined>(initial),[sha,setSha]=useState(''),[error,setError]=useState(''),[pct,setPct]=useState(0)
  const map=useMemo(()=>fileIndex(p.state),[p.state])
  useEffect(()=>{
    setSha('');setPct(0);setError('')
    if(!file)return
    let live=true
    fingerprint(file,n=>live&&setPct(n),()=>live).then(h=>{if(live)setSha(h)}).catch(()=>{if(live)setError('无法读取这份文件，请检查文件是否可用后重新选择。')})
    return ()=>{live=false}
  },[file])
  const matches=sha?p.state.versions.filter(v=>v.sha256===sha):[]
  const ok=expected?expected.sha256===sha:matches.length>0
  const alt=matches.find(v=>v.document_id===expected?.document_id)
  const result=expected?(ok?'与 V'+expected.version+' 内容一致':'与 V'+expected.version+' 内容不一致'):ok?'找到了相同内容的文件':'授权范围内没有相同内容'
  const goTo=(v:Selected)=>jump?jump(v):p.openFile(v.id,v.mode,v.compare)
  return <div className="nx-stack">
    {expected&&<VerifyStorage key={expected.id} v={expected}/>}
    <Picker headline={file?'换一份文件核验':expected?'拖入要与 V'+expected.version+' 对照的文件':'拖入文件，或点击选择'} pick={files=>setFile(files[0])} icon={FileSearch} detail="在浏览器内计算指纹，文件内容不会上传。文件名可以不同。"/>
    {error&&<div className="nx-error">{error}</div>}
    {file&&!error&&<div className="nx-local-file">
      <div className="nx-row"><FileStamp name={file.name} size={36}/><div className="nx-grow"><b className="nx-ell" style={{display:'block'}}>{file.name}</b><div className="nx-small">{sizeText(file.size)} · 本机文件</div></div>
        {sha?<Copy value={sha} label="复制指纹"/>:<span className="nx-row nx-muted"><Spinner size={16}/>{pct}%</span>}</div>
      {sha?<div className="nx-hash">{sha}</div>:<progress value={pct} max={100}/>}
    </div>}
    {sha&&<div className={'nx-check-result '+(ok?'same':'other')} role="status">
      <div className="nx-row">{ok?<ShieldCheck size={24}/>:expected?<ShieldAlert size={24}/>:<FileQuestion size={24}/>}<b>{result}</b></div>
      <p>{ok?'SHA-256 指纹一致。审批、发件和签收状态请分别核对关联记录。':expected?alt?'文件对应这份文档的 V'+alt.version+'，可以继续查看两版的文字差异。':'改动内容、重新导出或格式转换都可能改变指纹，建议核对原件。':'请确认当前账号的授权范围，或查找其他版本。'}</p>
      {!ok&&expected&&alt&&<Button icon={GitCompareArrows} size="sm" onClick={()=>goTo({id:alt.id,mode:'diff',compare:expected.id})}>对比 V{expected.version} 和 V{alt.version}</Button>}
    </div>}
    {matches.length>0&&<div className="nx-stack" style={{gap:10}}>
      <h3>匹配到 {matches.length} 个版本</h3>
      {matches.map(v=>{
        const r=map.byDoc.get(v.document_id)
        if(!r)return null
        const sent=r.sent.filter(x=>x.version.id===v.id)
        return <div key={v.id} className="nx-match-card">
          <div className="nx-between"><b>V{v.version} · {v.name}</b>
            <div className="nx-row">{r.doc.archived&&<Badge>已归档</Badge>}{v.id===r.latest.id&&<Badge tone="blue">最新</Badge>}
              <button className="nx-link" onClick={()=>goTo({id:v.id,mode:'preview'})}>查看原件<ChevronRight size={14}/></button></div>
          </div>
          <div className="nx-muted">{r.customer?.name} · {map.ix.userName(v.user_id)} · {fullTime(v.created_at)}</div>
          {sent.map(({item})=><button className="nx-match-sent" key={item.id} onClick={()=>p.go('deliveries',item.id)}>
            <div><b>{item.mode==='local'?'本地演示发件':'已发件'} · {item.to_email}</b><br/>{fullTime(item.sent_at)} · {item.title}</div><ArrowRight size={16}/>
          </button>)}
          {!sent.length&&<div className="nx-small">未找到该版本的已发邮件。</div>}
          {v.id!==r.latest.id&&<button className="nx-link" onClick={()=>goTo({id:r.latest.id,mode:'diff',compare:v.id})}><GitCompareArrows size={15}/>与最新 V{r.latest.version} 对比</button>}
        </div>
      })}
    </div>}
  </div>
}
export function CheckDialog({p,initial,close}:{p:Desk;initial?:File;close:()=>void}){
  return <Modal title="核验手里的文件" subtitle="对照你有权查看的历史版本和发件留档" width={610} onClose={close}>
    <FileCheck p={p} initial={initial}/>
  </Modal>
}
