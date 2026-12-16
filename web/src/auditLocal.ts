import type {Audit} from './types'

export type Exported={format:'nexus.audit.v1';ok:boolean;algorithm:'SHA-256';head:string;count:number;events:Audit[]}
export type Verdict={ok:boolean;text:string;head?:string;count?:number;at?:number}
export function asReport(newest:Audit[]):Exported{
  return {format:'nexus.audit.v1',algorithm:'SHA-256',head:newest[0]?.hash||'',ok:true,count:newest.length,events:[...newest].reverse().map(x=>({...x}))}
}
export async function localVerify(source:unknown,anchor=''):Promise<Verdict>{
  const {sha256}=await import('@noble/hashes/sha2.js')
  const report=source as Exported
  if(!report||report.format!=='nexus.audit.v1'||report.algorithm!=='SHA-256'||!Array.isArray(report.events))return {ok:false,text:'请选择脉络导出的审计 JSON。'}
  if(!report.events.length||report.count!==report.events.length)return {ok:false,text:'事件数与清单不一致。'}
  const ref=anchor.trim().toLowerCase()
  if(ref&&!/^[a-f0-9]{64}$/.test(ref))return {ok:false,text:'历史摘要需为 64 位十六进制文本。'}
  const keys=['action','created_at','detail','entity','entity_id','id','prev_hash','user_id']
  const seen=new Set<string>(),enc=new TextEncoder()
  let prior='0'.repeat(64),found=false
  for(const [i,event] of report.events.entries()){
    const fail=(msg:string)=>({ok:false,text:'第 '+(i+1)+' 条记录'+msg,at:i+1})
    if(!event||Object.keys(event).length!==keys.length+1||keys.some(key=>typeof event[key as keyof Audit]!=='string'))return fail('字段缺失或被更改。')
    if(!event.id||seen.has(event.id)||prior!==event.prev_hash)return fail('的顺序或前一条摘要不符。')
    seen.add(event.id)
    const row=Object.fromEntries(keys.map(key=>[key,event[key as keyof Audit]]))
    prior=Array.from(sha256(enc.encode(JSON.stringify(row))),x=>x.toString(16).padStart(2,'0')).join('')
    if(event.hash!==prior)return fail('重新计算的摘要与原值不同，请核对内容。')
    if(prior===ref)found=true
    if(i%500===499)await new Promise(resolve=>setTimeout(resolve,0))
  }
  if(prior!==report.head||report.ok!==true)return {ok:false,text:'末尾摘要或导出时的校验状态异常。'}
  if(ref&&!found)return {ok:false,text:'链中未找到独立保管的历史摘要，请核对导出时间或历史是否被替换。'}
  return {ok:true,count:report.count,head:prior,text:report.count+' 条记录在浏览器内重算通过。'+(ref?'已匹配独立保管的历史摘要。':'本次未核对独立保管的历史摘要。')}
}
