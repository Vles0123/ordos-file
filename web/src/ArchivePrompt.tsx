import {useState,type FormEvent} from 'react'
import {Archive,ArchiveRestore,Info} from 'lucide-react'
import {Button,Field,Modal,errMsg} from './ui'
import type {Desk} from './App'
export type ArchiveTarget={entity:string;id:string;name:string;archived:boolean}
export default function ArchivePrompt({p,target,close}:{p:Desk;target:ArchiveTarget;close:()=>void}){
  const [reason,setReason]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState('')
  const label=target.archived?'恢复':'归档'
  async function send(e:FormEvent){
    e.preventDefault()
    if(!reason.trim()||busy)return
    setBusy(true);setError('')
    try{
      await p.post('/archive',{entity:target.entity,id:target.id,archived:!target.archived,reason:reason.trim()})
      p.toast('已'+label+'记录');close()
    }catch(e){setError(errMsg(e));setBusy(false)}
  }
  return <Modal title={label+'记录'} subtitle={target.name} onClose={()=>{if(!busy)close()}} footer={<><Button disabled={busy} onClick={close}>取消</Button><Button type="submit" form="nx-archive-form" variant="primary" icon={target.archived?ArchiveRestore:Archive} disabled={!reason.trim()} loading={busy}>确认{label}</Button></>}>
    <form id="nx-archive-form" onSubmit={send} className="nx-stack">
      <div className="nx-note"><Info size={16}/>{target.archived?'恢复后记录将在对应的业务列表中重新显示。若上级已归档，请先恢复上级记录。':'归档会从日常列表移出记录，原件和关联关系仍然保留，可从归档箱恢复。'}</div>
      <Field label={label+'原因'} required><textarea className="control" value={reason} onChange={e=>setReason(e.target.value)} maxLength={300} required rows={3} placeholder="请填写原因，操作将写入审计日志"/></Field>
      {error&&<div className="nx-error">{error}</div>}
    </form>
  </Modal>
}
