import {createContext, useId, useState, type FormEvent, type ReactNode} from 'react'
import {AlertCircle, type LucideIcon} from 'lucide-react'
import {Button, Field, Modal} from '../ui'
import {textError} from './common'

type Data=Record<string,string>
export const AttachContext=createContext<(working:boolean)=>void>(()=>undefined)

export function Form({title,subtitle,close,submit,label='保存',icon,children,width=586,disabled=false,danger=false}: {
  title:string;subtitle?:ReactNode;close:()=>void;label?:string;icon?:LucideIcon;children:ReactNode
  submit:(data:Data)=>Promise<void>|void;width?:number;disabled?:boolean;danger?:boolean
}) {
  const [saving,setSaving]=useState(false)
  const [uploading,setUploading]=useState(false)
  const [error,setError]=useState('')
  const id=useId()
  const busy=saving||uploading
  const dismiss=()=>{if(!busy) close()}
  const save=async(ev:FormEvent<HTMLFormElement>)=>{
    ev.preventDefault()
    if(busy||disabled)return
    const pending=ev.currentTarget.querySelector<HTMLElement>('[data-attachment-pending]')
    if(pending) {
      pending.focus()
      setError('还有未添加的附件。请先添加或替换文件，也可清空文件选择。')
      return
    }
    const data:Data={}
    for(const [key,value] of new FormData(ev.currentTarget)){
      if(typeof value==='string')data[key]=value.trim()
    }
    setSaving(true)
    setError('')
    try{await submit(data)}
    catch(err){setError(textError(err))}
    finally{setSaving(false)}
  }
  return <Modal title={title} subtitle={subtitle} width={width} onClose={dismiss} className="biz-modal" footer={<>
    {error&&<div className="biz-form-error" role="alert"><AlertCircle size={16}/><span>{error}</span></div>}
    <Button disabled={busy} onClick={dismiss}>取消</Button>
    <Button type="submit" form={id} loading={saving} icon={icon} variant={danger?'danger':'primary'} disabled={busy||disabled}>{uploading?'上传中…':label}</Button>
  </>}>
    <form id={id} onSubmit={save} className="biz-form" onChange={()=>{if(error)setError('')}}
      onClick={e=>{if(error&&(e.target as HTMLElement).closest('button'))setError('')}}>
      <AttachContext.Provider value={setUploading}>
        <fieldset disabled={busy} className="biz-fields">{children}</fieldset>
      </AttachContext.Provider>
    </form>
  </Modal>
}

export function Pair({children}:{children:ReactNode}){return <div className="biz-pair">{children}</div>}
export function Input({label,name,initial,required=false,placeholder,type='text',hint,maxLength,max,min,autoFocus}: {
  label:string;name:string;initial?:string|number;required?:boolean;placeholder?:string
  type?:'text'|'tel'|'email'|'date'|'number';hint?:ReactNode;maxLength?:number;max?:string;min?:string;autoFocus?:boolean
}) {
  const id=useId()
  return <Field label={label} required={required} hint={hint}>
    <input id={id} name={name} className="control" type={type} placeholder={placeholder} defaultValue={initial}
      autoFocus={autoFocus} required={required} min={min} max={max} step={type==='number'?'0.01':undefined}
      maxLength={maxLength} pattern={type==='text'&&required?'.*\\S.*':undefined}
      title={type==='text'&&required?'请输入'+label:undefined}/>
  </Field>
}
export function Area({label,name,initial,placeholder,required=false,rows=3,maxLength,hint}: {
  label:string;name:string;initial?:string;placeholder?:string;required?:boolean;rows?:number;maxLength?:number;hint?:ReactNode
}) {
  const id=useId()
  return <Field label={label} required={required} hint={hint}>
    <textarea id={id} className="control" name={name} defaultValue={initial} required={required}
      placeholder={placeholder} rows={rows} maxLength={maxLength}/>
  </Field>
}
export function Amount({label='金额（元）',initial,allowZero=false}: {
  label?:string;initial?:number;allowZero?:boolean
}) {
  return <Input type="number" name="amount" label={label} required={!allowZero}
    min={allowZero?'0':'0.01'} placeholder="0.00" initial={initial}/>
}
export function Select<K extends string>({label,value,set,options,placeholder,required,disabled,hint}:{
  label:string;value:K;set:(value:K)=>void;options:Array<[K,string]>;placeholder?:string
  required?:boolean;disabled?:boolean;hint?:ReactNode
}) {
  const id=useId()
  return <Field label={label} required={required} hint={hint}>
    <select id={id} className="control" value={value} disabled={disabled} required={required} onChange={e=>set(e.target.value as K)}>
      {placeholder&&<option value="">{placeholder}</option>}
      {options.map(([v,text])=><option key={v} value={v}>{text}</option>)}
    </select>
  </Field>
}
export function options<T extends string>(labels:Record<T,string>):Array<[T,string]> {
  return Object.entries(labels) as Array<[T,string]>
}
export function requireAttachments(ids:string[]) {
  if(!ids.length)throw new Error('请先添加文件并选定版本')
}
