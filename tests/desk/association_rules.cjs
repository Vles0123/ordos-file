'use strict'
const assert = require('node:assert/strict')
const path = require('node:path')
const web = path.join(__dirname, '../../web')
const {buildSync} = require(require.resolve('esbuild', {paths:[web]}))
const bundle = buildSync({
  entryPoints:[path.join(web,'src/affinity.ts')], bundle:true, format:'cjs', platform:'node', write:false,
})
const loaded={exports:{}}
Function('module','exports',bundle.outputFiles[0].text)(loaded,loaded.exports)
const {associations,relationType,strength}=loaded.exports
const client='customer1'
const project=(id,title,number)=>({id,customer_id:client,title,contract_id:'co-'+id,number,opportunity_id:'opp-'+id})
const a=project('a','北牧牧业冬储羊草','YC-2025-018'), b=project('b','北牧春季草料交付','YC-2025-019')
const hidden=project('c','未获授权的项目','YC-2025-020')
const foreign={...project('e','异客户的项目','YC-2025-021'),customer_id:'customer2'}
const v2={id:'v2',version:2,document_id:'doc',name:'清单.pdf',note:'',summary:'',engine:'text'}
const v3={...v2,id:'v3',version:3}
const invoice={id:'inv',project_id:'b',kind:'invoice',number:'FP-0128',customer_id:client,archived:false}
function check(name,fn){fn();console.log('PASS',name)}
function result({assigned='',note='',summary='',engine='text',name='清单.pdf',version=3,opp=[],closed=[],docs={},reviews={},tasks={},visible=true,opparch=false,wrong=false}={}){
 const live={...v3,name,note,summary,engine}
 const projects=[a,b,foreign]
 const map={
   ix:{
     customer:id=>visible&&id===client?{id,name:'北牧牧业'}:null,
     projects:()=>projects,projectOpen:id=>!closed.includes(id),
     contract:id=>{const p=projects.find(p=>p.contract_id===id);return p&&{id,project_id:p.id,customer_id:p.customer_id,number:p.number}},
     opportunity:id=>({id,title:'去冬报价',customer_id:client,archived:opparch}),
   },
   entries:id=>docs[id]||[],deliveries:()=>[],followups:()=>[],contracts:()=>[],
   reviews:id=>reviews[id]||[],taskProofs:id=>tasks[id]||[],
 }
 const record={doc:{id:'doc',project_id:assigned,customer_id:client},versions:[live,v2],projectIds:assigned?[assigned]:[],opportunityIds:opp}
 const before=JSON.stringify([record,docs,projects])
 const rows=associations(map,record,wrong?{...v2,document_id:'other'}:version===2?v2:live)
 assert.equal(JSON.stringify([record,docs,projects]),before)
 return rows
}
check('同客户及客户简称无法证明归属',()=>assert.deepEqual(result({note:'北牧牧业'}),[]))
check('退回依据和补件逐版本展示，客户不匹配的凭证不纳入',()=>{
 const review={id:'back',customer_id:client,project_id:'a',outcome:'returned',date:'2026-12-01',contact:'李工'}
 const proof={id:'evidence',customer_id:client,project_id:'a',kind:'supplement',title:'设备台账'}
 const input={assigned:'a',reviews:{v2:[review,{...review,id:'bad',customer_id:'other'}]},tasks:{v3:[proof]}}
 const latest=result(input)[0],old=result({...input,version:2})[0]
 assert.equal(latest.facts.length,2)
 assert.equal(latest.why,'V3 · 补件凭证')
 assert.equal(old.why,'V2 · 退回凭证')
 assert.equal(latest.other,'V2')
 assert.equal(latest.facts.find(row=>row.ref==='back').version.id,'v2')
})
check('相似编号不命中，包括上级编号、后缀、前缀和拼接',()=>{
 for(const note of ['YC-2025-0189','A-YC-2025-018','YC-2025-018-2','1YC-2025-018','YC-2025-018_test'])assert.deepEqual(result({note}),[])
})
check('全角编号和完整项目名称只列待核对，说明命中位置',()=>{
 for(const [field,raw,label] of [['name','ＹＣ－２０２５－０１８.pdf','文件名'],['note','合同 yc-2025-018，第二批','版本说明'],['summary','对应北牧牧业冬储羊草合同','原文摘录']]){
   const rows=result({[field]:raw});assert.equal(rows.length,1);const x=rows[0];assert.equal(strength(x),'中关联');assert.equal(x.project.id,'a');assert.equal(relationType(x),'待核对');assert(x.why.includes(label))
 }
})
check('模型摘要不能创建匹配',()=>{
 for(const engine of ['ollama:qwen','cloud:example','LLM'])assert.deepEqual(result({summary:a.number,engine}),[])
})
check('商机仅为弱提示，归档商机不推断',()=>{
 const opp=[a.opportunity_id];const [x]=result({opp});assert.equal(strength(x),'弱关联');assert.equal(relationType(x),'待核对')
 assert.deepEqual(result({opp,opparch:true}),[])
})
check('V3 不继承 V2 的发票引用，点击凭证可定位原版',()=>{
 const docs={v2:[invoice]};const [old]=result({docs,version:2}),[now]=result({docs})
 assert.equal(strength(old),'强关联');assert.equal(strength(now),'中关联');assert.equal(relationType(now),'凭证引用')
 assert.equal(now.other,'V2');assert.equal(now.facts[0].version.id,'v2');assert.equal(now.facts[0].ref,invoice.id);assert.equal(now.facts[0].label,'开票凭证 FP-0128')
})
check('多个项目可同时展示，明确归属排在其他引用前',()=>{
 const rows=result({assigned:a.id,docs:{v3:[invoice]}})
 assert.deepEqual(rows.map(r=>[r.project.id,relationType(r),strength(r)]),[['a','已归属','强关联'],['b','凭证引用','强关联']])
 assert.deepEqual(result({assigned:a.id,note:b.number}).map(relationType),['已归属','待核对'])
})
check('无权限、错误版本、跨客户和归档候选均不可推断',()=>{
 for(const args of [{note:a.number,visible:false},{name:hidden.number},{note:a.number,closed:[a.id]},{note:foreign.number},{assigned:a.id,wrong:true},{docs:{v3:[{...invoice,customer_id:'other'}]}}])assert.deepEqual(result(args),[])
 const [archived]=result({assigned:a.id,closed:[a.id]});assert.equal(archived.usable,false)
})
