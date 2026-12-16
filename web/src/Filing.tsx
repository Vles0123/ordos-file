import {useEffect,useState} from 'react'
import {BadgeCheck,CopyCheck,FolderInput,Info} from 'lucide-react'
import {fingerprint} from './FileCheck'
import {Button,Spinner} from './ui'
import type {State,Target} from './types'
import {indexState} from './business/model'
import './filing.css'

type Scan={file:File;hash?:string;text?:string;failed?:boolean}
// Prefer the original over a guess. Only the current user's data ever participates.
export function useFiling(s:State,file?:File){
  const [result,set]=useState<Scan>()
  const [override,allow]=useState<File>()
  const canMatch=file&&s.versions.some(v=>v.size===file.size)
  useEffect(()=>{
    set(undefined);allow(undefined)
    if(!file)return
    let live=true
    async function check(f:File){
      const hash=canMatch?await fingerprint(f,()=>{},()=>live):''
      if(!live)return
      const duplicate=!!hash&&s.versions.some(v=>v.sha256===hash)
      const text=duplicate?'':await excerpt(f).catch(()=>'')
      if(live)set({file:f,hash,text:f.name.replace(/\.[^.]+$/,'')+'\n'+text})
    }
    check(file).catch(()=>{if(live)set({file,failed:true})})
    return ()=>{live=false}
  },[file,canMatch])
  const scan=file&&result?.file===file?result:undefined
  const matches=scan?.hash?s.versions.filter(v=>v.sha256===scan.hash):[]
  const pending=!!file&&!scan
  return {scan,matches,pending,blocked:pending||matches.length>0&&override!==file,allow:()=>allow(file)}
}
async function excerpt(f:File){
  if(/\.(txt|csv|md|tsv|log)$/i.test(f.name))return f.slice(0,96*1024).text()
  if(f.size>6*1024*1024)return ''
  if(/\.pdf$/i.test(f.name)){
    const [pdf,worker]=await Promise.all([import('pdfjs-dist'),import('pdfjs-dist/build/pdf.worker.min.mjs?url')])
    pdf.GlobalWorkerOptions.workerSrc=worker.default
    const task=pdf.getDocument({data:await f.arrayBuffer(),stopAtErrors:true,enableXfa:false,disableFontFace:true,maxImageSize:0,useSystemFonts:false})
    const timer=setTimeout(()=>void task.destroy().catch(()=>{}),3500)
    try{
      const d=await task.promise;let text=''
      for(let i=1;i<=Math.min(d.numPages,3)&&text.length<96000;i++){
        const content=await (await d.getPage(i)).getTextContent()
        text+=content.items.map(x=>'str' in x?x.str:'').join('')+'\n'
      }
      return text.slice(0,96000)
    }finally{clearTimeout(timer);await task.destroy().catch(()=>{})}
  }
  if(/\.docx$/i.test(f.name)){
    // Bound both compressed input and the XML, including files with incorrect ZIP headers.
    const {Unzip,UnzipInflate}=await import('fflate')
    let text='',bytes=0,done=false
    const z=new Unzip(item=>{
      if(item.name!=='word/document.xml'||done||(item.originalSize||0)>2_000_000)return
      item.ondata=(e,x,last)=>{
        if(e||bytes+x.length>2_000_000)throw new Error('无法快速预览')
        bytes+=x.length
        text+=decoder.decode(x,{stream:!last})
        if(last)done=true
      }
      item.start()
    })
    const decoder=new TextDecoder('utf-8',{fatal:true})
    z.register(UnzipInflate)
    const data=new Uint8Array(await f.arrayBuffer())
    for(let i=0;i<data.length&&!done;i+=2048)z.push(data.subarray(i,i+2048),i+2048>=data.length)
    return done?text.replace(/<\/w:p>/g,'\n').replace(/<[^>]{0,1024}>/g,'').slice(0,96000):''
  }
  return ''
}
type Suggestion={customer_id:string;opportunity_id:string;project_id:string;why:string}
function suggest(s:State,raw:string):Suggestion|'ambiguous'|undefined{
  const norm=(v:string)=>v.normalize('NFKC').toLowerCase().trim()
  const text=norm(raw),ix=indexState(s)
  const tokens=new Set(text.match(/[a-z0-9]+(?:[-_/.][a-z0-9]+)*/g)||[])
  const contracts=s.contracts.filter(c=>ix.contractOpen(c)&&norm(c.number).length>=5&&tokens.has(norm(c.number)))
  const projects=s.projects.filter(p=>ix.projectOpen(p.id)&&norm(p.title).length>=4&&text.includes(norm(p.title)))
  const clients=s.customers.filter(c=>!c.archived&&norm(c.name).length>=3&&text.includes(norm(c.name)))
  const involved=new Set([...clients.map(x=>x.id),...contracts.map(x=>x.customer_id),...projects.map(x=>x.customer_id)])
  if(involved.size>1||contracts.length>1||projects.length>1)return 'ambiguous'
  const c=contracts[0],p=projects[0]
  if(c&&p&&p.contract_id!==c.id)return 'ambiguous'
  if(c)return {customer_id:c.customer_id,opportunity_id:c.opportunity_id,project_id:ix.projectOpen(c.project_id)?c.project_id:'',why:'合同编号 '+c.number}
  if(p)return {customer_id:p.customer_id,opportunity_id:p.opportunity_id,project_id:p.id,why:'项目名称「'+p.title+'」'}
  if(clients.length)return {customer_id:clients[0].id,opportunity_id:'',project_id:'',why:'客户全称「'+clients[0].name+'」'}
}
export function FilingHint({s,check,to,apply,open,disabled}:{s:State;check:ReturnType<typeof useFiling>;to:Target;apply:(v:Suggestion)=>void;open:(id:string)=>void;disabled:boolean}){
  const {scan,pending,matches,blocked}=check
  if(pending)return <div className="nx-row nx-muted" role="status"><Spinner size={16}/>正在本机查重和识别归属…</div>
  if(!scan)return null
  const ix=indexState(s)
  if(matches.length)return <div className="nx-filing same" role="status">
    <b className="nx-row"><CopyCheck size={17}/>{matches.length===1?'已有一份内容相同的原件':'找到 '+matches.length+' 个相同版本'}</b>
    {matches.map(v=>{
      const d=ix.doc(v.document_id),sent=s.deliveries.some(x=>x.status==='sent'&&x.version_ids.includes(v.id))
      return <div className="nx-between nx-wrap" key={v.id}>
        <div className="nx-grow"><b>V{v.version}　{v.name}</b>
          <div>{ix.customerName(d?.customer_id||'')}{d?.project_id?' · '+ix.project(d.project_id)?.title:''}{sent?' · 有发件留档':''}{d?.archived?' · 已归档':''}</div></div>
        <Button variant="soft" size="sm" onClick={()=>open(v.id)} disabled={disabled}>打开原件</Button></div>})}
    {blocked?<button type="button" className="nx-link" onClick={check.allow} disabled={disabled}>仍要单独上传这份文件</button>:<span>将单独上传，原有文件保持不变。</span>}
  </div>
  const hint=suggest(s,scan.text||'')
  if(hint==='ambiguous')return <div className="nx-note"><Info size={16}/>识别到多个可能的归属，请核对后手动选择。</div>
  if(!hint)return <div className="nx-small">{scan.failed?'本机查重未完成，请检查原件后再上传。':'未找到明确的归属线索，请手动选择客户。'}</div>
  const pid=hint.project_id,oid=hint.opportunity_id
  const selected=to.customer_id===hint.customer_id&&(!pid||pid===to.project_id)&&(!oid||oid===to.opportunity_id)
  const conflict=to.customer_id&&to.customer_id!==hint.customer_id||pid&&to.project_id&&to.project_id!==pid||oid&&to.opportunity_id&&to.opportunity_id!==oid
  return <div className={'nx-filing '+(conflict?'same':'')} role="status">
    <b className="nx-row">{selected?<BadgeCheck size={17}/>:<FolderInput size={17}/>}{selected?'归属与文件线索一致':conflict?'文件线索与已选归属不同':'建议归到以下位置'}</b>
    <div>{ix.customerName(hint.customer_id)}{pid?'　/　'+ix.project(pid)?.title:oid?'　/　'+ix.opportunity(oid)?.title:''}</div>
    <div className="nx-between nx-wrap"><span>本机匹配到{hint.why}</span>{!selected&&<Button size="sm" variant="soft" disabled={disabled} onClick={()=>apply(hint)}>采用建议</Button>}</div>
  </div>
}

