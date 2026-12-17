import {useState} from 'react'
import {Check,Info,Tags} from 'lucide-react'
import {Button,Field,Modal,errMsg} from '../ui'
import type {AppProps,Project,Version} from '../types'
export function Classify({p,project,v,close}:{p:AppProps;project?:Project;v?:Version;close:()=>void}){
  const s=p.state
  const previous=s.classifications.find(x=>v?x.version_id===v.id:x.project_id===project?.id)
  const [line,setLine]=useState(previous?.line||''),[material,setMaterial]=useState(previous?.material||'')
  const [date,setDate]=useState(previous?.occurred_on||''),[busy,wait]=useState(false),[error,fail]=useState('')
  async function submit(){
    wait(true);fail('')
    try{
      await p.post('/classify/'+(v?'versions/'+v.id:'projects/'+project?.id),{line,material,occurred_on:date})
      p.toast('已更新业务标注');close()
    }catch(e){fail(errMsg(e));wait(false)}
  }
  return <Modal title={v?'标注文件版本':'设置项目业务类型'} subtitle={v?v.name+' · V'+v.version:project?.title} width={480} onClose={()=>!busy&&close()}
    footer={<><Button onClick={close} disabled={busy}>取消</Button><Button loading={busy} icon={Check} variant="primary" onClick={submit}>保存标注</Button></>}>
    <div className="nx-stack">
      <Field label="业务类型"><select aria-label="业务类型" className="control" value={line} onChange={e=>setLine(e.target.value)}>
        <option value="">{v?'跟随项目或自动识别':'根据项目名称识别'}</option>{s.lines.map(x=><option key={x}>{x}</option>)}</select></Field>
      {v&&<><Field label="资料类别"><select aria-label="资料类别" className="control" value={material} onChange={e=>setMaterial(e.target.value)}>
        <option value="">根据业务凭证识别</option>{s.materials.map(x=><option key={x}>{x}</option>)}</select></Field>
        <Field label="业务日期" hint="补录旧资料可选实际发生日。原始入库时间保留。"><input type="date" className="control" value={date} onChange={e=>setDate(e.target.value)}/></Field></>}
      <div className="nx-note"><Info size={16}/>{v?'标注只作用于当前版本，文件内容、签约和发件记录保持不变。':'此项目的资料将采用该业务类型。手工标注的文件仍保留原分类。'}</div>
      {error&&<div className="nx-error">{error}</div>}
    </div>
  </Modal>
}
