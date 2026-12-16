'use strict'
// Verify suggestions using the production picker. No direct upload requests here.
const fs=require('node:fs/promises')
const path=require('node:path')
const {active,assert,button,close,get,main,modal,passed,picker,sha,snap,text,tmp,writes}=require('./harness.cjs')
const number='YC-2025-018'
const project='北牧牧业冬储羊草'
const empty=['','','']
const selected=['c-beimu','o-beimu','p-beimu']
const submit='上传 1 份'
async function samples(f){
 const word=await fs.readFile(path.join(tmp,'sample.docx'))
 const pdf=await fs.readFile(path.join(tmp,'sample.pdf'))
 const changed=Buffer.concat([f.files[0],Buffer.from('\n')])
 assert.notEqual(sha(changed),f.v2.sha256)
 return [
   text('凭据一.txt','收货清点，请核对。\n合同编号 '+number+'\n到货情况见附表。'),
   {name:'凭据二.docx',mimeType:'application/vnd.openxmlformats-officedocument.wordprocessingml.document',buffer:word},
   {name:'凭据三.pdf',mimeType:'application/pdf',buffer:pdf},
   {name:'凭据四.pdf',mimeType:'application/pdf',buffer:changed},
 ]
}
const fields=d=>[d.getByLabel(/关联客户/),d.getByLabel('关联商机'),d.getByLabel('关联项目')]
const values=d=>Promise.all(fields(d).map(field=>field.inputValue()))
async function start(p,file) {
 await button(main(p),'上传文件').click()
 const d=modal(p)
 await d.waitFor()
 assert.deepEqual(await values(d),empty)
 assert(!file.name.includes(number)&&!file.name.includes('北牧'))
 await picker(d).setInputFiles(file)
 return d
}
async function localOnly(p,run){
 active(p)
 const before=await get(p)
 const requests=[]
 const watch=req=>{
   const url=new URL(req.url())
   if(url.pathname.startsWith('/api/')&&url.pathname!=='/api/state')
     requests.push(url.pathname)
 }
 const frozen=writes.length
 p.on('request',watch)
 try{await run(before)}
 finally{p.off('request',watch)}
 assert.equal(writes.length,frozen,'Selecting or applying a suggestion unexpectedly wrote data')
 assert.deepEqual(requests,[],'The file picker unexpectedly called the backend')
 const after=await get(p)
 assert.deepEqual(after.documents,before.documents)
 assert.deepEqual(after.versions,before.versions)
}
async function authorized(p,f) {
 await button(main(p),'重置').click()
 const inputs=await samples(f)
 await localOnly(p,async s=>{
   const contract=s.contracts.find(x=>x.number===number)
   assert.deepEqual([contract.customer_id,contract.opportunity_id,contract.project_id],selected)
   for(const [i,file] of inputs.entries()){
     const d=await start(p,file)
     const hint=d.locator('.nx-filing')
     await hint.getByText('本机匹配到合同编号 '+number,{exact:true}).waitFor()
     const caption=await hint.innerText()
     assert(caption.includes('北牧牧业')&&caption.includes(project),caption)
     assert.deepEqual(await values(d),empty,'Pre-filled before consent: '+file.name)
     if(i===1)await snap(p,'22-filing-docx')
     await button(hint,'采用建议').click()
     await hint.getByText('归属与文件线索一致').waitFor()
     assert.deepEqual(await values(d),selected,file.name)
     assert(await button(d,submit).isEnabled())
     if(i===3)await snap(p,'23-filing-pdf')
     await close(p)
   }
   const mixed=await start(p,text('跨客户核对说明.txt','合同编号 '+number+'，另请核对青禾牧场的应付明细。'))
   await mixed.getByText('识别到多个可能的归属，请核对后手动选择。').waitFor()
   assert.deepEqual(await values(mixed),empty)
   assert.equal(await button(mixed,'采用建议').count(),0)
   await snap(p,'24-filing-mixed')
   await fields(mixed)[0].selectOption('c-qinghe')
   await fields(mixed)[2].selectOption('p-qinghe')
   assert.deepEqual(await values(mixed),['c-qinghe','o-qinghe','p-qinghe'])
   await close(p)
   const prefix=await start(p,text('相近编号.txt','合同编号 '+number+'7'))
   await prefix.getByText('未找到明确的归属线索，请手动选择客户。').waitFor()
   assert.deepEqual(await values(prefix),empty)
   assert.equal(await button(prefix,'采用建议').count(),0)
   await close(p)
 })
 passed('正文归属建议','TXT、合同号分两段的 DOCX、仅以合同号标明归属的 PDF 和末尾增加换行的样例 PDF 均以正文中的 YC-2025-018 匹配。采用后才填入北牧客户、商机和项目。多客户冲突留空且可手选，近似编号没有误配。未发起上传、检索或归属请求。')
}
async function restricted(p,f) {
 const inputs=await samples(f)
 await localOnly(p,async s=>{
   assert(!s.contracts.some(x=>x.number===number))
   for(const [i,file] of inputs.entries()){
     const d=await start(p,file)
     await d.getByText('未找到明确的归属线索，请手动选择客户。').waitFor()
     assert.deepEqual(await values(d),empty)
     assert.equal(await button(d,'采用建议').count(),0)
     const body=await d.textContent()
     assert(!body.includes('北牧')&&!body.includes(number),file.name)
     assert.equal(await d.locator('option[value="c-beimu"],option[value="o-beimu"],option[value="p-beimu"]').count(),0)
     if(i===3)await snap(p,'25-filing-sales')
     await close(p)
   }
 })
 passed('归属建议权限隔离','未获北牧授权的销售选择相同四份文件均须手动选择客户。对话框及选项未显示北牧、合同号或对应项目，也未查询或上传文件。')
}
module.exports={authorized,restricted}
