'use strict'
const fs=require('node:fs/promises')
const path=require('node:path')
const filing=require('./filing.cjs')
const {
 assert,sha,writes,button,main,modal,drawer,row,picker,text,response,get,active,
 snap,passed,account,nav,find,close,fileId,receiveDownload
}=require('./harness.cjs')

const short='去年第二批'
const long='北牧 2025 第二批 发的是哪一版'
const fixtureName='第二批交付清单.pdf'
const fileName='办公室纸质清点单.txt'
const tokens=['回查松塔紫檀水杉','落款海棠青松苍柏']
const message='核对初版，保留原始份数。'
async function fixture(s){
  const delivery=s.deliveries.find(d=>d.project_id==='p-beimu'&&d.title.includes('第二批')&&d.status==='sent')
  assert(delivery&&delivery.mode==='local')
  const v2=s.versions.find(v=>v.id===delivery.version_ids[0])
  const v3=s.versions.find(v=>v.document_id===v2.document_id&&v.version===3)
  assert.equal(v2.version,2)
  assert.equal(v3.name,fixtureName)
  const files=await Promise.all([2,3].map(i=>fs.readFile(path.join(__dirname,'../../server/samples/bm-delivery-v'+i+'.pdf'))))
  assert.equal(sha(files[0]),v2.sha256)
  assert.equal(sha(files[1]),v3.sha256)
  assert.notEqual(v2.sha256,v3.sha256)
  return {delivery,v2,v3,files}
}
async function checkComparison(p,a,b) {
 const d=drawer(p)
 assert.equal(await d.getByLabel('原文版本').inputValue(),a.id)
 assert.equal(await d.getByLabel('对照版本').inputValue(),b.id)
 await d.locator('.nx-diff-table').waitFor()
 await d.getByText('两份文件的 SHA-256 不同',{exact:true}).waitFor()
 const diff=await d.locator('.nx-diff-table').innerText()
 assert(diff.includes('118.5'),diff)
 assert(diff.includes('120'),diff)
 assert((await d.locator('.nx-diff-table mark').count())>0)
 return d.locator('.nx-diff-pair:not(.nx-diff-head)').count()
}
async function application(p,s,f){
 active(p)
 const home=main(p).locator('.nx-home')
 assert.equal(await home.locator('.nx-metric').count(),4)
 assert.deepEqual(await home.locator('.mg-kpi-label').allTextContents(),['新增线索与商机','综合签约率','签约金额','净回款'])
 assert.equal(await home.locator('.mg-project-facts b').first().innerText(),'5')
 assert.equal(await home.locator('.mg-line.is-risk').count(),1)
 assert((await home.locator('.mg-alert.warn').last().innerText()).includes('2 项逾期'))
 assert(s.projects.filter(x=>!x.archived&&x.status==='active').length===5)
 const trace=home.locator('.nx-trace-box')
 assert((await trace.innerText()).includes('北牧'))
 assert((await trace.innerText()).includes('V2')&&(await trace.innerText()).includes('V3'))
 const tabs=home.locator('.nx-home-tabs button')
 for(const label of ['待回款','待交付','待跟进','审批与签约']){
   const tab=tabs.filter({hasText:label})
   await tab.click()
   assert((await tab.getAttribute('class')||'').includes('chosen'))
   assert(await home.locator('.nx-home-left section:first-child .nx-task').count()>0,'Expected seeded task for '+label)
 }
 await snap(p,'01-home')
 await button(trace,'对比').click()
 await checkComparison(p,f.v2,f.v3)
 await close(p)
 passed('首页与待办','四项指标、四组待办均可查看，首页版本追溯能直接对比北牧第二批的 V2 和 V3。')
}
async function answer(p,q) {
 await find(p,q)
 const box=main(p).locator('.nx-answer')
 await box.waitFor()
 const title=await box.locator('h2').innerText()
 assert(title.includes('北牧')&&title.includes(fixtureName)&&title.includes('V2')&&title.includes('最新为 V3'),title)
 assert((await box.innerText()).includes('2025-12-28'))
 assert((await box.innerText()).includes('beimu@example.test'))
 assert((await box.innerText()).includes('本地演示'))
 return box
}
async function searchAndFiles(p,f) {
 await answer(p,short)
 const box=await answer(p,long)
 await button(box,'核验留档邮件').click()
 await box.locator('.nx-proof .nx-status-ok').waitFor()
 await snap(p,'02-answer')
 passed('全局搜索','“'+short+'”与“'+long+'”均命中北牧第二批留档 V2，显示最新 V3、收件人和 2025-12-28，原始邮件核验通过。')
 await button(box,'查看留档 V2').click()
 await fileId(p,f.v2.id)
 const pdf=drawer(p).getByLabel('原件第 1 页')
 await pdf.waitFor()
 const render=await pdf.evaluate(canvas=>{
   const context=canvas.getContext('2d')
   const pixels=context.getImageData(0,0,canvas.width,canvas.height).data
   let ink=0,paper=0
   for(let i=0;i<pixels.length;i+=80){
     if(pixels[i+3]===0)continue
     if(pixels[i]<180)ink++
     if(pixels[i]>245)paper++
   }
   return {ink,paper,width:canvas.width,height:canvas.height}
 })
 assert(render.ink>100&&render.paper>100,'No visible PDF content rendered')
 await snap(p,'03-preview')
 const out=await receiveDownload(p,button(drawer(p),'下载 V2'))
 assert.equal(sha(out.buffer),f.v2.sha256)
 await close(p)
 await button(box,'与 V3 对比').click()
 const changed=await checkComparison(p,f.v2,f.v3)
 const figures=await drawer(p).locator('.nx-diff-kpis').allTextContents()
 assert(figures.join('').includes('118.5')&&figures.join('').includes('120'),figures.join(''))
 await snap(p,'04-diff')
 await close(p)
 passed('原件与差异','V2 原始 PDF 渲染出 '+render.width+' × '+render.height+' 像素的非空第一页，下载指纹与样例一致。V2 到 V3 的正文可定位 '+changed+' 处差异，包括净重 120 吨变为 118.5 吨。')
 const before=writes.length
 await button(box,'核验手里的文件').click()
 await fileId(p,f.v2.id)
 const drop=picker(drawer(p))
 await drop.setInputFiles({name:'客户改过名称.pdf',mimeType:'application/pdf',buffer:f.files[0]})
 await drawer(p).getByText('与 V2 内容一致',{exact:true}).waitFor()
 await drop.setInputFiles({name:fixtureName,mimeType:'application/pdf',buffer:f.files[1]})
 await drawer(p).getByText('与 V2 内容不一致',{exact:true}).waitFor()
 assert((await drawer(p).locator('.nx-check-result').innerText()).includes('V3'))
 await snap(p,'05-check')
 await button(drawer(p),'对比 V2 和 V3').click()
 await checkComparison(p,f.v2,f.v3)
 assert.equal(writes.length,before,'Local fingerprinting must not submit file contents')
 await close(p)
 passed('本地指纹','改过文件名的 V2 被识别为内容一致，同名 V3 被识别为不一致并定位到 V3。核验期间没有浏览器写请求。')
 await nav(p,'文件库')
 const library=main(p)
 await library.getByLabel('按客户查找').selectOption('c-beimu')
 await library.getByLabel('按年度查找').selectOption('2025')
 await library.getByLabel('按商机查找').selectOption('o-beimu')
 await library.getByLabel('按项目查找').selectOption('p-beimu')
 await library.getByLabel('按版本查找').selectOption('changed')
 const selected=row(p,fixtureName)
 await selected.waitFor()
 assert.equal(await library.locator('.nx-file-row').count(),1)
 assert((await selected.locator('.nx-file-name').innerText()).includes('V2'))
 await snap(p,'06-filter')
 await button(selected,fixtureName).click()
 await fileId(p,f.v2.id)
 await close(p)
 passed('文件库筛选','按北牧、2025 年、冬储商机、项目和版本差异组合筛选，返回一份文件，打开的版本 ID 与邮件留档 V2 一致。')
}
async function duplicate(p,f) {
 const before=writes.length
 const copy={name:'邮件打印件.pdf',mimeType:'application/pdf',buffer:f.files[0]}
 for(const allow of [true,false]){
   await button(main(p),'上传文件').click()
   const box=modal(p)
   await picker(box).setInputFiles(copy)
   const prompt=box.locator('.nx-filing.same')
   await prompt.getByText('已有一份内容相同的原件').waitFor()
   assert((await prompt.innerText()).includes('V2'))
   assert((await prompt.innerText()).includes('有发件留档'))
   assert(await button(box,'上传 1 份').isDisabled())
   if(allow){
     await button(prompt,'仍要单独上传这份文件').click()
     assert(await button(box,'上传 1 份').isEnabled())
     await close(p)
   }else{
     await button(prompt,'打开原件').click()
     await fileId(p,f.v2.id)
     await close(p)
   }
 }
 assert.equal(writes.length,before)
 passed('上传前查重','改名的 PDF 对应已留档 V2，默认不能重复提交。明确选择单独上传后按钮可用，取消后再次选择同一文件可直接打开 V2，全程无写请求。')
}
async function permissions(browser,f){
 const {p,state}=await account(browser,'sales')
 try{
   assert(!state.customers.some(x=>x.id==='c-beimu'))
   for(const key of ['opportunities','contacts','projects','contracts','entries','deliveries','followups','documents']){
     assert(!state[key].some(x=>x.customer_id==='c-beimu'),key)
   }
   assert(!state.versions.some(v=>v.document_id===f.v2.document_id))
   assert.equal(state.audit.length,0)
   assert.equal(await button(p.locator('.nx-side'),'审计日志').count(),0)
   for(const q of [short,long]){
     await find(p,q)
     await main(p).getByText('当前范围内没有找到匹配的文件',{exact:true}).waitFor()
     assert(!(await main(p).innerText()).includes('北牧'))
     assert.equal(await main(p).locator('.nx-answer').count(),0)
   }
   await nav(p,'文件库')
   assert.equal(await p.getByLabel('按客户查找').locator('option[value="c-beimu"]').count(),0)
   await filing.restricted(p,f)
   await nav(p,'设置与备份')
   assert.equal(await main(p).locator('.nx-backups').count(),0)
   passed('销售权限','默认销售状态不含北牧客户、业务、文件版本或审计。相同的两条搜索没有泄漏北牧结果，文件库没有该客户，备份和审计入口不可用。')
 }finally{await p.context().close()}
}
async function graph(p,f){
 await nav(p,'关系图谱')
 await main(p).getByLabel('选择项目').selectOption('p-beimu')
 const graph=main(p).locator('.nx-graph')
 assert.equal(await graph.locator('.nx-node').count(),10)
 await graph.getByLabel('时间线年度').selectOption('2025')
 await graph.locator('.nx-node-main').filter({hasText:'交付'}).first().click()
 const history=graph.locator('.nx-history-row').filter({hasText:'第二批交付清单'})
 await history.waitFor()
 assert.equal(await graph.locator('.nx-history-row').count(),2)
 await snap(p,'07-graph')
 await button(history,'查看 V2 依据').click()
 await fileId(p,f.v2.id)
 await close(p)
 await history.getByTitle('查看详情').click()
 await main(p).locator('.biz-evidence').waitFor()
 assert.equal(new URL(p.url()).hash,'#/deliveries/'+f.delivery.id)
 await nav(p,'关系图谱')
 await main(p).getByLabel('选择项目').selectOption('p-beimu')
 await button(main(p),'打开合同').click()
 await main(p).locator('.biz-path').waitFor()
 assert.equal(new URL(p.url()).hash,'#/contracts/k-beimu')
 passed('关系图谱','10 个节点可见。选中 2025 年交付，定位两次发件，从时间线打开 V2、第二批交付详情并从合同节点进入签约合同。')
}
async function upload(p,revision){
 const marker=tokens[revision-1]
 const name=fileName
 const payload=text(name,'备注 本次为可追溯记录的自动化浏览器样例，清点各类纸质附件并确认保管状态。\n'
   +'逐份核对归属目录和业务环节。\n'.repeat(15)+'复核词 '+marker+'\n')
 const dialog=modal(p)
 await dialog.waitFor()
 if(revision===1){
   await dialog.getByLabel(/关联客户/).selectOption('c-beimu')
   await dialog.getByLabel('关联项目').selectOption('p-beimu')
   assert.equal(await dialog.getByLabel('关联商机').inputValue(),'o-beimu')
 }
 await picker(dialog).setInputFiles(payload)
 await dialog.getByLabel('版本说明').fill('登记第 '+revision+' 次实物清点')
 const [res]=await Promise.all([response(p,'/api/files'),button(dialog,revision===1?'上传 1 份':'保存新版本').click()])
 assert(res.ok(),await res.text())
 const result=await res.json()
 assert.equal(result.version,revision)
 assert.equal(result.sha256,sha(payload.buffer))
 await fileId(p,result.version_id)
 await drawer(p).locator('.nx-extract').filter({hasText:marker}).waitFor()
 const v=(await get(p)).versions.find(v=>v.id===result.version_id)
 assert(!JSON.stringify(v).includes(marker),'Full-text token unexpectedly present in metadata')
 await close(p)
 return v
}
async function fullText(p,version){
 const token=tokens[version.version-1]
 const [reply]=await Promise.all([response(p,'/api/search','GET'),find(p,token)])
 assert(reply.ok())
 assert((await reply.json()).items.some(i=>i.version_id===version.id&&i.excerpt.includes(token)))
 const hit=row(p,fileName)
 await hit.waitFor()
 await hit.getByText(new RegExp(token)).first().waitFor()
 assert((await hit.locator('.nx-file-name').innerText()).includes('V'+version.version))
 await button(hit,fileName).click()
 await fileId(p,version.id)
 await close(p)
}
async function versionsAndShare(browser,p){
 await nav(p,'文件库')
 await button(main(p),'上传文件').click()
 const v1=await upload(p,1)
 await fullText(p,v1)
 await button(row(p,fileName),'传阅').click()
 const d=drawer(p)
 await fileId(p,v1.id)
 assert(await d.locator('.nx-share-person').filter({hasText:'销售'}).isDisabled())
 await d.locator('.nx-share-person').filter({hasText:'综合管理'}).click()
 await d.getByLabel('留言').fill(message)
 await button(d,'发送 V1').click()
 await button(d,'查看发件箱').click()
 const sent=main(p).locator('.nx-inbox-item').filter({hasText:message})
 await sent.getByText('未读',{exact:true}).waitFor()
 await nav(p,'文件库')
 await main(p).getByLabel('在文件中查找').fill(fileName)
 await button(row(p,fileName),'新版本').click()
 const v2=await upload(p,2)
 assert.equal(v1.document_id,v2.document_id)
 assert.notEqual(v1.id,v2.id)
 await fullText(p,v2)
 await fullText(p,v1)
 await snap(p,'08-fulltext')
 passed('上传与全文检索','通过文件库新建 TXT，再向同一个文档上传第二版。搜索两版正文中的独有词分别打开 V1 与 V2，关键词没有出现在摘要、文件名或版本元数据中。')
 const {p:ops}=await account(browser,'ops')
 try{
   await nav(ops,'内部传阅')
   await main(ops).getByLabel('查找传阅记录').fill(message)
   const received=main(ops).locator('.nx-inbox-item').filter({hasText:message})
   await received.getByText('未读',{exact:true}).waitFor()
   await button(received,'打开 V1').click()
   await fileId(ops,v1.id)
   await drawer(ops).locator('.nx-extract').filter({hasText:tokens[0]}).waitFor()
   await close(ops)
   await received.getByText('已读',{exact:true}).waitFor()
   await snap(ops,'09-shared')
 }finally{await ops.context().close()}
 active(p)
 await Promise.all([response(p,'/api/state','GET'),button(p.locator('.nx-bar'),'同步记录').click()])
 await nav(p,'内部传阅')
 await button(main(p),'发出的').click()
 await main(p).getByLabel('查找传阅记录').fill(message)
 await sent.getByText('已读',{exact:true}).waitFor()
 const share=(await get(p)).shares.find(s=>s.message===message)
 assert(share.read_at&&share.version_id===v1.id&&share.user_id==='ops')
 passed('传阅与已读','发送给综合管理的 V1 在文档更新为 V2 后仍然打开 V1。发件人点击同步记录后，发件箱和收件箱均已从未读变为已读，未授权销售不可选。')
 return {v1,v2}
}
async function archive(p,uploaded){
 await nav(p,'文件库')
 await main(p).getByLabel('在文件中查找').fill(fileName)
 await button(row(p,fileName),'归档').click()
 await modal(p).locator('textarea').fill('独立测试，验证归档与版本保留')
 await button(modal(p),'确认归档').click()
 await modal(p).waitFor({state:'detached'})
 await main(p).getByText('当前范围内没有找到匹配的文件',{exact:true}).waitFor()
 const tracked=async()=> (await get(p)).documents.find(d=>d.id===uploaded.v1.document_id)
 assert((await tracked()).archived)
 await nav(p,'归档箱')
 await main(p).getByLabel('归档类型').selectOption('documents')
 await main(p).getByLabel('查找归档记录').fill(fileName)
 const archived=main(p).locator('.nx-arch-row').filter({hasText:fileName})
 await button(archived,'查看原件').click()
 await fileId(p,uploaded.v2.id)
 await close(p)
 await button(archived,'恢复').click()
 await modal(p).locator('textarea').fill('复核后恢复')
 await button(modal(p),'确认恢复').click()
 await modal(p).waitFor({state:'detached'})
 await archived.waitFor({state:'detached'})
 assert.equal((await tracked()).archived,false)
 await fullText(p,uploaded.v1)
 passed('归档与恢复','归档后默认列表隐藏文档。归档箱仍可打开最新 V2，恢复后用旧版正文可重新定位到 V1。')
}
module.exports={fixture,application,searchAndFiles,duplicate,permissions,graph,versionsAndShare,archive,answer,checkComparison,fileName}
