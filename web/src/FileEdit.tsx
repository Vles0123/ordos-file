import {useState,type FormEvent} from 'react'
import {ArrowUp, BadgeCheck, Check, FilePlus, Info, Send, UploadCloud, X} from 'lucide-react'
import type {Desk} from './App'
import {Avatar,Badge,Button,Field,Modal,errMsg,sizeText} from './ui'
import {FileStamp,Picker} from './FileBits'
import type {Target,Version} from './types'
import {active,byName,indexState} from './business/model'
import {FilingHint,useFiling} from './Filing'
import {roleLabels} from './business/labels'
type Queued={file:File;progress:number;versionId?:string;error?:string}

export function UploadDialog({p,target,close}:{p:Desk;target:Target;close:()=>void}){
  const s=p.state,ix=indexState(s),doc=target.document_id?ix.doc(target.document_id):undefined
  const locked=Boolean(doc)
  const [items,setItems]=useState<Queued[]>([]),[error,setError]=useState(''),[busy,setBusy]=useState(false)
  const [customer,setCustomer]=useState(doc?.customer_id||target.customer_id||ix.project(target.project_id||'')?.customer_id||ix.opportunity(target.opportunity_id||'')?.customer_id||'')
  const [oid,setOid]=useState(doc?.opportunity_id||target.opportunity_id||ix.project(target.project_id||'')?.opportunity_id||'')
  const [mark,setMark]=useState({line:'',material:'',occurred_on:''})
  const [pid,setPid]=useState(doc?.project_id||target.project_id||''),[note,setNote]=useState(target.note||'')
  const customers=s.customers.filter(active).sort(byName)
  const projects=ix.projects(customer).filter(x=>ix.projectOpen(x.id)&&(!oid||x.opportunity_id===oid))
  const opportunities=ix.opportunities(customer).filter(active)
  const latest=doc&&ix.version(doc.latest_version_id)
  const partial=items.some(x=>x.versionId)
  const check=useFiling(s,!locked&&!partial&&items.length===1?items[0].file:undefined)
  const remaining=items.filter(x=>!x.versionId)
  const leave=()=>{if(!busy)close()}
  function choose(files:File[]){
    setError('')
    if(files.some(f=>f.size===0||f.size>s.config.max_file_mb*1024*1024)){setError('请检查文件，单份大小须在 1 B 到 '+sizeText(s.config.max_file_mb*1024*1024)+' 之间');return}
    const list=locked?[]:[...items]
    for(const file of files)if(!list.some(item=>item.file.name===file.name&&item.file.size===file.size&&item.file.lastModified===file.lastModified))
      list.push({file,progress:0})
    if(list.length>30){setError('单次最多选择 30 份文件');return}
    setItems(list)
  }
  function update(file:File,patch:Partial<Queued>){setItems(prev=>prev.map(x=>x.file===file?{...x,...patch}:x))}
  async function submit(e:FormEvent){
    e.preventDefault();if(busy||check.blocked)return
    if(!remaining.length){if(partial)close();else setError('请选择文件');return}
    if(!customer){setError('请先选择关联客户');return}
    setBusy(true);setError('')
    let id='',failures=0
    for(const {file} of remaining){
      try{
        update(file,{progress:0,error:undefined})
        const res=await p.upload(file,locked?{document_id:doc!.id,customer_id:customer,note,...mark}:{customer_id:customer,project_id:pid,opportunity_id:oid,note,...mark},n=>update(file,{progress:n}))
        id=res.version_id;update(file,{versionId:id,progress:100})
      }catch(e){failures++;update(file,{error:errMsg(e)})}
    }
    try{await p.refresh()}catch{p.toast('请主动刷新确认文件状态','info')}
    setBusy(false)
    if(failures){setError(failures+' 份上传失败。已完成的文件不会重复上传。');return}
    close();p.toast(locked?'新版本已保存，旧版仍可回溯':'已上传 '+items.length+' 份文件')
    if(id&&items.length===1)p.openFile(id)
  }
  return <Modal title={locked?'上传新版本':'上传文件'} subtitle={locked?doc?.name+' · 当前 V'+latest?.version:'一份原件可以从客户、商机、项目和年度查到。'} width={560} onClose={leave}
      footer={<><Button onClick={leave} disabled={busy}>关闭</Button><Button type="submit" form="nx-upload" disabled={check.blocked} variant="primary" loading={busy} icon={UploadCloud}>{busy?'上传中':partial?'重试剩余文件':locked?'保存新版本':'上传'+(items.length?' '+items.length+' 份':'')}</Button></>}>
    <form id="nx-upload" className="nx-stack" onSubmit={submit}>
      <Picker pick={choose} multiple={!locked} disabled={busy} detail={(locked?'选择一个新版本':'单份可查重、建议归属，也可多选')+' · 单份不超过 '+sizeText(s.config.max_file_mb*1024*1024)}/>
      <FilingHint check={check} s={s} disabled={busy||partial} to={{customer_id:customer,opportunity_id:oid,project_id:pid}} open={id=>{close();p.openFile(id)}} apply={v=>{setCustomer(v.customer_id);setOid(v.opportunity_id);setPid(v.project_id);setError('')}}/>
      {locked?<div className="nx-note"><Info size={16}/><span>{ix.customerName(customer)} · 新版本不会替换已经审批、签约或发出的附件。</span></div>:<>
        <Field required label="关联客户"><select className="control" required disabled={busy||partial} value={customer} onChange={e=>{setCustomer(e.target.value);setPid('');setOid('')}}>
          <option value="">请选择客户或竞争对手</option>{customers.map(c=><option key={c.id} value={c.id}>{c.kind==='competitor'?'[竞品] ':''}{c.name}</option>)}</select></Field>
        {!customers.length&&<Button variant="soft" icon={FilePlus} onClick={()=>p.go('customers','','new')}>新建客户</Button>}
        <div className="nx-two">
          <Field label="关联商机"><select className="control" disabled={busy||partial||!customer} value={oid} onChange={e=>{setOid(e.target.value);setPid('')}}>
            <option value="">不指定</option>{opportunities.map(o=><option value={o.id} key={o.id}>{o.title}</option>)}</select></Field>
          <Field label="关联项目"><select className="control" disabled={busy||partial||!customer} value={pid} onChange={e=>{setPid(e.target.value);if(e.target.value)setOid(ix.project(e.target.value)?.opportunity_id||'')}}>
            <option value="">不指定</option>{projects.map(o=><option value={o.id} key={o.id}>{o.title}</option>)}</select></Field>
        </div></>}
      <details className="rs-extra"><summary>业务日期与分类 · 选填</summary>
        <div className="rs-mark-form"><Field label="业务日期"><input type="date" className="control" value={mark.occurred_on} onChange={e=>setMark({...mark,occurred_on:e.target.value})}/></Field>
        <Field label="业务类型"><select aria-label="业务类型" className="control" value={mark.line} onChange={e=>setMark({...mark,line:e.target.value})}><option value="">跟随项目</option>{s.lines.map(x=><option key={x}>{x}</option>)}</select></Field>
        <Field label="资料类别"><select aria-label="资料类别" className="control" value={mark.material} onChange={e=>setMark({...mark,material:e.target.value})}><option value="">自动识别</option>{s.materials.map(x=><option key={x}>{x}</option>)}</select></Field></div>
      </details>
      {items.length>0&&<div className="nx-queued">{items.map(({file,progress,error,versionId},i)=><div className="nx-row" key={i}>
        <FileStamp name={file.name} size={33}/><div className="nx-grow"><div className="nx-ell">{file.name}</div>
        {error?<small className="nx-field-error">{error}</small>:busy&&!versionId?<progress value={progress} max={100}/>:<small className="nx-small">{sizeText(file.size)}</small>}</div>
        {versionId?<Badge tone="green">已保存</Badge>:busy?<span className="nx-small">{progress}%</span>:
        <Button icon={X} variant="ghost" size="sm" aria-label="移除文件" onClick={()=>setItems(old=>old.filter((_,n)=>i!==n))}/>}</div>)}</div>}
      <Field label="版本说明"><textarea className="control" rows={2} disabled={busy||partial} value={note} maxLength={500} placeholder={locked?'这次修改了什么？':'可选，记录来源或用途'} onChange={e=>setNote(e.target.value)}/></Field>
      {error&&<div className="nx-error" role="alert">{error}</div>}
    </form>
  </Modal>
}

export function ShareForm({p,v,done}:{p:Desk;v:Version;done:()=>void}){
  const {state:s}=p,ix=indexState(s),doc=ix.doc(v.document_id),customer=doc&&ix.customer(doc.customer_id)
  const [uid,setUid]=useState(''),[msg,setMsg]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState('')
  const [sent,setSent]=useState('')
  const users=s.users.filter(u=>u.id!==s.user.id)
  async function submit(e:FormEvent){
    e.preventDefault();if(!uid||busy)return
    setBusy(true);setError('')
    try{await p.post('/shares',{version_id:v.id,user_id:uid,message:msg});setSent(uid)}
    catch(e){setError(errMsg(e))}finally{setBusy(false)}
  }
  if(sent)return <div className="nx-stack"><div className="nx-note success"><BadgeCheck size={17}/>已将 V{v.version} 发送给 {ix.userName(sent)}，可在内部传阅查看阅读状态。</div>
    <div className="nx-wrap"><Button variant="primary" onClick={()=>p.go('shares','','sent')}>查看发件箱</Button><Button onClick={done}>返回文件</Button></div></div>
  return <form className="nx-stack" onSubmit={submit}>
    <div className="nx-note"><Info size={16}/>仅发送当前 V{v.version} 的站内引用。收件人须已有此客户的权限，传阅不会扩大授权。</div>
    <div className="nx-stack" style={{gap:9}}><h3>选择同事</h3>
      {users.map(u=>{
        const allowed=u.role!=='sales'||customer?.owner_id===u.id||customer?.grant_ids.includes(u.id)
        return <button type="button" key={u.id} disabled={!allowed} className={'nx-share-person '+(uid===u.id?'active':'')} onClick={()=>setUid(u.id)}>
          <Avatar name={u.name}/><b>{u.name}</b><span className="nx-small nx-grow">{roleLabels[u.role]}</span>{!allowed?<Badge>未授权</Badge>:uid===u.id?<Check size={17}/>:null}
        </button>
      })}
    </div>
    <Field label="留言"><textarea className="control" placeholder="请核对这一版的数量和金额" rows={3} maxLength={500} value={msg} onChange={e=>setMsg(e.target.value)}/></Field>
    {error&&<div className="nx-error">{error}</div>}
    <div className="nx-wrap"><Button variant="primary" icon={Send} type="submit" disabled={!uid} loading={busy}>发送 V{v.version}</Button>{ix.isBoss&&customer&&<Button onClick={()=>p.go('customers',customer.id)}>查看客户授权</Button>}</div>
  </form>
}
