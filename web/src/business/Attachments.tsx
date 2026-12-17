import {useContext, useId, useRef, useState, type ChangeEvent, type DragEvent} from 'react'
import {AlertCircle, Check, Files, Paperclip, Plus, Upload, X} from 'lucide-react'
import type {Doc, Target} from '../types'
import {Button, sizeText} from '../ui'
import {matches, textError, when} from './common'
import {Area, AttachContext, Form} from './Form'
import {active, byLatest, type Biz} from './model'
import {Find} from './Records'
import {Notice, VersionReference} from './Views'

function check(file:File, max:number) {
  if (!file.size) throw new Error('文件“'+file.name+'”没有内容')
  if (file.size>max*1024*1024) throw new Error('文件“'+file.name+'”超出 '+max+' MB 限制')
}
function Drop({label,multiple,pick,hint}:{label:string;multiple:boolean;pick:(files:File[])=>void;hint?:string}) {
  const fileRef=useRef<HTMLInputElement>(null)
  const [over,setOver]=useState(false)
  function changed(e:ChangeEvent<HTMLInputElement>) {
    const files=Array.from(e.target.files||[])
    if(files.length) pick(files)
    e.target.value=''
  }
  function drag(e:DragEvent<HTMLButtonElement>) {
    e.preventDefault()
    setOver(e.type==='dragover')
    if(e.type==='drop'&&e.dataTransfer.files.length)pick(Array.from(e.dataTransfer.files))
  }
  return <>
    <input type="file" hidden ref={fileRef} aria-label={label} multiple={multiple} onChange={changed}/>
    <button type="button" className={'biz-drop'+(over?' over':'')} onClick={()=>fileRef.current?.click()}
      onDragOver={drag} onDragLeave={()=>setOver(false)} onDrop={drag}>
      <Upload size={17}/><span>{label}</span>{hint&&<small>{hint}</small>}
    </button>
  </>
}

export function Attachments({p,target,ids,set,single=false,required=false,label='附件',initialDocument,projectOnly}: {
  p:Biz;target:Target;ids:string[];set:(value:string[])=>void;single?:boolean;required?:boolean;label?:string;initialDocument?:string;projectOnly?:boolean
}) {
  const {ix}=p
  const busy=useContext(AttachContext)
  const [docId,setDocId]=useState('')
  const [version,setVersion]=useState('')
  const [filter,setFilter]=useState('')
  const [progress,setProgress]=useState('')
  const [failure,setFailure]=useState('')
  const [tab,setTab]=useState<'library'|'upload'>('library')
  const id=useId()
  const selectedDoc=(single&&ids[0]&&ix.version(ids[0])?.document_id)||initialDocument
  const customer=target.customer_id
  const closeness=(d:Doc)=>Number(!!target.project_id&&d.project_id===target.project_id)*2+
    Number(!!target.opportunity_id&&d.opportunity_id===target.opportunity_id)
  const docs=customer?ix.documents(customer).filter(d=>active(d)&&(!projectOnly||d.project_id===target.project_id))
    .sort((a,b)=>closeness(b)-closeness(a)||byLatest(a,b)):[]
  const results=docs.filter(d=>matches(filter,d.name,ix.version(d.latest_version_id)?.name))
  const selected=docs.find(x=>x.id===docId)
  const existing=single?ix.doc(selectedDoc||''):undefined
  const library=docs.length>0&&tab==='library'
  const pending=library&&!!version&&!ids.includes(version)
  function addVersion(){
    if(!selected||!version)return
    // Follow-ups can intentionally reference multiple revisions of the same document.
    const kept=single?[]:ids
    set([...kept,version])
    setDocId('');setVersion('');setFilter('');setFailure('')
  }
  async function upload(files:File[]){
    if(progress||!customer)return
    if(single&&files.length>1){setFailure('此处只能选择一个文件');return}
    const uploaded:string[]=[]
    busy(true)
    setFailure('')
    try{
      files.forEach(file=>check(file,p.state.config.max_file_mb))
      const dest=existing&&!existing.archived?
        {customer_id:customer,document_id:existing.id,opportunity_id:existing.opportunity_id||undefined,project_id:existing.project_id||undefined}
        :target
      for(const [i,file] of files.entries()) {
        const report=(n:number)=>setProgress('正在上传 '+(i+1)+' / '+files.length+' · '+Math.round(n)+'%')
        report(0)
        const result=await p.upload(file,dest,report)
        uploaded.push(result.version_id)
      }
    }catch(err){setFailure(textError(err))}
    finally{
      if(uploaded.length){
        set(single?uploaded:[...new Set([...ids,...uploaded])])
        try{await p.refresh()}catch{setFailure('文件已上传，未能刷新版本信息。请稍后重新打开。')}
      }
      setProgress('');busy(false)
    }
  }
  if(!customer)return <Notice>选定关联业务后可添加{label}。</Notice>
  return <div className="nx-field" role="group" aria-label={label}>
    <span className="nx-field-label">{label}{required&&<b> *</b>}</span>
    <div className="biz-picker">
      {!!ids.length&&<div className="biz-files">
        {ids.map(v=><VersionReference key={v} id={v} p={p} remove={()=>set(ids.filter(i=>i!==v))} compact/>)}
      </div>}
      <div className="biz-picker-tabs">
        {docs.length>0&&<button type="button" aria-pressed={library} onClick={()=>setTab('library')}>
          <Files size={14}/>从文件库选择
        </button>}
        <button type="button" aria-pressed={!library} onClick={()=>setTab('upload')}>
          <Upload size={14}/>{existing&&!existing.archived?'上传新版本':'上传新文件'}
        </button>
      </div>
      {library?<div className="biz-picker-library">
        {docs.length>6&&<Find label="搜索此客户的文件" value={filter} setValue={q=>{setFilter(q);setDocId('');setVersion('')}}/>}
        <div className="biz-select-attachment">
          <select id={id} className="control" value={docId} aria-label="选择关联文件" onChange={e=>{
            const id=e.target.value
            setDocId(id)
            setVersion(ix.doc(id)?.latest_version_id||'')
          }}>
            <option value="">{results.length?'选择文件（'+results.length+'）':'没有匹配文件'}</option>
            {results.map(d=><option key={d.id} value={d.id}>
              {[d.name,d.project_id?ix.project(d.project_id)?.title:ix.opportunity(d.opportunity_id)?.title,when(d.updated_at)].filter(Boolean).join(' · ')}
            </option>)}
          </select>
          <select className="control" value={version} aria-label="文件版本" disabled={!docId} onChange={e=>setVersion(e.target.value)}>
            {!selected&&<option value="">选择版本</option>}
            {ix.versions(docId).map(v=><option key={v.id} value={v.id}>
              V{v.version}{selected?.latest_version_id===v.id?'（最新）':''} · {when(v.created_at)}
            </option>)}
          </select>
          <Button variant={pending?'primary':'soft'} icon={ids.includes(version)?Check:Plus} disabled={!version||ids.includes(version)} data-attachment-pending={pending?'yes':undefined} onClick={addVersion}>
            {ids.includes(version)?'已选':single&&ids.length?'替换':'添加'}
          </Button>
        </div>
        <span className="biz-small">{pending?'点击右侧按钮固定所选版本。':'添加后固定版本。新版本上传时，已选附件保持不变。'}</span>
      </div>:<>
        <Drop label={progress||'点击选择或拖放文件'} multiple={!single} pick={upload} hint={'单个文件 ≤ '+p.state.config.max_file_mb+' MB'}/>
        <span className="biz-small">
          {existing&&!existing.archived?'追加至“'+existing.name+'”的版本历史。':''}
          上传后立即存入文件库，取消本次编辑仍会保留。
        </span>
      </>}
      {failure&&<div className="biz-form-error" role="alert"><AlertCircle size={16}/>{failure}</div>}
    </div>
  </div>
}

export function UploadForm({p,target,close}:{p:Biz;target:Target;close:()=>void}) {
  const [files,setFiles]=useState<File[]>([])
  const [issue,setIssue]=useState('')
  const [progress,setProgress]=useState('')
  const max=p.state.config.max_file_mb
  const doc=target.document_id?p.ix.doc(target.document_id):undefined
  function pick(list:File[]){
    setIssue('')
    try{
      if(doc&&list.length>1)throw new Error('每次仅可为此文件追加一个版本')
      list.forEach(f=>check(f,max))
      setFiles(doc?list:[...files,...list])
    }catch(err){setIssue(textError(err))}
  }
  return <Form title={doc?'上传新版本':'上传文件'} subtitle={doc?.name||p.ix.project(target.project_id||'')?.title||p.ix.opportunity(target.opportunity_id||'')?.title||p.ix.customerName(target.customer_id||'')}
    disabled={!files.length} label={progress||'确认上传'} close={close} icon={Upload} submit={async data=>{
      let count=0
      try {
        for(const file of files){
          await p.upload(file,{...target,note:data.note},n=>setProgress((count+1)+' / '+files.length+' · '+Math.round(n)+'%'))
          count++
        }
      } finally{
        setProgress('')
        if(count){setFiles(files.slice(count));await p.refresh()}
      }
      p.done(doc?'新版本已保存，原始版本继续保留':'已上传 '+count+' 个文件')
    }}>
    <Drop label={doc?'选择新版本':'点击选择或拖放文件'} multiple={!doc} pick={pick} hint={'单个文件 ≤ '+max+' MB'}/>
    {issue&&<Notice tone="red">{issue}</Notice>}
    {!!files.length&&<div className="biz-files">{files.map((f,i)=>
      <div key={i} className="biz-version-ref"><Paperclip size={15}/><span className="biz-ellip">{f.name}</span>
        <small>{sizeText(f.size)}</small><button type="button" className="biz-text-link" aria-label={'移除 '+f.name}
          onClick={()=>setFiles(files.filter((_,idx)=>idx!==i))}><X size={14}/></button>
      </div>)}</div>}
    <Area name="note" label="版本说明" placeholder={doc?'记录本次更改，便于同事比对':'可填写文件用途或来源'} rows={2}/>
    {doc&&<Notice tone="blue">关联业务和已发送邮件保留原来选定的版本。</Notice>}
  </Form>
}
