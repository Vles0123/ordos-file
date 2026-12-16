import {useState} from 'react'
import {ShieldCheck,ShieldAlert,MailCheck,ChevronRight} from 'lucide-react'
import {Button,errMsg} from './ui'
import {request} from './api'

type Proof={ok:boolean;eml_ok:boolean;headers_ok:boolean;attachments:{version_id:string;name:string;sha256:string;ok:boolean}[]}
export function MailProof({id}:{id:string}){
  const [status,setStatus]=useState<Proof>(),[busy,setBusy]=useState(false),[failure,setFailure]=useState('')
  async function validate(){
    setBusy(true);setFailure('');setStatus(undefined)
    try{setStatus(await request<Proof>('/deliveries/'+id+'/verify'))}
    catch(e){setFailure(errMsg(e))}finally{setBusy(false)}
  }
  return <div className="nx-proof">
    <div className="nx-wrap"><Button size="sm" loading={busy} variant="soft" icon={ShieldCheck} onClick={validate}>{status?'重新核验':'核验留档邮件'}</Button>
      {status?<b className={status.ok?'nx-status-ok':'nx-status-error'}>{status.ok?<ShieldCheck size={16}/>:<ShieldAlert size={16}/>}{status.ok?'邮件、收发信息与附件指纹一致':'核验未通过，请检查留档'}</b>:<span className="nx-small">读取 EML 逐份比对附件</span>}</div>
    {failure&&<div className="nx-error">{failure}</div>}
    {status&&<details open={!status.ok}><summary>核验明细 · {status.attachments.length} 份附件</summary>
      <div className="nx-small">邮件指纹{status.eml_ok?'一致':'异常'} · 邮件头{status.headers_ok?'一致':'异常'} · 不代表客户已签收</div>
      {status.attachments.map((a,i)=><div key={i}><b>{a.name} · {a.ok?'通过':'不一致'}</b><div className="nx-hash">{a.sha256||'无法读取'}</div></div>)}
    </details>}
  </div>
}
export default MailProof
